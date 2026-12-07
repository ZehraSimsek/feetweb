import logging
import re
from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from anyio import CapacityLimiter, WouldBlock, fail_after
from fastapi import APIRouter, Depends, Request, Response
from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from . import db
from .config import EXAMPLE_AVAILABLE, MAX_DICOM, MAX_UPLOAD, MODEL_URL
from .model import check_dicom
from .reports import REFERENCE, REFERENCE_FIGURES_AVAILABLE, render_pdf
from .security import clean_text, email_address, fail, id_arg, signed_in, throttle
from .storage import MEDIA_TYPES, discard, read_stored, store
from .studies import (
    BONES, Input, PermissionFlags, Point, Stroke, allow_experiment, experiment_detail,
    experiment_from, get_run, insert_measurements, list_experiments, point_map, report_from,
)

api = APIRouter(prefix="/experiments", dependencies=[Depends(signed_in)])
logger = logging.getLogger("ortolab.audit")
upload_slots = CapacityLimiter(2)
User = Annotated[dict, Depends(signed_in)]
RevisionId = Annotated[str, StringConstraints(min_length=1, max_length=19)]


class Share(Input):
    email: Annotated[str, StringConstraints(max_length=254)]
    permissions: PermissionFlags


class Feedback(Input):
    revisionId: RevisionId
    message: Annotated[str, StringConstraints(max_length=600)]


class Correction(Input):
    parentId: RevisionId
    points: Annotated[dict[str, Point], Field(max_length=12)]
    strokes: Annotated[list[Stroke], Field(max_length=400)]


class Report(Input):
    revisionId: RevisionId
    note: Annotated[str, StringConstraints(max_length=480)] = ""


class DicomMultipartParser(MultiPartParser):
    # The request limit is lower than this threshold, so DICOM never spills to a plaintext temp file.
    spool_max_size = MAX_UPLOAD + 1


@api.get("")
def experiments(user: User):
    return list_experiments(int(user["id"]))


@api.post("/example")
def example(user: User):
    if not EXAMPLE_AVAILABLE:
        fail(404, "Bu kurulumda örnek vaka hazır değil.")
    with db.transaction() as conn:
        sample = db.one("""
            SELECT c.id AS case_id,r.storage_key,a.id AS analysis_id
            FROM cases c JOIN radiographs r ON r.case_id=c.id JOIN analysis_runs a ON a.radiograph_id=r.id
            WHERE c.case_code='ornek-002' AND r.experiment_id IS NULL AND a.source='reference'
            ORDER BY a.id LIMIT 1
        """, conn=conn)
        if not sample:
            fail(503, "Örnek analiz henüz hazır değil.")
        created = db.one("""
            INSERT INTO experiments (owner_user_id,case_id,title,side,preprocess_status,is_example,source_filename)
            VALUES ($1,$2,'Örnek ayak röntgeni','unknown','ready',true,'x.jpg')
            ON CONFLICT (owner_user_id) WHERE is_example DO NOTHING RETURNING id
        """, (int(user["id"]), sample["case_id"]), conn)
        if not created:
            found = db.one("SELECT id FROM experiments WHERE owner_user_id=$1 AND is_example",
                           (int(user["id"]),), conn)
            return {"id": str(found["id"])}
        image = db.one("""
            INSERT INTO radiographs (case_id,experiment_id,side,storage_key,mime_type,width_px,height_px)
            VALUES ($1,$2,'unknown',$3,'image/jpeg',512,512) RETURNING id
        """, (sample["case_id"], created["id"], "sample:ornek/" + sample["storage_key"]), conn)
        analysis = db.one("""
            INSERT INTO analysis_runs (radiograph_id,source,status,source_note,finished_at)
            VALUES ($1,'reference','completed',$2,now()) RETURNING id
        """, (image["id"], REFERENCE["caseSource"]), conn)
        db.run("""INSERT INTO bone_masks (analysis_run_id,bone_code,storage_key)
                  SELECT $1,bone_code,'sample:ornek/' || storage_key FROM bone_masks WHERE analysis_run_id=$2""",
               (analysis["id"], sample["analysis_id"]), conn)
        db.run("""INSERT INTO analysis_keypoints (analysis_run_id,keypoint_code,x_px,y_px)
                  SELECT $1,keypoint_code,x_px,y_px FROM analysis_keypoints WHERE analysis_run_id=$2""",
               (analysis["id"], sample["analysis_id"]), conn)
        db.run("""INSERT INTO angle_measurements (analysis_run_id,angle_code,value_deg,convention)
                  SELECT $1,angle_code,value_deg,convention FROM angle_measurements WHERE analysis_run_id=$2""",
               (analysis["id"], sample["analysis_id"]), conn)
    return {"id": str(created["id"])}


def save_upload(user_id, content, side, filename):
    check_dicom(content)
    source = re.sub(r"[\x00-\x1f\x7f]", "", (filename or "").replace("\\", "/").rsplit("/", 1)[-1])[:200] or "image.dcm"
    title = re.sub(r"\.(dcm|dicom)$", "", source, flags=re.IGNORECASE).strip() or "Yeni deney"
    key = store(content, "dcm")
    try:
        with db.transaction() as conn:
            case = db.one("INSERT INTO cases (case_code) VALUES ($1) RETURNING id", (f"deney-{uuid4()}",), conn)
            row = db.one("""
                INSERT INTO experiments (owner_user_id,case_id,title,side,dicom_storage_key,source_filename)
                VALUES ($1,$2,$3,$4,$5,$6) RETURNING id
            """, (user_id, case["id"], title, side, key, source), conn)
        return {"id": str(row["id"])}
    except Exception:
        discard(key)
        raise


@api.post("", status_code=201)
async def new_experiment(request: Request, user: User):
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        fail(415, "DICOM yüklemesi multipart biçiminde olmalı.")
    try:
        upload_slots.acquire_nowait()
    except WouldBlock:
        fail(429, "Sunucu başka yüklemeler alıyor. Biraz sonra tekrar dene.")
    try:
        await run_in_threadpool(throttle, "dicom-upload", user["id"], 12, 60)
        with fail_after(120):
            form = await DicomMultipartParser(request.headers, request.stream(), max_files=1, max_fields=1,
                                             max_part_size=512).parse()
        try:
            entries = dict(form)
            dicom = entries.get("dicom")
            side = entries.get("side")
            if entries.keys() != {"side", "dicom"} or not isinstance(dicom, UploadFile) or side not in ("left", "right"):
                fail(400, "DICOM dosyası ve ayak tarafı gerekli.")
            filename = dicom.filename
            content = await dicom.read(MAX_DICOM + 1)
        finally:
            await form.close()
        if len(content) > MAX_DICOM:
            fail(413, "DICOM dosyası 64 MB sınırını aşıyor.")
        result = await run_in_threadpool(save_upload, int(user["id"]), content, side, filename)
        logger.info("dicom_uploaded user=%s experiment=%s", user["id"], result["id"])
        return result
    except MultiPartException:
        fail(400, "DICOM yüklemesinin biçimi doğrulanamadı.")
    except TimeoutError:
        fail(408, "DICOM yüklemesi zaman aşımına uğradı.")
    finally:
        upload_slots.release()


@api.get("/{experiment_id}")
def detail(experiment_id: str, user: User):
    return {**experiment_detail(allow_experiment(int(user["id"]), experiment_id)),
            "modelConfigured": bool(MODEL_URL), "referenceFiguresAvailable": REFERENCE_FIGURES_AVAILABLE}


@api.put("/{experiment_id}/shares", status_code=204)
def save_share(experiment_id: str, body: Share, user: User):
    email = email_address(body.email)
    flags = body.permissions
    with db.transaction() as conn:
        row = allow_experiment(int(user["id"]), experiment_id, "manage", conn, lock=True)
        account = db.one("SELECT user_id FROM auth_credentials WHERE email=$1", (email,), conn)
        if not account:
            fail(404, "Bu e-posta ile kayıtlı bir hesap bulunamadı.")
        if account["user_id"] == int(user["id"]):
            fail(400, "Deney sahibi zaten tüm izinlere sahip.")
        db.one("SELECT set_experiment_access($1,$2,$3,true,$4,$5,$6,$7,$8)",
               (int(user["id"]), row["id"], account["user_id"], flags.feedback, flags.correct, flags.report,
                flags.dicom, flags.download), conn)
    logger.info("share_saved user=%s experiment=%s recipient=%s", user["id"], row["id"], account["user_id"])


@api.delete("/{experiment_id}/shares/{user_id}", status_code=204)
def remove_share(experiment_id: str, user_id: str, user: User):
    with db.transaction() as conn:
        row = allow_experiment(int(user["id"]), experiment_id, "manage", conn, lock=True)
        recipient = id_arg(user_id)
        db.one("SELECT set_experiment_access($1,$2,$3,false)", (int(user["id"]), row["id"], recipient), conn)
    logger.info("share_removed user=%s experiment=%s recipient=%s", user["id"], row["id"], recipient)


@api.post("/{experiment_id}/feedback", status_code=201)
def feedback(experiment_id: str, body: Feedback, user: User):
    message = clean_text(body.message, 600, "İnceleme notu")
    with db.transaction() as conn:
        row = allow_experiment(int(user["id"]), experiment_id, "feedback", conn, lock=True)
        analysis = get_run(row["id"], body.revisionId, conn)
        db.run("INSERT INTO analysis_feedback (analysis_run_id,author_user_id,message) VALUES ($1,$2,$3)",
               (analysis["id"], int(user["id"]), message), conn)
    return {"saved": True}


@api.post("/{experiment_id}/revisions", status_code=201)
def revision(experiment_id: str, body: Correction, user: User):
    points = point_map(body.points)
    if sum(len(stroke.points) for stroke in body.strokes) > 16000:
        fail(400, "Maske düzeltmelerinin boyutu aşıldı.")
    strokes = [stroke.model_dump() for stroke in body.strokes]
    with db.transaction() as conn:
        row = allow_experiment(int(user["id"]), experiment_id, "correct", conn, lock=True)
        parent = get_run(row["id"], body.parentId, conn)
        result = db.one("""
            INSERT INTO analysis_runs (radiograph_id,parent_run_id,source,status,author_user_id,
              finished_at,annotation_strokes,method_version)
            VALUES ($1,$2,'manual','completed',$3,now(),$4,'pdf-angle-rules-v1') RETURNING id
        """, (parent["radiograph_id"], parent["id"], int(user["id"]), Jsonb(strokes)), conn)
        db.run("""INSERT INTO bone_masks (analysis_run_id,bone_code,storage_key)
                  SELECT $1,bone_code,storage_key FROM bone_masks WHERE analysis_run_id=$2""",
               (result["id"], parent["id"]), conn)
        insert_measurements(conn, result["id"], points)
    return {"id": str(result["id"])}


@api.post("/{experiment_id}/reports", status_code=201)
def new_report(experiment_id: str, body: Report, user: User):
    row = allow_experiment(int(user["id"]), experiment_id, "report")
    throttle("pdf-render", user["id"], 10, 60)
    run = get_run(row["id"], body.revisionId)
    base = get_run(row["id"], "base")
    revision_number = db.one("""
        SELECT count(*)::integer AS number FROM analysis_runs
        WHERE radiograph_id=$1 AND source='manual' AND status='completed' AND id<=$2
    """, (base["radiograph_id"], run["id"]))["number"]
    view = experiment_from(row)
    label = f"Düzeltme {revision_number}" if run["source"] == "manual" else ("Örnek ölçüm" if row["is_example"] else "Model çıktısı")
    snapshot = {
        "templateVersion": REFERENCE["version"], "experimentTitle": view["title"], "experimentId": view["id"],
        "side": view["side"], "isExample": row["is_example"], "sourceName": view["sourceName"],
        "createdAt": datetime.now(timezone.utc).isoformat(), "revisionLabel": label, "values": run["measured"] or {},
        "valueSource": "reference" if run["source"] == "reference" else "analysis",
        "note": clean_text(body.note, 480, "Rapor notu", empty=True),
    }
    key = store(render_pdf(snapshot, run), "pdf")
    try:
        with db.transaction() as conn:
            allow_experiment(int(user["id"]), experiment_id, "report", conn, lock=True)
            report = db.one("""
                INSERT INTO reports (radiograph_id,analysis_run_id,version_no,status,title,author_user_id,
                    template_version,snapshot,pdf_storage_key,finalized_at)
                SELECT $1,$2,COALESCE(MAX(version_no),0)+1,'finalized',$3,$4,$5,$6,$7,now()
                FROM reports WHERE radiograph_id=$1 RETURNING id,analysis_run_id,snapshot,version_no
            """, (run["radiograph_id"], run["id"], snapshot["experimentTitle"], int(user["id"]),
                  REFERENCE["version"], Jsonb(snapshot), key), conn)
    except Exception:
        discard(key)
        raise
    return report_from(report, base["id"])


def file_response(key, filename=None):
    if not key:
        fail(404, "Dosya bulunamadı.")
    try:
        content = read_stored(key)
    except FileNotFoundError:
        fail(404, "Dosya bulunamadı.")
    headers = {}
    if filename:
        headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(filename, safe="")
    return Response(content, media_type=MEDIA_TYPES[key.rsplit(".", 1)[-1].lower()], headers=headers)


@api.get("/{experiment_id}/reports/{report_id}/pdf")
def get_report(experiment_id: str, report_id: str, user: User):
    row = allow_experiment(int(user["id"]), experiment_id, "download")
    report = db.one("""
        SELECT p.pdf_storage_key,p.version_no FROM reports p JOIN radiographs r ON r.id=p.radiograph_id
        WHERE r.experiment_id=$1 AND p.id=$2 AND p.status='finalized'
    """, (row["id"], id_arg(report_id)))
    if not report:
        fail(404, "PDF raporu bulunamadı.")
    result = file_response(report["pdf_storage_key"], f"ortolab-olcum-raporu-v{report['version_no']}.pdf")
    logger.info("pdf_downloaded user=%s experiment=%s report=%s", user["id"], row["id"], report_id)
    return result


@api.get("/{experiment_id}/dicom")
def dicom(experiment_id: str, user: User):
    row = allow_experiment(int(user["id"]), experiment_id, "dicom")
    result = file_response(row["dicom_storage_key"], row["source_filename"] or "image.dcm")
    logger.info("dicom_downloaded user=%s experiment=%s", user["id"], row["id"])
    return result


@api.get("/{experiment_id}/exports/permission", status_code=204)
def export_permission(experiment_id: str, user: User):
    allow_experiment(int(user["id"]), experiment_id, "download")


@api.get("/{experiment_id}/image")
def radiograph(experiment_id: str, user: User):
    row = allow_experiment(int(user["id"]), experiment_id)
    return file_response(get_run(row["id"], "base")["image_key"])


@api.get("/{experiment_id}/masks/{bone}")
def mask(experiment_id: str, bone: str, user: User):
    row = allow_experiment(int(user["id"]), experiment_id)
    if bone not in BONES:
        fail(404, "Maske bulunamadı.")
    run = get_run(row["id"], "base")
    result = db.one("SELECT storage_key FROM bone_masks WHERE analysis_run_id=$1 AND bone_code=$2",
                    (run["id"], BONES[bone][0]))
    return file_response(result["storage_key"] if result else None)


@api.post("/{experiment_id}/retry", status_code=204)
def retry(experiment_id: str, user: User):
    if not MODEL_URL:
        fail(409, "Model servisi henüz ayarlanmadı.")
    with db.transaction() as conn:
        row = allow_experiment(int(user["id"]), experiment_id, "manage", conn, lock=True)
        if row["preprocess_status"] != "failed":
            fail(409, "Yalnızca başarısız deneyler tekrar sıraya alınabilir.")
        db.run("UPDATE experiments SET preprocess_status='pending',preprocess_error=NULL WHERE id=$1", (row["id"],), conn)

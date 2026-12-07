import base64
import io
import json
import logging
import os
from struct import error as StructError
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

import httpx
import pydicom
from PIL import Image
from pydicom.filereader import read_dataset, read_partial, read_preamble

from . import db
from .config import MODEL_URL
from .security import fail
from .storage import discard, read_stored, store
from .studies import BONES, POINTS, Point, insert_measurements, point_map

logger = logging.getLogger("ortolab.model")


def check_dicom(content):
    try:
        header = io.BytesIO(content[:65536])
        read_preamble(header, force=False)
        meta = read_dataset(header, is_implicit_VR=False, is_little_endian=True,
                            stop_when=lambda tag, _vr, _length: tag.group != 2, specific_tags=[0x00020010])
        syntax = meta.TransferSyntaxUID
        if not syntax.is_transfer_syntax or syntax.is_deflated:
            fail(400, "DICOM aktarım biçimi desteklenmiyor.")
        source = io.BytesIO(content)
        pixel_length = 0

        def pixel_header(tag, _vr, length):
            nonlocal pixel_length
            if tag == 0x7FE00010:
                pixel_length = length
                return True
            return False

        dataset = read_partial(source, stop_when=pixel_header, defer_size=4096,
                               specific_tags=[0x00280010, 0x00280011, 0x00280008])
        rows, columns = int(dataset.Rows), int(dataset.Columns)
        frames = int(dataset.get("NumberOfFrames", 1))
        remaining = len(content) - source.tell() - (8 if syntax.is_implicit_VR else 12)
        has_pixels = 0 < pixel_length <= remaining or (pixel_length == 0xFFFFFFFF and syntax.is_compressed and remaining > 16)
        if min(rows, columns, frames) > 0 and rows * columns * frames <= 64 * 1024 * 1024 and has_pixels:
            return
    except (OSError, ValueError, TypeError, AttributeError, EOFError, NotImplementedError, OverflowError,
            RecursionError, StructError, pydicom.errors.InvalidDicomError):
        pass
    fail(400, "Piksel verisi içeren geçerli bir DICOM Part 10 görüntüsü yükle.")


def normalized_image(encoded, mask=False):
    if not isinstance(encoded, str) or len(encoded) > 4_000_000:
        raise ValueError("Görsel boyutu veya biçimi geçersiz.")
    raw = base64.b64decode(encoded, validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
        if image.size != (512, 512):
            raise ValueError("Model görüntüleri 512 × 512 olmalı.")
        clean = image.convert("L" if mask else "RGB")
        if mask:
            clean = clean.point(lambda value: 255 if value >= 128 else 0)
        # Create a fresh raster without source metadata.
        raster = Image.new(clean.mode, clean.size)
        raster.paste(clean)
        output = io.BytesIO()
        raster.save(output, format="PNG")
        return output.getvalue()


def request_result(experiment):
    headers = {"Accept-Encoding": "identity"}
    if token := os.getenv("MODEL_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    dicom = read_stored(experiment["dicom_storage_key"])
    with httpx.Client(timeout=httpx.Timeout(90, connect=5), follow_redirects=False, trust_env=False) as client:
        with client.stream("POST", MODEL_URL, data={"side": experiment["side"]},
                           files={"dicom": ("image.dcm", dicom, "application/dicom")}, headers=headers) as response:
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError("Model yanıtı kodlaması desteklenmiyor.")
            deadline = monotonic() + 90
            result = bytearray()
            for chunk in response.iter_raw():
                result.extend(chunk)
                if len(result) > 16 * 1024 * 1024 or monotonic() > deadline:
                    raise ValueError("Model yanıtı boyut veya süre sınırını aştı.")
    content = json.loads(result)
    version = content["modelVersion"]
    if not isinstance(version, str) or "\x00" in version or not version.strip() or len(version) > 120:
        raise ValueError("Model sürümü geçersiz.")
    coordinates = content["points"]
    if not isinstance(coordinates, dict) or len(coordinates) != len(POINTS) or coordinates.keys() != POINTS:
        raise ValueError("Model ölçüm noktaları geçersiz.")
    points = point_map({key: Point.model_validate(value) for key, value in coordinates.items()})
    preview = normalized_image(content["preview"])
    masks = {key: normalized_image(content["masks"][key], mask=True) for key in BONES}
    return version.strip(), points, preview, masks


def process_next():
    token = uuid4()
    experiment = db.one("""
        WITH next AS (
            SELECT id FROM experiments WHERE NOT is_example AND (
                preprocess_status = 'pending' OR
                (preprocess_status = 'processing' AND processing_started_at < now() - interval '5 minutes')
            )
            ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1
        )
        UPDATE experiments e SET preprocess_status='processing',processing_started_at=now(),processing_token=$1
        FROM next WHERE e.id = next.id RETURNING e.*
    """, (token,))
    if not experiment:
        return
    written = []
    try:
        version, points, preview, masks = request_result(experiment)
        image_key = store(preview, "png")
        written.append(image_key)
        mask_references = []
        for key, content in masks.items():
            storage_key = store(content, "png")
            written.append(storage_key)
            mask_references.append((BONES[key][0], storage_key))
        with db.transaction() as conn:
            owns_run = db.one("SELECT id FROM experiments WHERE id=$1 AND processing_token=$2 FOR UPDATE",
                              (experiment["id"], token), conn)
            if not owns_run:
                raise ValueError("Model işi başka çalışana geçti.")
            image = db.one("""
                INSERT INTO radiographs (case_id,experiment_id,side,storage_key,mime_type,width_px,height_px)
                VALUES ($1,$2,$3,$4,'image/png',512,512) RETURNING id
            """, (experiment["case_id"], experiment["id"], experiment["side"], image_key), conn)
            run = db.one("""
                INSERT INTO analysis_runs (radiograph_id,source,status,model_version,finished_at)
                VALUES ($1,'model','completed',$2,now()) RETURNING id
            """, (image["id"], version), conn)
            for code, key in mask_references:
                db.run("INSERT INTO bone_masks (analysis_run_id,bone_code,storage_key) VALUES ($1,$2,$3)",
                       (run["id"], code, key), conn)
            insert_measurements(conn, run["id"], points)
            db.run("""UPDATE experiments SET preprocess_status='ready',preprocess_error=NULL,
                      processing_started_at=NULL,processing_token=NULL WHERE id=$1""", (experiment["id"],), conn)
    except Exception as error:
        for key in written:
            discard(key)
        logger.warning("model_job_failed experiment=%s reason=%s", experiment["id"], type(error).__name__)
        db.run("""
            UPDATE experiments SET preprocess_status='failed',preprocess_error='Model çalışması tamamlanamadı.',
                processing_started_at=NULL,processing_token=NULL WHERE id=$1 AND processing_token=$2
        """, (experiment["id"], token))


def start_worker():
    if not MODEL_URL:
        return None, None
    stop = Event()

    def worker():
        while not stop.wait(2):
            try:
                process_next()
            except Exception as error:
                logger.error("model_queue_error reason=%s", type(error).__name__)

    thread = Thread(target=worker, daemon=True, name="ortolab-model")
    thread.start()
    return stop, thread

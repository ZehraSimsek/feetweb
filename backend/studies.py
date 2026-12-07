import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from . import db
from .security import fail, id_arg

BONES = {
    "t": ("talus", "Talus", "#a78bfa"),
    "c": ("calcaneus", "Kalkaneus", "#f4b66d"),
    "m1": ("first_metatarsal", "1. metatars", "#55cbed"),
    "m5": ("fifth_metatarsal", "5. metatars", "#f486bc"),
    "n": ("navicular", "Naviküler", "#6bd7a4"),
}
POINTS = {f"{prefix}{index}" for prefix, count in (("pt", 4), ("pc", 2), ("pmo", 4), ("pms", 2))
          for index in range(1, count + 1)}
CONVENTIONS = {"CPA": "acute", "C5MA": "supplement_of_acute", "LTCA": "acute", "T1MA": "acute"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(Input):
    x: Annotated[float, Field(ge=0, le=511, allow_inf_nan=False)]
    y: Annotated[float, Field(ge=0, le=511, allow_inf_nan=False)]


class Stroke(Input):
    bone: Literal["t", "c", "m1", "m5", "n"]
    mode: Literal["paint", "erase"]
    radius: Annotated[float, Field(ge=2, le=24, allow_inf_nan=False)]
    points: Annotated[list[Point], Field(min_length=1, max_length=16000)]


class PermissionFlags(Input):
    feedback: bool = Field(strict=True)
    correct: bool = Field(strict=True)
    report: bool = Field(strict=True)
    dicom: bool = Field(strict=True)
    download: bool = Field(strict=True)


def point_map(points):
    if set(points) != POINTS:
        fail(400, "On iki ölçüm noktasının koordinatlarını kontrol et.")
    return {name: point.model_dump() for name, point in points.items()}


def angle_values(points):
    def xy(name):
        return points[name]["x"], points[name]["y"]

    def midpoint(first, second):
        a, b = xy(first), xy(second)
        return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2

    def acute(a, b):
        ux, uy = a[1][0] - a[0][0], a[1][1] - a[0][1]
        vx, vy = b[1][0] - b[0][0], b[1][1] - b[0][1]
        length = math.hypot(ux, uy) * math.hypot(vx, vy)
        return math.degrees(math.acos(min(1, abs(ux * vx + uy * vy) / length))) if length else None

    heel = xy("pc1"), xy("pc2")
    talus = midpoint("pt1", "pt2"), midpoint("pt3", "pt4")
    first = midpoint("pmo1", "pmo2"), midpoint("pmo3", "pmo4")
    fifth = acute(heel, (xy("pms1"), xy("pms2")))
    return {
        "CPA": acute(heel, (xy("pc1"), xy("pms2"))),
        "C5MA": 180 - fifth if fifth is not None else None,
        "LTCA": acute(talus, heel),
        "T1MA": acute(talus, first),
    }


def insert_measurements(conn, run_id, points):
    db.run("""
        INSERT INTO analysis_keypoints (analysis_run_id,keypoint_code,x_px,y_px)
        SELECT $1,key,(value->>'x')::numeric,(value->>'y')::numeric FROM jsonb_each($2::jsonb)
    """, (run_id, Jsonb(points)), conn)
    values = [{"code": code, "value": value, "convention": CONVENTIONS[code]}
              for code, value in angle_values(points).items() if value is not None]
    db.run("""
        INSERT INTO angle_measurements (analysis_run_id,angle_code,value_deg,convention)
        SELECT $1,code,value,convention
        FROM jsonb_to_recordset($2::jsonb) AS m(code text,value numeric,convention text)
    """, (run_id, Jsonb(values)), conn)


def access_from(row):
    return {
        "manage": row["can_manage_sharing"], "feedback": row["can_add_feedback"], "correct": row["can_correct"],
        "report": row["can_create_report"], "dicom": row["can_download_dicom"], "download": row["can_download_results"],
    }


def experiment_from(row):
    owner = str(row["owner_user_id"])
    return {
        "id": str(row["id"]), "ownerId": owner, "owner": {"id": owner, "name": row["owner_name"]},
        "title": row["title"], "sourceName": row["source_filename"] or "x.jpg",
        "side": None if row["side"] == "unknown" else row["side"],
        "createdAt": row["created_at"], "sample": row["is_example"],
        "status": row["preprocess_status"], "access": access_from(row),
    }


EXPERIMENT_SELECTION = """
    SELECT e.*, allowed.*, u.display_name AS owner_name
    FROM experiment_access_for($1,$2) allowed JOIN experiments e ON e.id = allowed.experiment_id
    JOIN app_users u ON u.id = e.owner_user_id
"""


def list_experiments(user_id):
    rows = db.all_rows(EXPERIMENT_SELECTION + " ORDER BY e.created_at DESC,e.id DESC", (user_id, None))
    return [experiment_from(row) for row in rows]


def allow_experiment(user_id, experiment_id, permission=None, conn=None, lock=False):
    identifier = id_arg(experiment_id)
    if lock:
        db.one("""SELECT id FROM experiments WHERE id = $1
                  AND EXISTS (SELECT 1 FROM experiment_access_for($2,$1)) FOR UPDATE""", (identifier, user_id), conn)
    row = db.one(EXPERIMENT_SELECTION, (user_id, identifier), conn)
    if not row:
        fail(404, "Deney bulunamadı veya erişim iznin yok.")
    if permission and not access_from(row)[permission]:
        fail(403, "Bu işlem için deney sahibinin izni gerekiyor.")
    return row


RUNS = """
    SELECT a.id,a.radiograph_id,a.parent_run_id,a.source,a.created_at,a.annotation_strokes,a.model_version,
           a.author_user_id,u.display_name AS author_name,r.storage_key AS image_key,
           (SELECT jsonb_object_agg(k.keypoint_code,jsonb_build_object('x',k.x_px,'y',k.y_px))
            FROM analysis_keypoints k WHERE k.analysis_run_id = a.id AND k.x_px IS NOT NULL) AS points,
           (SELECT jsonb_object_agg(m.angle_code,m.value_deg) FROM angle_measurements m
            WHERE m.analysis_run_id = a.id) AS measured
    FROM radiographs r JOIN analysis_runs a ON a.radiograph_id = r.id
    LEFT JOIN app_users u ON u.id = a.author_user_id
    WHERE r.experiment_id = $1 AND a.status = 'completed'
"""


def get_run(experiment_id, run_id, conn=None):
    if run_id == "base":
        result = db.one(RUNS + " AND a.source IN ('model','reference') ORDER BY a.id LIMIT 1", (experiment_id,), conn)
    else:
        result = db.one(RUNS + " AND a.id = $2", (experiment_id, id_arg(run_id)), conn)
    if not result:
        fail(404, "Analiz bulunamadı.")
    return result


def report_from(row, base_id):
    return {**row["snapshot"], "id": str(row["id"]), "version": row["version_no"],
            "revisionId": "base" if row["analysis_run_id"] == base_id else str(row["analysis_run_id"])}


def experiment_detail(row):
    result = experiment_from(row)
    result["shares"] = []
    if result["access"]["manage"]:
        for user in db.all_rows("""
            SELECT p.user_id AS id,u.display_name AS name,u.email,
                   can_add_feedback AS feedback,can_correct AS correct,can_create_report AS report,
                   can_download_dicom AS dicom,can_download_results AS download
            FROM experiment_permissions p JOIN app_users u ON u.id = p.user_id
            WHERE p.experiment_id = $1 ORDER BY u.display_name,u.id
        """, (row["id"],)):
            result["shares"].append({**user, "id": str(user["id"])})
    runs = db.all_rows(RUNS + " ORDER BY a.id", (row["id"],))
    base = next((run for run in runs if run["source"] in ("model", "reference")), None)
    result.update(baseRun=None, revisions=[], feedback=[], reports=[])
    if not base:
        return result
    prefix = f"/api/experiments/{row['id']}"
    result["baseRun"] = {
        "id": str(base["id"]), "points": base["points"], "modelVersion": base["model_version"],
        "imageUrl": prefix + "/image", "maskUrls": {key: prefix + "/masks/" + key for key in BONES},
    }
    if base["source"] == "reference":
        result["baseRun"]["referenceValues"] = base["measured"]
    result["revisions"] = [{
        "id": str(run["id"]), "parentId": str(run["parent_run_id"]), "points": run["points"],
        "strokes": run["annotation_strokes"], "label": f"Düzeltme {index}", "createdAt": run["created_at"],
        "author": {"id": str(run["author_user_id"]), "name": run["author_name"]},
    } for index, run in enumerate((entry for entry in runs if entry["source"] == "manual"), 1)]
    notes = db.all_rows("""
        SELECT f.id,f.analysis_run_id,f.message,f.created_at,u.id AS author_id,u.display_name AS author_name
        FROM analysis_feedback f JOIN analysis_runs a ON a.id = f.analysis_run_id
        JOIN app_users u ON u.id = f.author_user_id WHERE a.radiograph_id = $1 ORDER BY f.id DESC
    """, (base["radiograph_id"],))
    result["feedback"] = [{
        "id": str(note["id"]), "revisionId": "base" if note["analysis_run_id"] == base["id"] else str(note["analysis_run_id"]),
        "message": note["message"], "createdAt": note["created_at"],
        "author": {"id": str(note["author_id"]), "name": note["author_name"]},
    } for note in notes]
    reports = db.all_rows("""
        SELECT id,analysis_run_id,snapshot,version_no FROM reports
        WHERE radiograph_id = $1 AND status = 'finalized' ORDER BY version_no DESC
    """, (base["radiograph_id"],))
    result["reports"] = [report_from(report, base["id"]) for report in reports]
    return result

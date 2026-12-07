"""Integration checks against an isolated database in the project's local PostgreSQL cluster."""
import base64
from contextlib import contextmanager
from hashlib import scrypt
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import psycopg
from PIL import Image, ImageDraw
from psycopg import sql
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, DigitalXRayImageStorageForPresentation, generate_uid

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
CONFIG = json.loads((LOCAL / "database.json").read_text(encoding="utf-8"))
CASE = "ortolab_check_" + secrets.token_hex(6)
ROLE = CASE + "_api"
FILES = LOCAL / CASE
PASSWORD = secrets.token_hex(24)
ADMIN = f"postgresql://ortolab:{CONFIG['password']}@127.0.0.1:{CONFIG['port']}/postgres"
ADMIN_DATABASE = ADMIN.rsplit("/", 1)[0] + "/" + CASE
RUNTIME = f"postgresql://{ROLE}:{PASSWORD}@127.0.0.1:{CONFIG['port']}/{CASE}"
USER_PASSWORD = "test-account-only-42!"
POINTS = dict(zip(
    "pc1 pc2 pmo1 pmo2 pmo3 pmo4 pms1 pms2 pt1 pt2 pt3 pt4".split(),
    [dict(x=x, y=y) for x, y in [(80, 380), (155, 350), (300, 310), (305, 285), (355, 330), (360, 305),
                              (245, 365), (375, 385), (120, 250), (125, 205), (185, 275), (200, 230)]],
))


def fixture():
    meta = FileMetaDataset()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.MediaStorageSOPClassUID = DigitalXRayImageStorageForPresentation
    meta.MediaStorageSOPInstanceUID = generate_uid()
    data = FileDataset(None, {}, file_meta=meta, preamble=bytes(128))
    data.SOPClassUID, data.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    data.Rows = data.Columns = 800
    data.SamplesPerPixel, data.PhotometricInterpretation = 1, "MONOCHROME2"
    data.BitsAllocated, data.BitsStored, data.HighBit, data.PixelRepresentation = 16, 12, 11, 0
    data.PixelData = b"\x01\x00" * (data.Rows * data.Columns)
    buf = io.BytesIO()
    data.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def encoded_test_image(mask=False):
    image = Image.new("L", (512, 512), color=0 if mask else 34)
    ImageDraw.Draw(image).rectangle((78, 209, 372, 380), fill=255 if mask else 141)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if (not self.headers.get("Content-Type", "").startswith("multipart/form-data;")
                or b'name="dicom"' not in body or b'name="side"' not in body or b"\r\n\r\nright\r\n" not in body):
            self.send_error(400)
            return
        response = json.dumps({
            "modelVersion": "local-integration-fixture",
            "preview": encoded_test_image(),
            "masks": dict.fromkeys(("t", "c", "m1", "m5", "n"), encoded_test_image(mask=True)),
            "points": POINTS,
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


def status(response, expected):
    if response.status_code != expected:
        raise AssertionError((response.request.url.path, expected, response.status_code, response.text[:220]))
    return response


def register(client, email, name):
    return status(client.post("/api/auth/register", json={"email": email, "name": name, "password": USER_PASSWORD}), 200)


def checks(origin):
    common = {"base_url": origin, "headers": {"X-Ortolab-Request": "1"}, "timeout": 20, "trust_env": False}
    with httpx.Client(**common) as owner, httpx.Client(**common) as reviewer, httpx.Client(**common) as anonymous:
        status(anonymous.get("/api/experiments"), 401)
        status(anonymous.get("/api/example-assets/ornek/x.jpg"), 401)
        status(anonymous.get("/api/health", headers={"Host": "example.invalid"}), 400)
        status(anonymous.post("/api/auth/login", json={"email": "owner@example.test", "password": "x" * 20000}), 413)
        response = register(owner, "owner@example.test", "Ada O'Neil")
        assert response.json()["user"]["name"] == "Ada O'Neil"
        assert {"httponly", "samesite=strict"} <= {item.strip().lower() for item in response.headers["set-cookie"].split(";")}
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert "script-src 'self'" in response.headers["content-security-policy"]
        assert response.headers["cache-control"] == "no-store"
        example_available = response.json()["exampleAvailable"]
        asset = status(owner.get("/api/example-assets/ornek/x.jpg"), 200 if example_available else 404)
        assert asset.headers["cache-control"] == "no-store"
        status(owner.post("/api/experiments/example", headers={"Origin": "https://example.invalid"}), 403)
        status(httpx.post(origin + "/api/experiments/example", cookies=owner.cookies, trust_env=False), 403)
        reviewer_id = register(reviewer, "reviewer@example.test", "İnceleyen").json()["user"]["id"]

        example = status(owner.post("/api/experiments/example"), 200 if example_available else 404)
        if example_available:
            example_route = "/api/experiments/" + example.json()["id"]
            reference = status(owner.get(example_route), 200).json()["baseRun"]["referenceValues"]
            report = status(owner.post(example_route + "/reports", json={"revisionId": "base"}), 201).json()
            assert report["values"] == reference
            assert status(owner.get(example_route + "/reports/" + report["id"] + "/pdf"), 200).content.startswith(b"%PDF-")

        data = fixture()
        status(owner.post("/api/experiments", data={"side": "right"},
                          files={"dicom": ("deneme.txt", b"This is a text file.", "text/plain")}), 400)
        upload = status(owner.post("/api/experiments", data={"side": "right"},
                                   files={"dicom": ("deneme.dcm", data, "application/dicom")}), 201).json()
        route = "/api/experiments/" + upload["id"]
        status(reviewer.get(route), 404)
        for _ in range(40):
            original = status(owner.get(route), 200).json()
            if original["status"] in {"ready", "failed"}:
                break
            time.sleep(.25)
        assert original["status"] == "ready", original["status"]
        assert original["baseRun"]["modelVersion"] == "local-integration-fixture"
        assert len(original["baseRun"]["points"]) == 12
        status(owner.get(route + "/masks/t"), 200)
        flags = dict(feedback=False, correct=False, report=False, dicom=False, download=False)

        def share(path, **changes):
            status(owner.put(path + "/shares", json={"email": "reviewer@example.test", "permissions": {**flags, **changes}}), 204)

        share(route)
        status(reviewer.get(route + "/image"), 200)
        status(reviewer.get(route + "/dicom"), 403)
        status(reviewer.get(route + "/exports/permission"), 403)
        status(reviewer.post(route + "/feedback", json={"revisionId": "base", "message": "Görüş"}), 403)
        share(route, feedback=True, correct=True, report=True, dicom=True)
        assert status(reviewer.get(route + "/dicom"), 200).content == data
        stored = list(FILES.glob("*.dcm"))
        assert len(stored) == 1 and stored[0].read_bytes().startswith(b"ORTOLAB-AES1")
        assert stored[0].read_bytes() != data
        status(reviewer.post(route + "/feedback", json={"revisionId": "base", "message": "Bir ölçüm notu"}), 201)
        revision = status(reviewer.post(route + "/revisions", json={
            "parentId": "base", "points": {**original["baseRun"]["points"], "pc1": {"x": 106, "y": 351}},
            "strokes": [{"bone": "c", "mode": "paint", "radius": 5, "points": [{"x": 106, "y": 351}]}],
        }), 201).json()
        report = status(owner.post(route + "/reports", json={"revisionId": "base", "note": "Kaynak ölçümü"}), 201).json()
        assert report["values"].keys() == {"CPA", "C5MA", "LTCA", "T1MA"}
        pdf = route + "/reports/" + report["id"] + "/pdf"
        status(reviewer.get(pdf), 403)
        assert status(owner.get(pdf), 200).content.startswith(b"%PDF-")
        corrected = status(owner.post(route + "/reports", json={"revisionId": revision["id"]}), 201).json()
        assert corrected["values"]["CPA"] != report["values"]["CPA"]
        status(owner.delete(route + "/shares/" + reviewer_id), 204)
        status(reviewer.get(route), 404)

        with psycopg.connect(ADMIN_DATABASE) as admin:
            legacy_id = admin.execute("""
                INSERT INTO foot_analysis.app_users (auth_issuer,auth_subject,display_name,email)
                VALUES ('local',%s,'Eski hesap','legacy@example.test') RETURNING id
            """, (str(uuid4()),)).fetchone()[0]
            salt = secrets.token_bytes(16)
            digest = scrypt(USER_PASSWORD.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
            admin.execute("INSERT INTO foot_analysis.auth_credentials (user_id,email,password_hash) VALUES (%s,%s,%s)",
                          (legacy_id, "legacy@example.test", salt.hex() + ":" + digest.hex()))
        status(anonymous.post("/api/auth/login", json={"email": "legacy@example.test", "password": USER_PASSWORD}), 200)
        with psycopg.connect(ADMIN_DATABASE) as admin:
            migrated = admin.execute("SELECT password_hash FROM foot_analysis.auth_credentials WHERE user_id=%s",
                                     (legacy_id,)).fetchone()[0]
            assert migrated.startswith("$argon2id$")
        with psycopg.connect(RUNTIME) as limited:
            assert limited.execute("""
                SELECT has_schema_privilege(current_user,'foot_analysis','CREATE'),
                       has_table_privilege(current_user,'foot_analysis.experiments','DELETE')
            """).fetchone() == (False, False)
        status(anonymous.post("/api/auth/logout"), 204)
        status(anonymous.get("/api/experiments"), 401)
        for _ in range(10):
            status(anonymous.post("/api/auth/login", json={"email": "unused@example.test", "password": USER_PASSWORD}), 401)
        limited = status(anonymous.post("/api/auth/login", json={"email": "unused@example.test", "password": USER_PASSWORD}), 429)
        assert limited.headers["retry-after"] == "900"
    print("Python entegrasyon testi geçti: yetki yalıtımı, bağlanmış parametreler, şifreli DICOM, PDF, model ve oturum.")


@contextmanager
def running_app(env, host=None):
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    origin = f"https://{host}" if host else address
    proxy_headers = {"Host": host, "X-Forwarded-Proto": "https", "X-Forwarded-For": "192.0.2.14"} if host else {}
    child_env = {**env, "APP_PORT": str(port), "APP_ORIGIN": origin}
    child = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=child_env)
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            for _ in range(70):
                if child.poll() is not None:
                    raise RuntimeError("Python test sunucusu kapandı.")
                try:
                    if client.get(address + "/api/health", headers=proxy_headers).is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.15)
            else:
                raise RuntimeError("Python test sunucusu başlatılamadı.")
        yield address, proxy_headers
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=10)


def production_checks(address, proxy_headers):
    with httpx.Client(base_url=address, trust_env=False) as client:
        status(client.get("/api/health", headers={"Host": proxy_headers["Host"]}), 400)
        forwarded = {**proxy_headers, "X-Ortolab-Request": "1"}
        session = status(client.get("/api/auth/session", headers=forwarded), 200)
        data = session.json()
        assert data["user"] is None and not data["demoAvailable"] and not data["registrationAvailable"]
        assert session.headers["strict-transport-security"] == "max-age=31536000"
        status(client.get("/api/example-assets/ornek/x.jpg", headers=forwarded), 401)
        status(client.get("/ornek/x.jpg", headers=forwarded), 404)
        status(client.post("/api/auth/demo", headers=forwarded), 404)
        status(client.post("/api/auth/register", headers=forwarded, json={
            "email": "open@example.test", "name": "Deneme", "password": USER_PASSWORD,
        }), 403)
        login = status(client.post("/api/auth/login", headers=forwarded, json={
            "email": "owner@example.test", "password": USER_PASSWORD,
        }), 200)
        secure_cookie = next(value for value in login.headers.get_list("set-cookie") if value.startswith("__Host-ortolab_session="))
        attributes = {part.strip().lower() for part in secure_cookie.split(";")[1:]}
        assert {"secure", "httponly", "samesite=strict", "path=/"} <= attributes
        assert not any(attribute.startswith("domain=") for attribute in attributes)
    print("Üretim ayarları doğrulandı: HTTPS, güvenli çerez, kapalı demo ve kimlik doğrulamalı referans görselleri.")


def main():
    stub = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    thread = threading.Thread(target=stub.serve_forever, daemon=True)
    thread.start()
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(CASE)))
        try:
            env = {
                **os.environ, "DATABASE_ADMIN_URL": ADMIN_DATABASE, "DATABASE_URL": RUNTIME,
                "APP_ENV": "development", "APP_HOST": "127.0.0.1",
                "APP_REGISTRATION": "1", "APP_DEMO": "0", "APP_FILES_DIR": str(FILES),
                "APP_STORAGE_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
                "MODEL_URL": f"http://127.0.0.1:{stub.server_port}/predict", "MODEL_TOKEN": "",
            }
            subprocess.run([sys.executable, "-m", "backend.migrate"], cwd=ROOT, env=env, check=True)
            del env["DATABASE_ADMIN_URL"]
            with running_app(env) as (address, _):
                checks(address)
            env.update(APP_ENV="production", APP_TRUSTED_PROXY_IP="127.0.0.1", APP_DEMO="1", MODEL_URL="")
            with running_app(env, host="ortolab.example.test") as (address, proxy_headers):
                production_checks(address, proxy_headers)
        finally:
            stub.shutdown()
            stub.server_close()
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(CASE)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(ROLE)))
            if FILES.is_dir():
                target = FILES.resolve()
                if target.parent != LOCAL.resolve() or not re.fullmatch(r"ortolab_check_[0-9a-f]{12}", target.name):
                    raise RuntimeError("Geçici test dosyalarının konumu doğrulanamadı.")
                shutil.rmtree(target)


if __name__ == "__main__":
    main()

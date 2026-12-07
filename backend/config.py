import os
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
for name, value in dotenv_values(ROOT / ".env").items():
    if value is not None and name in {
        "DATABASE_URL", "APP_FILES_DIR", "APP_HOST", "APP_PORT", "APP_ORIGIN", "APP_ENV",
        "APP_DEMO", "APP_REGISTRATION", "APP_STORAGE_KEY", "APP_TRUSTED_PROXY_IP", "MODEL_URL", "MODEL_TOKEN",
    }:
        os.environ.setdefault(name, value)
WEB = ROOT / "arayuz" / "dist"
SAMPLES = ROOT / "arayuz" / "public"
EXAMPLE_SEED = ROOT / "ornek-vaka.sql"
EXAMPLE_AVAILABLE = EXAMPLE_SEED.is_file() and (SAMPLES / "ornek" / "x.jpg").is_file()
FILES = Path(os.getenv("APP_FILES_DIR", ROOT / ".local" / "files")).resolve()
HOST = os.getenv("APP_HOST", "127.0.0.1")
PORT = int(os.getenv("APP_PORT", "4173"))
PRODUCTION = os.getenv("APP_ENV", "development") == "production"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
parsed_origin = urlparse(os.getenv("APP_ORIGIN", f"http://127.0.0.1:{PORT}"))
if (
    parsed_origin.scheme not in {"http", "https"} or not parsed_origin.hostname
    or parsed_origin.username or parsed_origin.password or parsed_origin.path not in {"", "/"}
    or parsed_origin.query or parsed_origin.fragment
):
    raise RuntimeError("APP_ORIGIN geçerli bir HTTP veya HTTPS origin olmalı.")
ORIGIN = f"{parsed_origin.scheme}://{parsed_origin.netloc}"
SECURE = parsed_origin.scheme == "https"
if PRODUCTION and not SECURE:
    raise RuntimeError("Üretim ortamında APP_ORIGIN HTTPS olmalı.")
PROXY_IP = str(ip_address(os.getenv("APP_TRUSTED_PROXY_IP", "127.0.0.1"))) if PRODUCTION else None
if "*" in parsed_origin.hostname:
    raise RuntimeError("APP_ORIGIN kesin sunucu adını içermeli.")
if not PRODUCTION and (HOST not in LOOPBACK or parsed_origin.hostname not in LOOPBACK):
    raise RuntimeError("Geliştirme sunucusu loopback adresi kullanır.")
if any(FILES == path or FILES.is_relative_to(path) for path in (WEB.resolve(), SAMPLES.resolve())):
    raise RuntimeError("Özel dosya deposu statik yayın dizininin dışında olmalı.")

HOSTS = {parsed_origin.hostname}
ORIGINS = {ORIGIN}
if not PRODUCTION:
    HOSTS.update(LOOPBACK)
    ORIGINS.update({"http://127.0.0.1:5173", "http://localhost:5173"})

DEMO = EXAMPLE_AVAILABLE and not PRODUCTION and os.getenv("APP_DEMO") == "1"
REGISTRATION = not PRODUCTION and os.getenv("APP_REGISTRATION", "1") == "1"
MODEL_URL = os.getenv("MODEL_URL") or None
if MODEL_URL:
    model = urlparse(MODEL_URL)
    if model.scheme not in {"http", "https"} or not model.hostname or model.username or model.password or model.fragment:
        raise RuntimeError("MODEL_URL geçerli bir HTTP veya HTTPS adresi olmalı.")
    if PRODUCTION and model.scheme != "https" and model.hostname not in LOOPBACK:
        raise RuntimeError("Üretimde uzak model servisi HTTPS kullanmalı.")

MAX_DICOM = 64 * 1024 * 1024
MAX_UPLOAD = MAX_DICOM + 65536
MAX_JSON = 2 * 1024 * 1024

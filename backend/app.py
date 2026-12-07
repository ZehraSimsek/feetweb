import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from psycopg import Error as DatabaseError
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles

from . import db
from .api import api, file_response
from .config import DEMO, HOST, HOSTS, LOOPBACK, MODEL_URL, PORT, PRODUCTION, PROXY_IP, SAMPLES, WEB
from .model import start_worker
from .reports import REFERENCE_ASSETS
from .security import Guard, auth, client_host, current_user, fail
from .storage import key_bytes

logger = logging.getLogger("ortolab.api")
EXAMPLE_ASSETS = {path.relative_to(SAMPLES).as_posix() for path in (SAMPLES / "ornek").rglob("*.jpg") if path.is_file()}


@asynccontextmanager
async def lifespan(_):
    key_bytes()
    db.open_db()
    stop, thread = start_worker()
    try:
        yield
    finally:
        if stop:
            stop.set()
            thread.join(timeout=2)
        db.close_db()


app = FastAPI(
    title="OrtoLab", lifespan=lifespan, debug=False,
    docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(HOSTS), www_redirect=False)
app.add_middleware(Guard)


@app.exception_handler(HTTPException)
async def http_error(_, error):
    return JSONResponse({"error": str(error.detail)}, error.status_code, headers=error.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_, __):
    return JSONResponse({"error": "Girilen alanları kontrol et."}, 422)


@app.exception_handler(DatabaseError)
async def database_error(_, error):
    logger.error("database_error sqlstate=%s", error.sqlstate)
    return JSONResponse({"error": "Veritabanı işlemi tamamlanamadı."}, 503)


@app.exception_handler(Exception)
async def server_error(_: Request, error: Exception):
    logger.error("request_error kind=%s", type(error).__name__)
    return JSONResponse({"error": "İşlem tamamlanamadı."}, 500, headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health():
    db.one("SELECT 1")
    return {"ready": True, "modelConfigured": bool(MODEL_URL)}


@app.get("/api/example-assets/{asset:path}")
def example_asset(asset: str, request: Request, user=Depends(current_user)):
    if not user and not (DEMO and client_host(request) in LOOPBACK and asset in EXAMPLE_ASSETS):
        fail(401, "Oturum açman gerekiyor.")
    if asset not in EXAMPLE_ASSETS and asset not in REFERENCE_ASSETS:
        fail(404, "Örnek görsel bulunamadı.")
    return file_response("sample:" + asset)


app.include_router(auth, prefix="/api")
app.include_router(api, prefix="/api")


@app.api_route("/api/{missing:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def unknown_api(missing: str):
    return JSONResponse({"error": "API adresi bulunamadı."}, 404)


if PRODUCTION and (not (WEB / "index.html").is_file()
                   or any((WEB / folder).exists() for folder in ("ornek", "olcum-belgesi"))):
    raise RuntimeError("Üretim için React uygulamasını npm run build ile yeniden derle.")
if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="react")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(app, host=HOST, port=PORT, server_header=False,
                proxy_headers=PRODUCTION, forwarded_allow_ips=PROXY_IP, access_log=not PRODUCTION,
                limit_concurrency=60, timeout_keep_alive=5)

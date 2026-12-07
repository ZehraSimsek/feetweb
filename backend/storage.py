import base64
import os
import re
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import FILES, PRODUCTION, ROOT, SAMPLES

MAGIC = b"ORTOLAB-AES1\x00"
PRIVATE_KEY = re.compile(r"^[a-f0-9-]{36}\.(?:dcm|png|jpg|pdf)$")
MEDIA_TYPES = {"dcm": "application/dicom", "png": "image/png", "jpg": "image/jpeg", "pdf": "application/pdf"}


def key_bytes():
    encoded = os.getenv("APP_STORAGE_KEY")
    if encoded:
        result = base64.b64decode(encoded, altchars=b"-_", validate=True)
        if len(result) != 32:
            raise RuntimeError("APP_STORAGE_KEY, Base64 kodlu 32 baytlık anahtar olmalı.")
        return result
    if PRODUCTION:
        raise RuntimeError("Üretimde APP_STORAGE_KEY gerekli.")
    path = ROOT / ".local" / "media.key"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
                target.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    result = path.read_bytes()
    if len(result) != 32:
        raise RuntimeError("Yerel dosya anahtarı okunamadı.")
    return result


def stored_path(key):
    if key.startswith("sample:"):
        path = (SAMPLES / key.removeprefix("sample:")).resolve()
        if not path.is_relative_to(SAMPLES.resolve()):
            raise ValueError("Geçersiz örnek dosya anahtarı.")
        return path
    if not PRIVATE_KEY.fullmatch(key):
        raise ValueError("Geçersiz dosya anahtarı.")
    path = (FILES / key).resolve()
    if path.parent != FILES:
        raise ValueError("Geçersiz depo konumu.")
    return path


def encrypt(key, content):
    nonce = secrets.token_bytes(12)
    return MAGIC + nonce + AESGCM(key_bytes()).encrypt(nonce, content, key.encode("ascii"))


def decrypt(key, ciphertext):
    offset = len(MAGIC)
    return AESGCM(key_bytes()).decrypt(
        ciphertext[offset:offset + 12], ciphertext[offset + 12:], key.encode("ascii")
    )


def read_stored(key):
    data = stored_path(key).read_bytes()
    if key.startswith("sample:"):
        return data
    if not data.startswith(MAGIC):
        raise ValueError("Özel dosyada şifreli depo biçimi bulunamadı.")
    return decrypt(key, data)


def store(content, extension):
    if extension not in MEDIA_TYPES:
        raise ValueError("Geçersiz dosya türü.")
    FILES.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = f"{uuid4()}.{extension}"
    path = stored_path(key)
    ciphertext = encrypt(key, content)
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
            target.write(ciphertext)
    except FileExistsError:
        raise
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return key


def discard(key):
    if not key.startswith("sample:"):
        stored_path(key).unlink(missing_ok=True)


def protect_legacy_files():
    if not FILES.is_dir():
        return 0
    count = 0
    for path in FILES.iterdir():
        if not PRIVATE_KEY.fullmatch(path.name) or not path.is_file() or path.is_symlink():
            continue
        content = path.read_bytes()
        if content.startswith(MAGIC):
            continue
        ciphertext = encrypt(path.name, content)
        if decrypt(path.name, ciphertext) != content:
            raise RuntimeError("Eski dosyanın şifreli kopyası doğrulanamadı.")
        with NamedTemporaryFile(dir=FILES, prefix=".encrypt-", delete=False) as target:
            temp = Path(target.name)
            try:
                target.write(ciphertext)
                target.flush()
                os.fsync(target.fileno())
            except BaseException:
                target.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        count += 1
    return count


if __name__ == "__main__":
    print(f"{protect_legacy_files()} eski özel dosya şifrelendi.")

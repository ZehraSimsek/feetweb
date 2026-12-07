"""Provision a named user from a terminal on the application host."""
import argparse
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError

from . import db
from .security import Register, create_account


def main():
    parser = argparse.ArgumentParser(description="OrtoLab kullanıcı hesabı oluştur.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    password = getpass("Parola (en az 15 karakter): ")
    if password != getpass("Parolayı tekrar gir: "):
        raise SystemExit("Parolalar eşleşmedi.")
    try:
        account = Register(email=args.email, name=args.name, password=password)
    except ValidationError:
        raise SystemExit("Ad, e-posta veya parola gereksinimlerini kontrol et.") from None
    db.open_db()
    try:
        user = create_account(account)
    except HTTPException as error:
        raise SystemExit(str(error.detail)) from None
    finally:
        db.close_db()
    print(f"OrtoLab hesabı oluşturuldu (kullanıcı {user['id']}).")


if __name__ == "__main__":
    main()

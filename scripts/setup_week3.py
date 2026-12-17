"""Provision a local sandbox credential without displaying its value."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

from src.week3.http_sandbox import ROOT


def main():
    load_dotenv(ROOT / ".env")
    directory = Path(os.getenv("WEEK3_DATA_DIR", str(ROOT / "logs/week3")))
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / "sandbox.token"
    try:
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        print("Local sandbox credential already exists.")
        return
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(secrets.token_urlsafe(32) + "\n")
    print("Created the local sandbox credential for the Harbourline demo customer.")


if __name__ == "__main__":
    main()

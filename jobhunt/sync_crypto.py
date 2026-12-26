"""Authenticated encryption helper for CI seen.json artifact sync."""
from __future__ import annotations

import base64
import hashlib
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def _derive_fernet_key(secret: str) -> bytes:
    """Return a valid 32-byte urlsafe-base64 Fernet key from any non-empty secret."""
    cleaned = (secret or "").strip()
    if not cleaned:
        raise ValueError("SYNC_ENCRYPTION_KEY is missing or empty.")
    try:
        decoded = base64.urlsafe_b64decode(cleaned.encode("ascii"))
        if len(decoded) == 32:
            return base64.urlsafe_b64encode(decoded)
    except Exception:
        pass
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_bytes(data: bytes, secret: str) -> bytes:
    """Encrypt bytes with authenticated Fernet AEAD."""
    return Fernet(_derive_fernet_key(secret)).encrypt(data)


def decrypt_bytes(token: bytes, secret: str) -> bytes:
    """Decrypt bytes with authenticated Fernet AEAD, raising ValueError on failure."""
    try:
        return Fernet(_derive_fernet_key(secret)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt CI store artifact (invalid key or corrupt payload).") from exc


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 3 or args[0] not in {"encrypt", "decrypt"}:
        print("usage: python -m jobhunt.sync_crypto <encrypt|decrypt> <in_path> <out_path>", file=sys.stderr)
        return 2
    mode, src_s, dst_s = args
    secret = os.environ.get("SYNC_ENCRYPTION_KEY", "")
    src = Path(src_s)
    dst = Path(dst_s)
    payload = src.read_bytes()
    out = encrypt_bytes(payload, secret) if mode == "encrypt" else decrypt_bytes(payload, secret)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

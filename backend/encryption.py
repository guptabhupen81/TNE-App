"""AES-GCM encrypted backup helpers used by /backup routes."""
import os
import json
import base64
from fastapi import HTTPException
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

BACKUP_VERSION = 1


def derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=480000)
    return kdf.derive(password.encode('utf-8'))


def encrypt_backup(data: dict, password: str) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = derive_key(password, salt)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, payload, None)
    header = BACKUP_VERSION.to_bytes(2, 'big')
    return base64.b64encode(header + salt + nonce + ct).decode('ascii')


def decrypt_backup(blob: str, password: str) -> dict:
    raw = base64.b64decode(blob)
    # version = int.from_bytes(raw[:2], 'big')  # noqa: ERA001 — reserved for future use
    salt = raw[2:18]
    nonce = raw[18:30]
    ct = raw[30:]
    key = derive_key(password, salt)
    aesgcm = AESGCM(key)
    try:
        plaintext = aesgcm.decrypt(nonce, ct, None)
    except Exception:
        raise HTTPException(status_code=400, detail="Wrong password or corrupted backup")
    return json.loads(plaintext.decode('utf-8'))

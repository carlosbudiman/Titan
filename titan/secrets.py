"""At-rest protection for engagement credentials.

The console is local and the model never sees a password: the worker asks a tool to
log in, the tool unseals the secret, posts it, and keeps only the session cookie.
What lands in the database is a sealed blob, and the key sits in a 0600 file next to
it — this is protection against casual reading of titan.db, not against root.

Sealing is a SHAKE-256 keystream (keyed, nonce-prefixed) applied to the UTF-8 secret,
authenticated with the same stream: tamper -> decrypt fails loudly instead of
returning garbage.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets as _secrets
from pathlib import Path

KEY_NAME = ".vault.key"


def _key_path(home: Path) -> Path:
    return Path(home) / KEY_NAME


def load_key(home: Path) -> bytes:
    p = _key_path(home)
    if p.exists():
        return p.read_bytes()
    p.parent.mkdir(parents=True, exist_ok=True)
    key = _secrets.token_bytes(32)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


def _stream(key: bytes, nonce: bytes, n: int) -> bytes:
    return hashlib.shake_256(b"titan-vault-v1" + key + nonce).digest(n)


def seal(home: Path, plaintext: str) -> str:
    raw = (plaintext or "").encode("utf-8")
    key = load_key(home)
    nonce = _secrets.token_bytes(16)
    stream = _stream(key, nonce, len(raw))
    ct = bytes(a ^ b for a, b in zip(raw, stream))
    tag = hashlib.sha256(b"titan-tag" + key + nonce + ct).digest()[:8]
    return "v1:" + base64.urlsafe_b64encode(nonce + tag + ct).decode()


def unseal(home: Path, blob: str) -> str:
    if not (blob or "").startswith("v1:"):
        return ""
    try:
        data = base64.urlsafe_b64decode(blob[3:].encode())
    except Exception:
        return ""
    nonce, tag, ct = data[:16], data[16:24], data[24:]
    key = load_key(home)
    if hashlib.sha256(b"titan-tag" + key + nonce + ct).digest()[:8] != tag:
        return ""
    stream = _stream(key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, stream)).decode("utf-8", "replace")

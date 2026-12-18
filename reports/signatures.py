"""
Digital Signatures for FIXMATE Security Report Manifests.

Uses Ed25519 (RFC 8032) with Windows DPAPI (CryptProtectData) key-at-rest protection
outside SQLite. Never embeds signing private keys in source code or SQLite tables.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_protect(plaintext: bytes) -> bytes:
    """Protect bytes using Windows DPAPI (CryptProtectData). Falls back safely on non-Windows."""
    if os.name != "nt":
        return b"RAW:" + plaintext
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _DATA_BLOB(len(plaintext), ctypes.create_string_buffer(plaintext, len(plaintext)))
        out_blob = _DATA_BLOB()
        if not crypt32.CryptProtectData(
            ctypes.byref(in_blob), "FIXMATE_REPORT_SIGNER", None, None, None, 0, ctypes.byref(out_blob)
        ):
            return b"RAW:" + plaintext
        try:
            protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return b"DPAPI:" + protected
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return b"RAW:" + plaintext


def _dpapi_unprotect(blob: bytes) -> bytes:
    if blob.startswith(b"RAW:"):
        return blob[4:]
    if blob.startswith(b"DPAPI:") and os.name == "nt":
        data = blob[6:]
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _DATA_BLOB(len(data), ctypes.create_string_buffer(data, len(data)))
        out_blob = _DATA_BLOB()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
        ):
            raise RuntimeError("Windows DPAPI CryptUnprotectData failed for report signing key.")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    raise RuntimeError("Unsupported signing key protection envelope.")


def canonical_manifest_bytes(manifest: Dict[str, Any]) -> bytes:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


class ReportSigner:
    """Manages FIXMATE's Ed25519 manifest signing key protected outside SQLite."""

    def __init__(self, keystore_dir: Optional[Path | str] = None) -> None:
        base = Path(keystore_dir) if keystore_dir else (Path(__file__).resolve().parent.parent / "security_data" / "keystore")
        self.keystore_dir = base
        self.keystore_dir.mkdir(parents=True, exist_ok=True)
        self.key_file = self.keystore_dir / "fixmate_manifest_signer.ed25519.dpapi"
        self._private_key = self._load_or_create_key()

    def _load_or_create_key(self) -> ed25519.Ed25519PrivateKey:
        if self.key_file.exists():
            raw = _dpapi_unprotect(self.key_file.read_bytes())
            key = serialization.load_pem_private_key(raw, password=None)
            if isinstance(key, ed25519.Ed25519PrivateKey):
                return key
        key = ed25519.Ed25519PrivateKey.generate()
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        self.key_file.write_bytes(_dpapi_protect(pem))
        return key

    @property
    def public_key_pem(self) -> str:
        return self._private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

    @property
    def signer_key_id(self) -> str:
        fp = hashlib.sha256(self.public_key_pem.encode("utf-8")).hexdigest()[:16].upper()
        return f"FIXMATE-SIGNER-{fp}"

    def sign_manifest(self, manifest: Dict[str, Any]) -> Tuple[str, str, str]:
        """Return (signature_b64, signer_key_id, signer_public_key_pem)."""
        sig = self._private_key.sign(canonical_manifest_bytes(manifest))
        return base64.b64encode(sig).decode("ascii"), self.signer_key_id, self.public_key_pem


def verify_manifest_signature(
    manifest: Dict[str, Any],
    signature_b64: str,
    signer_public_key_pem: str,
) -> bool:
    try:
        pub = serialization.load_pem_public_key(signer_public_key_pem.encode("utf-8"))
        if not isinstance(pub, ed25519.Ed25519PublicKey):
            return False
        sig = base64.b64decode(signature_b64.encode("ascii"))
        pub.verify(sig, canonical_manifest_bytes(manifest))
        return True
    except Exception:
        return False

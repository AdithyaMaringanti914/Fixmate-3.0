"""
Envelope Encryption for FIXMATE Official Security Reports.

Cryptographic Construction:
1. Random 256-bit Data Encryption Key (DEK) per report via OS CSPRNG (os.urandom(32)).
2. Random 96-bit nonce via OS CSPRNG (os.urandom(12)).
3. Report payload encrypted with AES-256-GCM (authenticated encryption with AAD).
4. DEK wrapped independently for each authorized official using RSA-OAEP (SHA-256).
5. Plaintext SHA-256 and ciphertext SHA-256 integrity hashes recorded.

Official private keys are NEVER handled or stored by FIXMATE during report creation.
Decryption occurs strictly in the authorized official's cryptographic environment using their private key.
"""

from __future__ import annotations

import base64
import hashlib
import os
from typing import Any, Dict, List

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wrap_dek_for_recipient(dek: bytes, recipient_public_key_pem: str) -> str:
    pub = serialization.load_pem_public_key(recipient_public_key_pem.encode("utf-8"))
    if not isinstance(pub, rsa.RSAPublicKey):
        raise ValueError("Recipient public key must be RSA for RSA-OAEP-SHA256 DEK wrapping.")
    wrapped = pub.encrypt(
        dek,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )
    return base64.b64encode(wrapped).decode("ascii")


def envelope_encrypt_payload(
    *,
    report_uid: str,
    report_format: str,
    plaintext_bytes: bytes,
    recipients: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Encrypt report bytes with a fresh AES-256-GCM DEK and wrap the DEK for each authorized recipient.
    Returns an encrypted archive dictionary containing ZERO plaintext.
    """
    if not recipients:
        raise ValueError("At least one active authorized official public key is required to encrypt a report.")

    dek = os.urandom(32)  # 256-bit AES key
    nonce = os.urandom(12)  # 96-bit GCM nonce
    aad = f"FIXMATE-REPORT-V1|{report_uid}|{report_format}".encode("utf-8")

    aesgcm = AESGCM(dek)
    ciphertext = aesgcm.encrypt(nonce, plaintext_bytes, aad)

    wrapped_keys: Dict[str, str] = {}
    for rec in recipients:
        wrapped_keys[rec["key_id"]] = wrap_dek_for_recipient(dek, rec["public_key_pem"])

    plaintext_hash = sha256_hex(plaintext_bytes)
    ciphertext_hash = sha256_hex(ciphertext)

    # Best-effort overwrite local reference to DEK
    del dek

    return {
        "schema": "fixmate.encrypted_report.v1",
        "report_uid": report_uid,
        "report_format": report_format,
        "encryption_algorithm": "AES-256-GCM+RSA-OAEP-SHA256",
        "aad": aad.decode("utf-8"),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "plaintext_sha256": plaintext_hash,
        "ciphertext_sha256": ciphertext_hash,
        "wrapped_keys": wrapped_keys,
    }


def envelope_decrypt_payload(
    *,
    encrypted_bundle: Dict[str, Any],
    recipient_key_id: str,
    official_private_key_pem: str,
    private_key_password: bytes | None = None,
) -> bytes:
    """
    Official-side decryption helper (runs in the authorized official's cryptographic environment).
    Unwraps the report DEK using the official's private key, decrypts AES-256-GCM, and verifies SHA-256.
    """
    wrapped_map = encrypted_bundle.get("wrapped_keys") or {}
    wrapped_b64 = wrapped_map.get(recipient_key_id)
    if not wrapped_b64:
        raise PermissionError(f"Recipient key '{recipient_key_id}' is not authorized in this encrypted report.")

    priv = serialization.load_pem_private_key(
        official_private_key_pem.encode("utf-8"),
        password=private_key_password,
    )
    if not isinstance(priv, rsa.RSAPrivateKey):
        raise ValueError("Official private key must be an RSA private key.")

    try:
        dek = priv.decrypt(
            base64.b64decode(wrapped_b64.encode("ascii")),
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )
    except Exception as exc:
        raise PermissionError("Private key failed to unwrap report DEK (unauthorized key or tampered bundle).") from exc

    nonce = base64.b64decode(encrypted_bundle["nonce_b64"].encode("ascii"))
    ciphertext = base64.b64decode(encrypted_bundle["ciphertext_b64"].encode("ascii"))
    aad = (encrypted_bundle.get("aad") or "").encode("utf-8")

    # Verify ciphertext integrity before decrypting
    expected_ct_hash = encrypted_bundle.get("ciphertext_sha256", "")
    if expected_ct_hash and sha256_hex(ciphertext) != expected_ct_hash:
        raise ValueError("Ciphertext integrity check failed (SHA-256 mismatch).")

    plaintext = AESGCM(dek).decrypt(nonce, ciphertext, aad)

    expected_pt_hash = encrypted_bundle.get("plaintext_sha256", "")
    if expected_pt_hash and sha256_hex(plaintext) != expected_pt_hash:
        raise ValueError("Plaintext integrity check failed after decryption.")

    return plaintext

"""
Local-only Sensitive Data Classifier for FIXMATE DLP.

PRIVACY & SECURITY GUARANTEES:
- 100% local deterministic processing; NEVER transmits documents to external AI providers.
- Computes SHA-256 content fingerprints without retaining raw plaintext in alerts.
- Redacts every matched indicator before returning evidence.
"""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dlp.models import ClassificationFinding, ClassificationResult, SENSITIVITY_RANK


def _redact(value: str) -> str:
    """Data-minimized redaction preserving only structural hints, never full secrets."""
    s = (value or "").strip()
    if len(s) <= 4:
        return "[REDACTED]"
    if len(s) <= 8:
        return s[:1] + "***" + s[-1:]
    return s[:3] + "..." + s[-2:] + f" (len={len(s)})"


def _luhn_valid(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if len(nums) < 13 or len(nums) > 19:
        return False
    checksum = 0
    parity = len(nums) % 2
    for idx, n in enumerate(nums):
        if idx % 2 == parity:
            n *= 2
            if n > 9:
                n -= 9
        checksum += n
    return checksum % 10 == 0


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    freq: Dict[str, int] = {}
    for ch in text:
        freq[ch] = freq.get(ch, 0) + 1
    length = len(text)
    return -sum((c / length) * math.log2(c / length) for c in freq.values())


# Structured local detection rules (category, sensitivity, confidence, rule_name, regex)
DETECTION_RULES: List[Tuple[str, str, float, str, re.Pattern]] = [
    # Credentials & API Keys
    ("CREDENTIALS", "RESTRICTED", 0.98, "private_key_pem", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("API_KEYS", "RESTRICTED", 0.96, "aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("API_KEYS", "RESTRICTED", 0.95, "openai_or_anthropic_key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("API_KEYS", "RESTRICTED", 0.94, "github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{24,}\b")),
    ("API_KEYS", "RESTRICTED", 0.92, "google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("API_KEYS", "RESTRICTED", 0.88, "generic_api_key_assignment", re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret)\s*[:=]\s*['\"]?[A-Za-z0-9_\-/.+=]{16,}['\"]?")),
    ("PASSWORDS", "RESTRICTED", 0.90, "password_assignment", re.compile(r"(?i)\b(?:password|passwd|pwd|db_pass|smtp_pass)\s*[:=]\s*['\"]?[^\s'\"`]{6,}['\"]?")),
    # Government Identity Information
    ("GOVERNMENT_ID", "RESTRICTED", 0.92, "us_ssn", re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")),
    ("GOVERNMENT_ID", "CONFIDENTIAL", 0.86, "passport_or_national_id", re.compile(r"(?i)\b(?:passport\s*(?:no|number|#)|national\s*id|aadhaar|pan\s*number)\s*[:#-]?\s*[A-Z0-9 -]{6,18}\b")),
    # Financial & Bank Account Details
    ("BANK_ACCOUNT", "RESTRICTED", 0.90, "iban_pattern", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")),
    ("BANK_ACCOUNT", "CONFIDENTIAL", 0.88, "bank_routing_account", re.compile(r"(?i)\b(?:routing\s*(?:number|no|#)|swift\s*code|account\s*(?:number|no|#)|ifsc)\s*[:#-]?\s*[A-Z0-9-]{6,20}\b")),
    ("FINANCIAL_RECORDS", "CONFIDENTIAL", 0.82, "financial_statement_marker", re.compile(r"(?i)\b(?:quarterly\s+earnings|balance\s+sheet|payroll\s+register|tax\s+return|w-2|1099|wire\s+transfer\s+instructions)\b")),
    # Personal Information (PII)
    ("PII", "CONFIDENTIAL", 0.78, "email_address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PII", "CONFIDENTIAL", 0.76, "phone_number", re.compile(r"(?i)\b(?:phone|mobile|tel)\s*[:#-]?\s*\+?\d[\d\s\-()]{7,16}\b")),
    ("PII", "CONFIDENTIAL", 0.82, "dob_marker", re.compile(r"(?i)\b(?:date\s+of\s+birth|dob)\s*[:#-]?\s*\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b")),
    # Medical & Patient Records
    ("MEDICAL_RECORDS", "RESTRICTED", 0.88, "hipaa_patient_record", re.compile(r"(?i)\b(?:patient\s+(?:id|name|record)|medical\s+record\s+number|mrn\s*[:#]|icd-10|diagnosis\s*:|prescription\s*:|hipaa)\b")),
    # Contracts & Business-Confidential Documents
    ("CONTRACTS", "CONFIDENTIAL", 0.82, "contract_legal_marker", re.compile(r"(?i)\b(?:non-disclosure\s+agreement|master\s+services\s+agreement|indemnification|binding\s+arbitration|executed\s+contract|nda\s+agreement)\b")),
    ("BUSINESS_CONFIDENTIAL", "CONFIDENTIAL", 0.85, "confidential_classification_banner", re.compile(r"(?i)\b(?:strictly\s+confidential|company\s+confidential|internal\s+use\s+only|proprietary\s+and\s+confidential|trade\s+secret|board\s+minutes)\b")),
    # Proprietary Source Code
    ("PROPRIETARY_SOURCE_CODE", "CONFIDENTIAL", 0.80, "proprietary_source_header", re.compile(r"(?i)(?:all\s+rights\s+reserved.*proprietary|confidential\s+source\s+code|copyright\s+\d{4}.*do\s+not\s+distribute)")),
]

CREDIT_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

SENSITIVE_EXTENSIONS = {
    ".pem": ("CREDENTIALS", "RESTRICTED", 0.90),
    ".key": ("CREDENTIALS", "RESTRICTED", 0.90),
    ".pfx": ("CREDENTIALS", "RESTRICTED", 0.92),
    ".p12": ("CREDENTIALS", "RESTRICTED", 0.92),
    ".env": ("CREDENTIALS", "RESTRICTED", 0.88),
    ".kdbx": ("PASSWORDS", "RESTRICTED", 0.95),
    ".sql": ("FINANCIAL_RECORDS", "CONFIDENTIAL", 0.65),
    ".py": ("PROPRIETARY_SOURCE_CODE", "INTERNAL", 0.55),
    ".cpp": ("PROPRIETARY_SOURCE_CODE", "INTERNAL", 0.55),
    ".cs": ("PROPRIETARY_SOURCE_CODE", "INTERNAL", 0.55),
}

FILENAME_KEYWORDS = [
    (re.compile(r"(?i)(password|secret|credential|apikey|token|private[_-]?key)"), "CREDENTIALS", "RESTRICTED", 0.85),
    (re.compile(r"(?i)(payroll|invoice|bank|tax|financial|ledger|balance[_-]?sheet)"), "FINANCIAL_RECORDS", "CONFIDENTIAL", 0.78),
    (re.compile(r"(?i)(patient|medical|hipaa|clinical|diagnosis)"), "MEDICAL_RECORDS", "RESTRICTED", 0.84),
    (re.compile(r"(?i)(contract|nda|msa|agreement|legal)"), "CONTRACTS", "CONFIDENTIAL", 0.75),
    (re.compile(r"(?i)(confidential|restricted|internal[_-]?only|board[_-]?deck)"), "BUSINESS_CONFIDENTIAL", "CONFIDENTIAL", 0.80),
    (re.compile(r"(?i)(ssn|passport|national[_-]?id|aadhaar|kyc)"), "GOVERNMENT_ID", "RESTRICTED", 0.84),
]


class LocalSensitiveDataClassifier:
    """Deterministic local classifier for text buffers and files."""

    MAX_SCAN_BYTES = 2 * 1024 * 1024  # 2 MB cap per file for responsive local scanning

    def compute_fingerprint(self, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def classify_text(
        self,
        text: str,
        source_identifier: str = "inline_buffer",
        explicit_sensitivity: Optional[str] = None,
    ) -> ClassificationResult:
        raw_bytes = (text or "").encode("utf-8", errors="replace")
        fingerprint = self.compute_fingerprint(raw_bytes)
        findings: List[ClassificationFinding] = []
        max_sensitivity = "PUBLIC"

        if explicit_sensitivity and explicit_sensitivity.upper() in SENSITIVITY_RANK:
            max_sensitivity = explicit_sensitivity.upper()

        # 1. Regex structured rules
        for category, sensitivity, conf, rule_name, pattern in DETECTION_RULES:
            matches = pattern.findall(text or "")
            if matches:
                first_sample = matches[0] if isinstance(matches[0], str) else str(matches[0])
                findings.append(
                    ClassificationFinding(
                        category=category,
                        sensitivity=sensitivity,
                        confidence=conf,
                        rule_name=rule_name,
                        redacted_match=_redact(first_sample),
                        count=len(matches),
                    )
                )
                if SENSITIVITY_RANK[sensitivity] > SENSITIVITY_RANK[max_sensitivity]:
                    max_sensitivity = sensitivity

        # 2. Luhn-validated credit card numbers
        cc_matches: List[str] = []
        for m in CREDIT_CARD_CANDIDATE_RE.finditer(text or ""):
            digits = re.sub(r"\D", "", m.group(0))
            if _luhn_valid(digits):
                cc_matches.append(digits)
        if cc_matches:
            findings.append(
                ClassificationFinding(
                    category="FINANCIAL_RECORDS",
                    sensitivity="RESTRICTED",
                    confidence=0.95,
                    rule_name="luhn_payment_card",
                    redacted_match=_redact(cc_matches[0]),
                    count=len(cc_matches),
                )
            )
            if SENSITIVITY_RANK["RESTRICTED"] > SENSITIVITY_RANK[max_sensitivity]:
                max_sensitivity = "RESTRICTED"

        # 3. High-entropy secret token heuristic (only when near secret-like key labels)
        if re.search(r"(?i)\b(?:token|secret|bearer|auth|key)\b", text or ""):
            for tok in re.findall(r"\b[A-Za-z0-9+/=_-]{32,64}\b", text or ""):
                if _shannon_entropy(tok) >= 4.2:
                    findings.append(
                        ClassificationFinding(
                            category="API_KEYS",
                            sensitivity="RESTRICTED",
                            confidence=0.84,
                            rule_name="high_entropy_secret_token",
                            redacted_match=_redact(tok),
                            count=1,
                        )
                    )
                    if SENSITIVITY_RANK["RESTRICTED"] > SENSITIVITY_RANK[max_sensitivity]:
                        max_sensitivity = "RESTRICTED"
                    break

        # 4. Filename / source identifier metadata cues
        self._apply_filename_cues(source_identifier, findings)
        for f in findings:
            if SENSITIVITY_RANK[f.sensitivity] > SENSITIVITY_RANK[max_sensitivity]:
                max_sensitivity = f.sensitivity

        categories = sorted({f.category for f in findings})
        confidence = max((f.confidence for f in findings), default=0.0)
        if not categories:
            categories = ["UNCLASSIFIED"]

        return ClassificationResult(
            source_identifier=source_identifier,
            content_fingerprint=fingerprint,
            sensitivity_label=max_sensitivity,
            categories=categories,
            confidence=confidence,
            findings=findings,
            metadata={
                "bytes_scanned": len(raw_bytes),
                "processed_locally": True,
                "external_ai_used": False,
            },
        )

    def _apply_filename_cues(self, source_identifier: str, findings: List[ClassificationFinding]) -> None:
        if not source_identifier:
            return
        name = Path(source_identifier).name
        ext = Path(source_identifier).suffix.lower()
        if ext in SENSITIVE_EXTENSIONS:
            cat, sens, conf = SENSITIVE_EXTENSIONS[ext]
            findings.append(
                ClassificationFinding(
                    category=cat,
                    sensitivity=sens,
                    confidence=conf,
                    rule_name=f"sensitive_extension:{ext}",
                    redacted_match=f"*{ext}",
                    count=1,
                )
            )
        for pattern, cat, sens, conf in FILENAME_KEYWORDS:
            if pattern.search(name):
                findings.append(
                    ClassificationFinding(
                        category=cat,
                        sensitivity=sens,
                        confidence=conf,
                        rule_name="filename_keyword_indicator",
                        redacted_match=name[:40],
                        count=1,
                    )
                )

    def classify_file(self, file_path: str | Path, explicit_sensitivity: Optional[str] = None) -> ClassificationResult:
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return self.classify_text("", source_identifier=str(file_path), explicit_sensitivity=explicit_sensitivity)

        size = p.stat().st_size
        with open(p, "rb") as fh:
            raw = fh.read(self.MAX_SCAN_BYTES)
        fingerprint = self.compute_fingerprint(raw)
        try:
            text = raw.decode("utf-8", errors="ignore")
        except Exception:
            text = ""

        res = self.classify_text(text, source_identifier=p.name, explicit_sensitivity=explicit_sensitivity)
        res.content_fingerprint = fingerprint
        res.metadata["file_size_bytes"] = size
        res.metadata["truncated"] = size > self.MAX_SCAN_BYTES
        return res

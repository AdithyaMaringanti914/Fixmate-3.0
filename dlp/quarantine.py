"""
Local Quarantine Handler for Enforceable File/Removable-Media DLP Blocks.

Never claims a transfer was blocked unless enforcement (e.g., quarantine move
or verified policy block) actually succeeded.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


class DLPQuarantineManager:
    def __init__(self, quarantine_dir: Optional[Path | str] = None) -> None:
        base = Path(quarantine_dir) if quarantine_dir else (Path(__file__).resolve().parent.parent / "security_data" / "quarantine")
        self.quarantine_dir = base
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)

    def quarantine_file(self, file_path: str | Path, reason: str, transfer_id: Optional[int] = None) -> Dict[str, Any]:
        src = Path(file_path)
        if not src.exists() or not src.is_file():
            return {
                "enforced": False,
                "reason": "Source file not accessible for local quarantine enforcement; downgraded to alert.",
            }
        try:
            raw = src.read_bytes()
            sha256 = hashlib.sha256(raw).hexdigest()
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            dest_name = f"{ts}_{sha256[:12]}_{src.name}.quarantined"
            dest = self.quarantine_dir / dest_name
            shutil.move(str(src), str(dest))
            manifest = {
                "original_path": str(src),
                "quarantined_path": str(dest),
                "sha256": sha256,
                "reason": reason,
                "transfer_id": transfer_id,
                "quarantined_at": datetime.now(timezone.utc).isoformat(),
            }
            (self.quarantine_dir / f"{dest_name}.meta.json").write_text(
                json.dumps(manifest, indent=2), encoding="utf-8"
            )
            return {"enforced": True, "quarantined_path": str(dest), "sha256": sha256}
        except Exception as exc:
            return {"enforced": False, "reason": f"Quarantine enforcement failed: {exc}"}

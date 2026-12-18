"""Plan 4: Statistical & ML Anomaly Detection Engine.

Implements five complementary detection algorithms:
1. Moving Average (abnormal resource level shifts)
2. Standard Deviation / Z-Score (sudden spikes)
3. EWMA (gradual drift, e.g., memory leaks or latency creep)
4. Isolation Forest via scikit-learn (multivariate anomalies)
5. Threshold Rules (known dangerous resource conditions)

Note: Resource anomalies are flagged as signals for correlation and investigation,
never automatically labeled as attacks or confirmed root causes without evidence.
"""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

import numpy as np

from rca.models import UnifiedEvent, utc_now_iso
from rca.schema import get_rca_conn, init_rca_db

try:
    from sklearn.ensemble import IsolationForest  # type: ignore
    HAS_SKLEARN = True
except Exception:
    IsolationForest = None
    HAS_SKLEARN = False


class AnomalyDetector:
    """Rolling telemetry analyzer with statistical + Isolation Forest detection."""

    def __init__(self, history_size: int = 60, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path
        self.history: Deque[Dict[str, Any]] = deque(maxlen=history_size)
        self._ewma: Dict[str, float] = {}
        self.alpha = 0.25  # EWMA smoothing factor

    def record_sample(
        self,
        cpu_percent: float,
        memory_percent: float,
        api_latency_ms: float = 0.0,
        disk_percent: float = 0.0,
        top_process_pid: Optional[int] = None,
        top_process_name: Optional[str] = None,
        timestamp: Optional[str] = None,
        persist: bool = True,
    ) -> List[Dict[str, Any]]:
        """Ingest one telemetry sample and run all 5 anomaly detectors."""
        ts = timestamp or utc_now_iso()
        sample = {
            "timestamp": ts,
            "cpu_percent": float(cpu_percent),
            "memory_percent": float(memory_percent),
            "api_latency_ms": float(api_latency_ms),
            "disk_percent": float(disk_percent),
            "top_process_pid": top_process_pid,
            "top_process_name": top_process_name,
        }

        prior = list(self.history)
        anomalies: List[Dict[str, Any]] = []

        # 1. Threshold Rules
        anomalies.extend(self._check_thresholds(sample))

        # 2. Moving Average + 3. Z-Score + 4. EWMA (when baseline history >= 5)
        for metric, comp, unit in (
            ("cpu_percent", "host_resources", "%"),
            ("memory_percent", "host_resources", "%"),
            ("api_latency_ms", "backend_api", "ms"),
        ):
            val = sample[metric]
            series = [p[metric] for p in prior]

            # Update EWMA
            prev_ewma = self._ewma.get(metric, val)
            new_ewma = self.alpha * val + (1.0 - self.alpha) * prev_ewma
            self._ewma[metric] = new_ewma

            if len(series) >= 5:
                arr = np.array(series, dtype=float)
                mean = float(np.mean(arr))
                std = float(np.std(arr))
                ma = float(np.mean(arr[-5:]))

                # Z-Score spike detection
                if std >= 1.5:
                    z = (val - mean) / std
                    if z >= 2.8 and val >= (mean + 15.0):
                        anomalies.append(
                            self._make_record(
                                ts=ts,
                                metric_name=metric,
                                component=comp,
                                observed=val,
                                baseline=mean,
                                score=round(float(z), 2),
                                algorithm="z_score",
                                severity="HIGH" if z >= 4.0 else "MEDIUM",
                                message=(
                                    f"Sudden {metric} spike ({val:.1f}{unit} vs baseline {mean:.1f}{unit}, "
                                    f"Z={z:.2f}). Correlate with process/service events before concluding root cause."
                                ),
                                pid=top_process_pid,
                                details={"std": round(std, 2), "process_name": top_process_name},
                            )
                        )

                # Moving average shift detection
                if ma > 0 and (val - ma) >= 25.0 and val >= 60.0:
                    anomalies.append(
                        self._make_record(
                            ts=ts,
                            metric_name=metric,
                            component=comp,
                            observed=val,
                            baseline=ma,
                            score=round(float(val - ma), 2),
                            algorithm="moving_average",
                            severity="MEDIUM",
                            message=f"{metric} jumped +{val - ma:.1f}{unit} above 5-sample moving average ({ma:.1f}{unit}).",
                            pid=top_process_pid,
                            details={"moving_avg_5": round(ma, 2), "process_name": top_process_name},
                        )
                    )

                # EWMA gradual drift detection
                if len(series) >= 8 and (new_ewma - mean) >= 12.0 and val >= 70.0:
                    anomalies.append(
                        self._make_record(
                            ts=ts,
                            metric_name=metric,
                            component=comp,
                            observed=val,
                            baseline=new_ewma,
                            score=round(float(new_ewma - mean), 2),
                            algorithm="ewma",
                            severity="MEDIUM",
                            message=f"Gradual upward drift detected in {metric} (EWMA={new_ewma:.1f}{unit} vs mean={mean:.1f}{unit}).",
                            pid=top_process_pid,
                            details={"ewma": round(new_ewma, 2), "mean": round(mean, 2)},
                        )
                    )

        # 5. Multivariate Isolation Forest (when history >= 12)
        if HAS_SKLEARN and len(prior) >= 12:
            try:
                X_train = np.array(
                    [[p["cpu_percent"], p["memory_percent"], p["api_latency_ms"]] for p in prior],
                    dtype=float,
                )
                X_cur = np.array([[sample["cpu_percent"], sample["memory_percent"], sample["api_latency_ms"]]], dtype=float)
                iso = IsolationForest(contamination=0.08, random_state=42, n_estimators=50)
                iso.fit(X_train)
                pred = int(iso.predict(X_cur)[0])
                raw_score = float(-iso.decision_function(X_cur)[0])
                if pred == -1 and raw_score > 0.05:
                    anomalies.append(
                        self._make_record(
                            ts=ts,
                            metric_name="multivariate_system_health",
                            component="host_resources",
                            observed=sample["cpu_percent"],
                            baseline=float(np.mean(X_train[:, 0])),
                            score=round(raw_score, 3),
                            algorithm="isolation_forest",
                            severity="HIGH" if raw_score > 0.15 else "MEDIUM",
                            message=(
                                f"Multivariate anomaly detected (CPU={sample['cpu_percent']:.1f}%, "
                                f"MEM={sample['memory_percent']:.1f}%, API={sample['api_latency_ms']:.0f}ms)."
                            ),
                            pid=top_process_pid,
                            details={"sample": sample, "isolation_score": round(raw_score, 4)},
                        )
                    )
            except Exception:
                pass

        self.history.append(sample)

        if persist and anomalies:
            self._persist_anomalies(anomalies)

        return anomalies

    def _check_thresholds(self, sample: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        ts = sample["timestamp"]
        pid = sample["top_process_pid"]
        pname = sample["top_process_name"]

        if sample["cpu_percent"] >= 90.0:
            out.append(
                self._make_record(
                    ts=ts,
                    metric_name="cpu_percent",
                    component="host_resources",
                    observed=sample["cpu_percent"],
                    baseline=85.0,
                    score=round(sample["cpu_percent"] / 100.0, 2),
                    algorithm="threshold_rule",
                    severity="HIGH",
                    message=f"CPU usage breached 90% threshold ({sample['cpu_percent']:.1f}%, top process: {pname or 'unknown'}).",
                    pid=pid,
                    details={"threshold": 90.0, "process_name": pname},
                )
            )
        if sample["memory_percent"] >= 90.0:
            out.append(
                self._make_record(
                    ts=ts,
                    metric_name="memory_percent",
                    component="host_resources",
                    observed=sample["memory_percent"],
                    baseline=85.0,
                    score=round(sample["memory_percent"] / 100.0, 2),
                    algorithm="threshold_rule",
                    severity="HIGH",
                    message=f"Memory usage breached 90% threshold ({sample['memory_percent']:.1f}%).",
                    pid=pid,
                    details={"threshold": 90.0, "process_name": pname},
                )
            )
        if sample["api_latency_ms"] >= 1500.0:
            out.append(
                self._make_record(
                    ts=ts,
                    metric_name="api_latency_ms",
                    component="backend_api",
                    observed=sample["api_latency_ms"],
                    baseline=500.0,
                    score=round(sample["api_latency_ms"] / 1000.0, 2),
                    algorithm="threshold_rule",
                    severity="HIGH" if sample["api_latency_ms"] >= 3000.0 else "MEDIUM",
                    message=f"API response latency breached 1500ms threshold ({sample['api_latency_ms']:.0f}ms).",
                    pid=None,
                    details={"threshold_ms": 1500.0},
                )
            )
        return out

    @staticmethod
    def _make_record(
        ts: str,
        metric_name: str,
        component: str,
        observed: float,
        baseline: float,
        score: float,
        algorithm: str,
        severity: str,
        message: str,
        pid: Optional[int],
        details: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "timestamp": ts,
            "metric_name": metric_name,
            "component": component,
            "observed_value": round(float(observed), 2),
            "baseline_value": round(float(baseline), 2),
            "score": float(score),
            "algorithm": algorithm,
            "severity": severity,
            "message": message,
            "process_id": pid,
            "details": details,
        }

    def _persist_anomalies(self, records: List[Dict[str, Any]]) -> None:
        init_rca_db(self.db_path)
        conn = get_rca_conn(self.db_path)
        try:
            for r in records:
                conn.execute(
                    """
                    INSERT INTO anomaly_records (
                        timestamp, metric_name, component, observed_value, baseline_value,
                        score, algorithm, severity, message, process_id, details_json, incident_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["timestamp"],
                        r["metric_name"],
                        r["component"],
                        r["observed_value"],
                        r["baseline_value"],
                        r["score"],
                        r["algorithm"],
                        r["severity"],
                        r["message"],
                        r["process_id"],
                        json.dumps(r.get("details") or {}, default=str),
                        r.get("incident_id"),
                    ),
                )
            conn.commit()
        finally:
            conn.close()

    def get_recent_anomalies(self, limit: int = 50) -> List[Dict[str, Any]]:
        init_rca_db(self.db_path)
        conn = get_rca_conn(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT id, timestamp, metric_name, component, observed_value, baseline_value,
                       score, algorithm, severity, message, process_id, details_json, incident_id
                FROM anomaly_records
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, min(int(limit), 200)),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["details"] = json.loads(d.pop("details_json") or "{}")
                except Exception:
                    d["details"] = {}
                out.append(d)
            return out
        finally:
            conn.close()

    def get_telemetry_series(self) -> List[Dict[str, Any]]:
        return list(self.history)

    def anomaly_to_event(self, anomaly: Dict[str, Any]) -> UnifiedEvent:
        return UnifiedEvent(
            timestamp=anomaly["timestamp"],
            source="anomaly_detector",
            component=anomaly["component"],
            event_type=f"ANOMALY_{anomaly['algorithm'].upper()}",
            severity=anomaly["severity"],
            message=anomaly["message"],
            process_id=anomaly.get("process_id"),
            evidence={
                "metric_name": anomaly["metric_name"],
                "observed_value": anomaly["observed_value"],
                "baseline_value": anomaly["baseline_value"],
                "score": anomaly["score"],
                "algorithm": anomaly["algorithm"],
            },
        )

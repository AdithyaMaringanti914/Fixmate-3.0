import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "troubleshooter.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables and indexes if they do not already exist (idempotent)."""
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS fix_outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_problem TEXT,
                matched_problem TEXT,
                solution_command TEXT,
                solution_description TEXT,
                result TEXT,
                timestamp TEXT
            );

            CREATE TABLE IF NOT EXISTS command_executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_problem TEXT,
                matched_problem TEXT,
                solution_description TEXT,
                command_executed TEXT,
                execution_success INTEGER,
                return_code INTEGER,
                output TEXT,
                error TEXT,
                simulation_mode INTEGER,
                session_id TEXT,
                timestamp TEXT
            );

            CREATE TABLE IF NOT EXISTS incident_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_request TEXT,
                classified_intent TEXT,
                agent_stage TEXT,
                evidence_json TEXT,
                root_cause TEXT,
                confidence REAL,
                remediation_plan_json TEXT,
                approval_status TEXT,
                execution_status TEXT,
                verification_result TEXT,
                timestamp TEXT
            );

            -- Speeds up get_solution_success_rate() which filters on this column.
            CREATE INDEX IF NOT EXISTS idx_fix_outcomes_solution_command
                ON fix_outcomes (solution_command);

            -- Speeds up ORDER BY timestamp DESC queries in get_recent_command_logs().
            CREATE INDEX IF NOT EXISTS idx_command_executions_timestamp
                ON command_executions (timestamp DESC);

            -- Speeds up get_top_problems() GROUP BY / COUNT.
            CREATE INDEX IF NOT EXISTS idx_command_executions_matched_problem
                ON command_executions (matched_problem);

            CREATE INDEX IF NOT EXISTS idx_incident_reports_timestamp
                ON incident_reports (timestamp DESC);
            """
        )
        conn.commit()
    finally:
        conn.close()
    try:
        from security_migrations import run_security_migrations
        run_security_migrations(DB_PATH)
    except Exception:
        pass
    try:
        from wfp_firewall_migrations import run_wfp_firewall_migrations
        run_wfp_firewall_migrations(DB_PATH)
    except Exception:
        pass


def log_fix_outcome(
    user_problem: str,
    matched_problem: str,
    solution_command: str,
    solution_description: str,
    result: str,
) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO fix_outcomes
            (user_problem, matched_problem, solution_command, solution_description, result, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_problem,
                matched_problem,
                solution_command,
                solution_description,
                result,
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_solution_success_rate(solution_command: str) -> float:
    """Return the historical success rate for a given command (0.0–1.0) from real DB records.

    Checks fix_outcomes first, then falls back to command_executions.
    Returns 0.0 when the command is empty or has no recorded history (no hardcoded rate).
    """
    command = (solution_command or "").strip()
    if not command:
        return 0.0

    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN result IN ('fixed', 'success') THEN 1 ELSE 0 END) AS successes
            FROM fix_outcomes
            WHERE solution_command = ?
            """,
            (command,),
        ).fetchone()
        if row and (row["total"] or 0) > 0:
            return round((row["successes"] or 0) / row["total"], 2)

        exec_row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN execution_success = 1 THEN 1 ELSE 0 END) AS successes
            FROM command_executions
            WHERE command_executed = ?
            """,
            (command,),
        ).fetchone()
        if exec_row and (exec_row["total"] or 0) > 0:
            return round((exec_row["successes"] or 0) / exec_row["total"], 2)
    finally:
        conn.close()

    return 0.0


def has_solution_history(solution_command: str) -> bool:
    """Return True if the command has at least one recorded outcome or execution in the DB."""
    command = (solution_command or "").strip()
    if not command:
        return False
    conn = get_conn()
    try:
        r1 = conn.execute("SELECT COUNT(*) FROM fix_outcomes WHERE solution_command = ?", (command,)).fetchone()
        if r1 and (r1[0] or 0) > 0:
            return True
        r2 = conn.execute("SELECT COUNT(*) FROM command_executions WHERE command_executed = ?", (command,)).fetchone()
        return bool(r2 and (r2[0] or 0) > 0)
    except Exception:
        return False
    finally:
        conn.close()


def log_command_execution(
    user_problem: str,
    matched_problem: str,
    description: str,
    command: str,
    result: dict,
    session_id: str,
) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO command_executions
            (user_problem, matched_problem, solution_description, command_executed, execution_success,
             return_code, output, error, simulation_mode, session_id, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_problem,
                matched_problem,
                description,
                command,
                1 if result.get("success") else 0,
                int(result.get("return_code", -1)),
                (result.get("output") or "")[:4000],
                (result.get("error") or "")[:4000],
                1 if result.get("simulation_mode") else 0,
                session_id,
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_recent_command_logs(limit: int = 50) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT timestamp, user_problem, matched_problem, solution_description, command_executed,
                   execution_success, return_code, output, error, simulation_mode, session_id
            FROM command_executions
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def get_recent_24h_count() -> int:
    conn = get_conn()
    try:
        cutoff = (datetime.now().replace(microsecond=0) - __import__('datetime').timedelta(hours=24)).isoformat()
        row = conn.execute(
            "SELECT COUNT(*) FROM command_executions WHERE timestamp >= ?", (cutoff,)
        ).fetchone()
        return int(row[0] or 0)
    except Exception:
        return 0
    finally:
        conn.close()


def get_stats() -> dict:
    init_db()
    conn = get_conn()
    try:
        total_exec = int(conn.execute("SELECT COUNT(*) FROM command_executions").fetchone()[0] or 0)
        success_exec = int(
            conn.execute(
                "SELECT COUNT(*) FROM command_executions WHERE execution_success = 1"
            ).fetchone()[0]
            or 0
        )
        try:
            total_incidents = int(conn.execute("SELECT COUNT(*) FROM incident_reports").fetchone()[0] or 0)
        except Exception:
            total_incidents = 0
    finally:
        conn.close()
    total_analyses = max(total_incidents, total_exec)
    return {
        "total_analyses": total_analyses,
        "total_incidents": total_incidents,
        "total_executions": total_exec,
        "successful_executions": success_exec,
        "success_rate": round(((success_exec / total_exec) * 100), 1) if total_exec > 0 else 0.0,
    }


def get_top_problems(limit: int = 5) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT matched_problem, COUNT(*) AS count
            FROM command_executions
            WHERE matched_problem IS NOT NULL AND matched_problem != ''
            GROUP BY matched_problem
            ORDER BY count DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def get_recent_feedback_logs(limit: int = 50) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT timestamp, user_problem, matched_problem, solution_command, solution_description, result
            FROM fix_outcomes
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def save_incident_report(
    user_request: str,
    classified_intent: str,
    agent_stage: str,
    evidence_json: str,
    root_cause: str,
    confidence: float,
    remediation_plan_json: str,
    approval_status: str,
    execution_status: str,
    verification_result: str,
) -> int:
    """Persist a complete end-to-end diagnostic or task incident report."""
    init_db()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO incident_reports (
                user_request, classified_intent, agent_stage, evidence_json,
                root_cause, confidence, remediation_plan_json,
                approval_status, execution_status, verification_result, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (user_request or "")[:1000],
                (classified_intent or "")[:120],
                (agent_stage or "REPORT")[:64],
                (evidence_json or "[]")[:16000],
                (root_cause or "")[:1000],
                float(confidence or 0.0),
                (remediation_plan_json or "[]")[:16000],
                (approval_status or "PENDING")[:64],
                (execution_status or "DIAGNOSED")[:120],
                (verification_result or "")[:2000],
                datetime.now().isoformat(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def get_recent_incidents(limit: int = 20) -> list[dict]:
    """Retrieve recent incident reports ordered newest first."""
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT id, user_request, classified_intent, agent_stage, evidence_json,
                   root_cause, confidence, remediation_plan_json,
                   approval_status, execution_status, verification_result, timestamp
            FROM incident_reports
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


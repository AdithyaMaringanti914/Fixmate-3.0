"""Flask Blueprint & Correlation-ID Middleware for the FIXMATE RCA Engine."""
from __future__ import annotations

from flask import Blueprint, g, jsonify, render_template, request

from rca.engine import get_rca_engine
from rca.models import UnifiedEvent, new_correlation_id
from rca.schema import list_system_events
from vision_core.security.csrf_guard import csrf_protect, generate_csrf_token

rca_bp = Blueprint("rca", __name__)


def register_rca(app) -> None:
    """Attach correlation_id middleware and register all /rca and /api/rca/* routes."""

    @app.before_request
    def _assign_correlation_id():
        incoming = (request.headers.get("X-Correlation-ID") or "").strip()
        g.correlation_id = incoming if incoming else new_correlation_id()

    @app.after_request
    def _attach_correlation_header(response):
        cid = getattr(g, "correlation_id", None)
        if cid:
            response.headers["X-Correlation-ID"] = cid
        # Automatically record backend HTTP 5xx responses into system_events with correlation_id
        if response.status_code >= 500 and not request.path.startswith("/api/rca/"):
            try:
                engine = get_rca_engine()
                engine.ingest_event(
                    UnifiedEvent(
                        source="api_monitor",
                        component="backend_api",
                        event_type=f"HTTP_{response.status_code}",
                        severity="HIGH",
                        message=f"Flask endpoint {request.method} {request.path} returned HTTP {response.status_code}",
                        correlation_id=cid,
                        evidence={"method": request.method, "path": request.path, "status_code": response.status_code},
                    )
                )
            except Exception:
                pass
        return response

    app.register_blueprint(rca_bp)


@rca_bp.route("/rca")
def rca_page():
    """Plan 5: Dedicated judge-facing Root Cause Analysis page."""
    token = generate_csrf_token()
    return render_template("rca.html", csrf_token=token)


@rca_bp.route("/api/rca/overview", methods=["GET"])
def rca_overview():
    engine = get_rca_engine()
    return jsonify({"success": True, **engine.get_overview()})


@rca_bp.route("/api/rca/collect", methods=["POST"])
@csrf_protect
def rca_collect():
    engine = get_rca_engine()
    cid = getattr(g, "correlation_id", None)
    result = engine.collect_live_evidence(correlation_id=cid)
    return jsonify({"success": True, **result})


@rca_bp.route("/api/rca/events", methods=["GET"])
def rca_list_events():
    limit = int(request.args.get("limit", 100))
    component = request.args.get("component") or None
    severity = request.args.get("severity") or None
    correlation_id = request.args.get("correlation_id") or None
    events = list_system_events(
        limit=limit,
        component=component,
        severity=severity,
        correlation_id=correlation_id,
    )
    return jsonify({"success": True, "count": len(events), "events": events})


@rca_bp.route("/api/rca/events", methods=["POST"])
@csrf_protect
def rca_ingest_event():
    data = request.get_json(force=True) or {}
    if not data.get("message") or not data.get("component"):
        return jsonify({"success": False, "error": "component and message are required"}), 400
    ev = UnifiedEvent.from_dict(data)
    engine = get_rca_engine()
    saved = engine.ingest_event(ev)
    return jsonify({"success": True, "event": saved})


@rca_bp.route("/api/rca/correlate", methods=["POST"])
@csrf_protect
def rca_correlate():
    data = request.get_json(silent=True) or {}
    window_seconds = data.get("window_seconds", 30)
    use_ai = bool(data.get("use_ai_explanation", False))
    engine = get_rca_engine()
    reports = engine.correlate_and_analyze(
        window_seconds=int(window_seconds),
        use_ai_explanation=use_ai,
    )
    return jsonify({"success": True, "count": len(reports), "incidents": reports})


@rca_bp.route("/api/rca/incidents", methods=["GET"])
def rca_incidents():
    limit = int(request.args.get("limit", 30))
    engine = get_rca_engine()
    incidents = engine.list_incidents(limit=limit)
    return jsonify({"success": True, "count": len(incidents), "incidents": incidents})


@rca_bp.route("/api/rca/incidents/<incident_id>", methods=["GET"])
def rca_incident_detail(incident_id: str):
    engine = get_rca_engine()
    report = engine.get_incident_report(incident_id)
    if not report:
        return jsonify({"success": False, "error": "Incident not found"}), 404
    return jsonify({"success": True, "report": report})


@rca_bp.route("/api/rca/incidents/<incident_id>/explain", methods=["POST"])
@csrf_protect
def rca_incident_explain(incident_id: str):
    data = request.get_json(silent=True) or {}
    use_llm = bool(data.get("use_llm", True))
    engine = get_rca_engine()
    explanation = engine.generate_ai_explanation(incident_id, use_llm=use_llm)
    if explanation is None:
        return jsonify({"success": False, "error": "Incident not found"}), 404
    return jsonify({"success": True, "ai_explanation": explanation})


@rca_bp.route("/api/rca/incidents/<incident_id>/repair", methods=["POST"])
@csrf_protect
def rca_incident_repair(incident_id: str):
    data = request.get_json(force=True) or {}
    action_title = (data.get("action_title") or "").strip()
    if not action_title:
        return jsonify({"success": False, "error": "action_title is required"}), 400
    engine = get_rca_engine()
    res = engine.record_repair_action(
        incident_id=incident_id,
        action_title=action_title,
        command=data.get("command"),
        approved_by=data.get("approved_by"),
        execution_status=data.get("execution_status", "PROPOSED"),
        output=data.get("output", ""),
        error=data.get("error", ""),
    )
    return jsonify({"success": True, "repair": res})


@rca_bp.route("/api/rca/incidents/<incident_id>/verify", methods=["POST"])
@csrf_protect
def rca_incident_verify(incident_id: str):
    data = request.get_json(silent=True) or {}
    repair_action_id = data.get("repair_action_id")
    engine = get_rca_engine()
    result = engine.run_post_repair_verification(
        incident_id=incident_id,
        repair_action_id=repair_action_id,
    )
    return jsonify({"success": True, **result})


@rca_bp.route("/api/rca/graph", methods=["GET"])
def rca_graph():
    engine = get_rca_engine()
    return jsonify({"success": True, "graph": engine.graph_store.serialize_graph()})


@rca_bp.route("/api/rca/graph/dependency", methods=["POST"])
@csrf_protect
def rca_add_dependency():
    data = request.get_json(force=True) or {}
    src = (data.get("source_component") or "").strip()
    tgt = (data.get("target_component") or "").strip()
    if not src or not tgt:
        return jsonify({"success": False, "error": "source_component and target_component are required"}), 400
    engine = get_rca_engine()
    engine.graph_store.add_dependency(
        src,
        tgt,
        relationship=data.get("relationship", "depends_on"),
        weight=float(data.get("weight", 1.0)),
    )
    return jsonify({"success": True, "graph": engine.graph_store.serialize_graph()})


@rca_bp.route("/api/rca/anomalies", methods=["GET"])
def rca_anomalies():
    limit = int(request.args.get("limit", 40))
    engine = get_rca_engine()
    return jsonify({
        "success": True,
        "anomalies": engine.anomaly_detector.get_recent_anomalies(limit=limit),
        "telemetry_series": engine.anomaly_detector.get_telemetry_series(),
    })


@rca_bp.route("/api/rca/anomalies/scan", methods=["POST"])
@csrf_protect
def rca_anomalies_scan():
    engine = get_rca_engine()
    collected = engine.collect_live_evidence(correlation_id=getattr(g, "correlation_id", None))
    return jsonify({
        "success": True,
        "telemetry": collected["telemetry"],
        "anomalies_detected": collected["anomalies_detected"],
        "telemetry_series": engine.anomaly_detector.get_telemetry_series(),
    })


@rca_bp.route("/api/rca/demo-scenario", methods=["POST"])
@csrf_protect
def rca_demo_scenario():
    engine = get_rca_engine()
    report = engine.run_cascading_demo_scenario()
    return jsonify({"success": True, "report": report})

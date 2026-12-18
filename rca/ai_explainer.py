"""Plan 6: AI-Assisted Reasoning Layer (Explanation, NOT Diagnosis Control).

Receives a deterministic, evidence-backed RCA package (facts, timestamps,
dependency graph, candidate scores, uncertainties) and produces a clear
administrator/judge-friendly explanation.

STRICT GUARDRAILS:
- Never invents log entries or unobserved events.
- Never overrides deterministic candidate rankings.
- Never marks a diagnosis or repair as confirmed.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List


def _build_deterministic_explanation(evidence_package: Dict[str, Any]) -> Dict[str, Any]:
    """Fallback structured plain-English explanation requiring zero LLM calls."""
    top = (evidence_package.get("candidates") or [{}])[0]
    alts = (evidence_package.get("candidates") or [])[1:3]
    timeline = evidence_package.get("timeline") or []
    affected = evidence_package.get("affected_components") or []
    missing = evidence_package.get("missing_evidence") or []

    top_comp = top.get("component", "unknown")
    top_hyp = top.get("hypothesis", "Unresolved incident")
    bd = top.get("breakdown") or {}

    plain_summary = (
        f"Deterministic correlation grouped {len(timeline)} event(s) across "
        f"{len(affected)} component(s). '{top_hyp}' ({top_comp}) ranked highest "
        f"(score {top.get('score', 0):.3f}) based on temporal precedence (T={bd.get('T_temporal', 0):.2f}), "
        f"upstream dependency impact (D={bd.get('D_dependency', 0):.2f}), and direct failure evidence (E={bd.get('E_evidence', 0):.2f}). "
        "This diagnosis remains 'Awaiting verification' until an administrator confirms or runs post-repair checks."
    )

    cascade = (
        "Observed failure propagation: " + " -> ".join(affected)
        if len(affected) > 1
        else f"Isolated failure observed in component: {top_comp}."
    )

    comparison = []
    for alt in alts:
        comparison.append(
            f"{alt.get('hypothesis')} ({alt.get('component')}, score {alt.get('score', 0):.3f}): "
            f"{alt.get('limitation', 'Lower evidence/dependency score than leading candidate.')}"
        )

    further_checks = [
        evidence_package.get("next_diagnostic_step")
        or "Inspect upstream service status and recent system logs.",
        "Verify whether restoring the upstream component clears downstream errors before executing broad repairs.",
    ]
    if missing:
        further_checks.append(f"Address evidence gap: {missing[0]}")

    return {
        "provider": "deterministic_explainer",
        "plain_english_summary": plain_summary,
        "dependency_explanation": cascade,
        "candidate_comparison": comparison,
        "suggested_diagnostic_tests": further_checks,
        "guardrail_notice": "AI-assisted explanation only. Based strictly on recorded evidence; diagnosis is not confirmed until verified.",
    }


def explain_rca_package(evidence_package: Dict[str, Any], use_llm: bool = True) -> Dict[str, Any]:
    """Use Gemini (if configured and enabled) to explain the deterministic RCA package."""
    fallback = _build_deterministic_explanation(evidence_package)
    if not use_llm:
        return fallback

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return fallback

    try:
        import google.generativeai as genai  # type: ignore

        genai.configure(api_key=api_key)
        model_name = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip() or "gemini-2.0-flash"
        model = genai.GenerativeModel(model_name)

        compact_pkg = {
            "incident_id": evidence_package.get("incident_id"),
            "severity": evidence_package.get("severity"),
            "status": evidence_package.get("status"),
            "affected_components": evidence_package.get("affected_components"),
            "candidates": evidence_package.get("candidates", [])[:4],
            "timeline": [
                {
                    "timestamp": e.get("timestamp"),
                    "component": e.get("component"),
                    "event_type": e.get("event_type"),
                    "severity": e.get("severity"),
                    "message": e.get("message"),
                }
                for e in (evidence_package.get("timeline") or [])[:12]
            ],
            "missing_evidence": evidence_package.get("missing_evidence", []),
        }

        prompt = (
            "You are FIXMATE's AI Explanation Assistant. You are given a DETERMINISTIC Root Cause Analysis "
            "evidence package produced by FIXMATE's correlation and dependency graph engine.\n"
            "STRICT RULES:\n"
            "1. Do NOT invent any log entries, timestamps, or metrics not in the JSON.\n"
            "2. Do NOT claim the root cause or any repair is 'confirmed' — it is awaiting administrator verification.\n"
            "3. Explain clearly in plain English for an administrator or judge.\n"
            "Return ONLY valid JSON with keys:\n"
            '{"plain_english_summary": str, "dependency_explanation": str, '
            '"candidate_comparison": [str], "suggested_diagnostic_tests": [str]}\n\n'
            f"EVIDENCE_PACKAGE:\n{json.dumps(compact_pkg, default=str)}"
        )

        resp = model.generate_content(prompt)
        text = (getattr(resp, "text", "") or "").strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:].strip()
        parsed = json.loads(text)
        return {
            "provider": f"gemini ({model_name})",
            "plain_english_summary": str(parsed.get("plain_english_summary") or fallback["plain_english_summary"]),
            "dependency_explanation": str(parsed.get("dependency_explanation") or fallback["dependency_explanation"]),
            "candidate_comparison": list(parsed.get("candidate_comparison") or fallback["candidate_comparison"]),
            "suggested_diagnostic_tests": list(parsed.get("suggested_diagnostic_tests") or fallback["suggested_diagnostic_tests"]),
            "guardrail_notice": fallback["guardrail_notice"],
        }
    except Exception:
        return fallback

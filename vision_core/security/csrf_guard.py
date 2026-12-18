import secrets
from functools import wraps
from flask import session, request, jsonify

CSRF_TOKEN_KEY = "_csrf_token"
CSRF_HEADER = "X-CSRF-Token"
CSRF_FIELD = "csrf_token"


def generate_csrf_token() -> str:
    """Generate or retrieve the session CSRF token."""
    if CSRF_TOKEN_KEY not in session:
        session[CSRF_TOKEN_KEY] = secrets.token_hex(32)
    return session[CSRF_TOKEN_KEY]


def validate_csrf_token(token: str) -> bool:
    """Validate a candidate CSRF token against the session token."""
    expected = session.get(CSRF_TOKEN_KEY)
    if not expected or not token:
        return False
    return secrets.compare_digest(str(expected), str(token))


def csrf_protect(f):
    """
    Decorator enforcing CSRF token validation on state-changing endpoints.
    Checks X-CSRF-Token header, JSON body, or form data.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        # Read from header first, then json, then form
        token = request.headers.get(CSRF_HEADER)
        if not token:
            json_body = request.get_json(silent=True)
            if isinstance(json_body, dict):
                token = json_body.get(CSRF_FIELD)
        if not token and request.form:
            token = request.form.get(CSRF_FIELD)

        if not validate_csrf_token(token or ""):
            return jsonify({"error": "CSRF validation failed", "success": False}), 403

        return f(*args, **kwargs)
    return decorated


import ast
import sys

def get_func_bounds(filepath, func_name):
    with open(filepath, 'r', encoding='utf-8') as f:
        source = f.read()
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            return node.lineno, node.end_lineno
    return None, None

def replace_func(filepath, func_name, new_code):
    start, end = get_func_bounds(filepath, func_name)
    if start is None: return
    with open(filepath, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    new_lines = lines[:start-1] + [new_code + '\n'] + lines[end:]
    with open(filepath, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)

# Now we can safely rewrite analyze_image
new_analyze = '''@app.route("/analyze-image", methods=["POST"])
def analyze_image():
    if "image" not in request.files: return jsonify({"error": "No image provided"}), 400
    image_file = request.files["image"]
    image_bytes = image_file.read()
    if not image_bytes: return jsonify({"error": "Empty image"}), 400
    mime_type = (image_file.content_type or "").strip().lower()
    extract_prompt = "Read the screenshot and extract only the main Windows error message/code. Return a single plain text sentence. If no usable error text is visible, return exactly: no error detected"
    try:
        from providers.factory import ProviderFactory
        provider = ProviderFactory.create()
        extracted = provider.vision(image_bytes, extract_prompt, mime_type).strip()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    if not extracted or extracted.lower().startswith("no error"): return jsonify({"error": "No error detected in image"}), 400
    return jsonify({"success": True, "error_text": extracted})
'''

replace_func('c:/Users/adith/Downloads/FixMate/FixMate/app.py', 'analyze_image', new_analyze)

# And _analyze_issue_text
new_analyze_issue = '''def _analyze_issue_text(user_error: str, safety_toggle: bool) -> dict:
    issues = load_issues()
    if not issues: return {"error": "No issues database loaded", "status": 500}
    matches, found = find_matches(user_error, issues, top_k=5, threshold=0.35)
    
    from providers.factory import ProviderFactory
    provider = ProviderFactory.create()
    
    if not found:
        app.logger.warning("ANALYZE: no semantic match, trying provider fallback")
        matched_problem = "AI-generated (no database match)"
        prompt = f"User error: '{user_error}'. System Context: {collect_system_info()}. Return JSON array of dicts with 'command' and 'description'."
        try:
            solutions_raw = json.loads(provider.plan(prompt))
        except:
            solutions_raw = []
    else:
        best, score = matches[0]
        matched_problem = (best.get("problem") or "").strip()
        solutions_raw = list(best.get("solutions", []))
        if safety_toggle and solutions_raw:
            prompt = f"Verify these fixes for '{matched_problem}': {solutions_raw}. Return valid JSON array."
            try:
                verified = json.loads(provider.verify(prompt))
                if verified: solutions_raw = verified
            except: pass

    if not solutions_raw: return {"error": "No matching solution found", "status": 404}
    return {
        "status": 200, "problem": matched_problem, "score": score if found else 0.0,
        "match_source": "semantic" if found else "none",
        "claude_used": not found, "fallback_used": not found,
        "solutions_raw": solutions_raw, "solutions": _build_solution_payload(solutions_raw),
    }
'''

replace_func('c:/Users/adith/Downloads/FixMate/FixMate/app.py', '_analyze_issue_text', new_analyze_issue)

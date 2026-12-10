"""Taxonomy-driven request planning and conservative generated-answer checks."""
import datetime as dt
import json
import pathlib
import re
from zoneinfo import ZoneInfo

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _load_taxonomy_patterns():
    tax_path = _ROOT / "taxonomy" / "taxonomy_v1.json"
    minerals = {
        "LI": r"\blithium\b",
        "REE": r"\brare earths?\b",
        "GRA": r"\bgraphite\b",
        "CO": r"\bcobalt\b",
        "NI": r"\bnickel\b",
    }
    if not tax_path.exists():
        return minerals
    tax = json.loads(tax_path.read_text())
    dyn_minerals = {}
    for m in tax.get("minerals", []):
        terms = [m["name"]] + m.get("lexicon", []) + m.get("members", [])
        # Chemical symbols of 2+ characters are matched case-sensitively below, so
        # "Co" means cobalt but "co-operation" does not.
        symbols = [s for s in m.get("symbols", []) if len(s) >= 2]
        # Add plural tolerance for multi-char mineral names
        parts = []
        for t in sorted({t.strip() for t in terms if t and len(t.strip()) >= 2}, key=len, reverse=True):
            esc = re.escape(t)
            parts.append(rf"\b{esc}s?\b")
        parts += [rf"(?-i:\b{re.escape(sym)}\b)" for sym in symbols]
        if parts:
            dyn_minerals[m["id"]] = "(?:" + "|".join(parts) + ")"
    return dyn_minerals or minerals


MINERALS = _load_taxonomy_patterns()
STAGES = {'exploration': r'\bexploration\b', 'mining': r'\bmining\b', 'beneficiation': r'\bbeneficiation\b', 'extraction_refining': r'\b(?:extraction|refining)\b', 'materials': r'\bmaterials?\b', 'recycling': r'\brecycl\w*\b'}
# Process and product words that imply a stage. Used only when the question
# names no stage itself, so "recycling by leaching" stays a recycling question.
STAGE_HINTS = {'recycling': r'\bblack[ -]mass\b',
               'extraction_refining': r'\b(?:leach\w*|bioleach\w*|hydrometallurg\w*|pyrometallurg\w*|solvent extraction)\b',
               'materials': r'\b(?:cathodes?|anodes?|magnets?|ndfeb|lfp|nmc|nca)\b'}


def plan(question, context):
    text = question.strip()
    context = {k: v for k, v in context.items() if v is not None and v != ""}
    op = context.pop("operation", None)
    if not op or op == "auto":
        op = (
            "trends"
            if re.search(r"\b(trend|growth|monthly|surging|emerging)\b", text, re.I)
            else "gaps"
            if re.search(r"\b(gaps?|opportunit\w*|whitespace)\b", text, re.I)
            else "coverage"
            if re.search(r"\bcoverage\b", text, re.I)
            else "record"
            if context.get("record_id") and re.search(r"\b(this|record|it|abstract)\b", text, re.I)
            else "organisation"
            if context.get("organisation")
            and re.search(r"\b(this organisation|this organization|their)\b", text, re.I)
            else "search"
        )
    matched_minerals = [mid for mid, pattern in MINERALS.items() if re.search(pattern, text, re.I)]
    if matched_minerals:
        context.setdefault("mineral", matched_minerals[0])
        context["minerals"] = matched_minerals
    # A stage the question names wins; process or product words are a fallback.
    for mapping in (STAGES, STAGE_HINTS):
        stage_match = next((value for value, pattern in mapping.items() if re.search(pattern, text, re.I)), None)
        if stage_match:
            context["stage"] = stage_match
            break
    years = re.findall(r"\b(20\d{2})\b", text)
    if years:
        today = dt.datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        context["start"] = years[0] + "-01-01"
        context["end"] = min(years[-1] + "-12-31", today)
    query = re.sub(
        r"\b(show|find|search|for|what|which|are|the|a|an|of|in|about|please|tell|me|patents?|records?|research|and|with|related|recent|on|is|do|you|know|more)\b",
        " ",
        text,
        flags=re.I,
    )
    query = re.sub(r"[^\w\s-]", " ", query)
    return {"operation": op, "query": " ".join(query.split())[:300], **context}


def validate_answer(text, evidence, result):
    if not isinstance(text, str) or not text.strip():
        return None
    ids = {r.get("id") for r in evidence}
    citations = re.findall(r"\[([^\]]+)\]", text)
    if any(x not in ids for x in citations) or (evidence and not citations):
        return None
    # Reject numbers absent from supplied structured evidence, after stripping IDs.
    output = re.sub(r"\[[^\]]+\]", "", text)
    available = json.dumps({"evidence": evidence, "result": result}, default=str).replace(",", "")
    for number in re.findall(r"(?<![\w])\d+(?:[.,]\d+)*(?:%?)", output):
        if number.replace(",", "").rstrip("%") not in available:
            return None
    return text.strip()

"""Technology Readiness Level (TRL) estimate for every record.

Scale: the nine-level TRL scale used by DST and the Ministry of Mines S&T
programme (originally NASA). Records rarely state a TRL, so this is an
*indicative estimate* from what the title and abstract say about scale of
work: "review" and "simulation" point low, "laboratory" and "bench scale" to
the middle, "pilot plant" and "field trial" higher, "commercial plant" to the
top. When nothing in the text indicates scale, the record type sets a default.

Every estimate carries the phrases it was based on, so a reader can check it
against the abstract. Expert review overrides it (a record with a reviewed
``trl`` keeps that value).
"""
import re

METHOD = "Rule-based text estimate v1"

LEVELS = {
    1: "Basic principles observed",
    2: "Technology concept formulated",
    3: "Proof of concept in the laboratory",
    4: "Validated in the laboratory",
    5: "Validated at bench or relevant scale",
    6: "Pilot plant or prototype demonstrated",
    7: "Demonstrated in an operational setting",
    8: "Complete system qualified at industrial scale",
    9: "Proven in commercial operation",
}

BANDS = (
    ("research", "Early research", range(1, 4)),
    ("development", "Testing and scale-up", range(4, 7)),
    ("deployment", "Ready or near ready for use", range(7, 10)),
)

# Highest level first: the first match at the highest level wins.
CUES = [
    (9, r"commercial(?:ly)?[- ](?:production|plant|operation|scale)|in commercial use|full[- ]scale (?:plant|production)|industrial production"),
    (8, r"industrial[- ]scale|plant trials?|\d+\s?(?:tonnes?|tons|t)\s?(?:per|/)\s?(?:day|hour|annum|year)\b|\b\d+\s?(?:tpd|tph|tpa|mtpa)\b|commissioned"),
    (7, r"demonstration plant|field[- ](?:trials?|demonstration|tests?|scale)|operational environment|in[- ]situ trials?"),
    (6, r"pilot[- ](?:plant|scale|study|trials?|facility)|prototype (?:was |has been |is )?(?:tested|demonstrated|validated|built|fabricated)"),
    (5, r"bench[- ]scale|kg[- ]scale|kilogram[- ]scale|scale[- ]up|semi[- ]pilot|prototype"),
    (4, r"lab(?:oratory)?[- ]scale|validated in (?:the )?lab(?:oratory)?|batch (?:experiments|tests|studies)|leaching (?:experiments|tests)|experimental(?:ly)? (?:results|study|investigation)"),
    (3, r"proof[- ]of[- ]concept|feasibility|synthesi[sz]ed|fabricated|characteri[sz]ation|we (?:propose|report|demonstrate)"),
    (2, r"simulation|modell?ing|theoretical|first[- ]principles|\bdft\b|density functional|conceptual|techno[- ]economic"),
    (1, r"\breview\b|overview|state[- ]of[- ]the[- ]art|perspective|basic principles"),
]
_CUES = [(level, re.compile(pattern, re.I)) for level, pattern in CUES]
_HEDGE = re.compile(r"\b(?:suitable|applicable|amenable|can|could|may|might|potential(?:ly)?|enabl\w*|facilitat\w*|easy|easily|towards?|future|intended)\b[^.;]*$", re.I)
_REVIEW_TITLE = re.compile(r"\b(?:review|overview|perspective|state[- ]of[- ]the[- ]art)\b", re.I)

# Without a scale cue: a filed patent describes a worked invention (proof of
# concept); a research article or project is at least concept stage.
DEFAULTS = {"patent": 3, "publication": 3, "rd": 3}


def band(level):
    for key, name, levels in BANDS:
        if level in levels:
            return key, name
    raise ValueError(f"TRL out of range: {level}")


def describe(level, evidence=(), basis="text", confidence="indicative"):
    key, name = band(level)
    return {"level": level, "label": LEVELS[level], "band": key, "band_label": name,
            "evidence": list(evidence), "basis": basis, "confidence": confidence,
            "method": METHOD}


def estimate_trl(record):
    """Return a TRL dict for one record; see the module docstring."""
    reviewed = record.get("trl")
    if isinstance(reviewed, dict) and reviewed.get("basis") == "expert":
        return reviewed
    title = record.get("title") or ""
    text = title + " " + (record.get("abstract") or "")
    found = {}
    for level, rx in _CUES:
        for m in rx.finditer(text):
            if level >= 5 and _HEDGE.search(text[max(0, m.start() - 40):m.start()]):
                continue  # "suitable for industrial production" is a claim, not evidence
            found.setdefault(level, [])
            phrase = m.group(0).lower()
            if phrase not in found[level]:
                found[level].append(phrase)
    if _REVIEW_TITLE.search(title):
        # A review summarises others' work: it says nothing about one technology's maturity.
        return describe(1, [_REVIEW_TITLE.search(title).group(0).lower()], "text", "indicative")
    scale = [lvl for lvl in found if lvl >= 3]
    if scale:
        top = max(scale)
        # Two independent cues at or near the top level make the estimate firmer.
        support = sum(len(found[lvl]) for lvl in scale if lvl >= top - 1)
        return describe(top, found[top][:3], "text", "moderate" if support >= 2 else "indicative")
    default = DEFAULTS.get(record.get("kind"), 3)
    if found:
        low = max(found)  # only levels 1-2 remain: theory, modelling or review language
        return describe(min(default, low), found[low][:3], "text", "indicative")
    return describe(default, [], "record type", "low")


def annotate_trl(records):
    """Attach ``trl`` to every record in place; returns the same list."""
    for r in records:
        r["trl"] = estimate_trl(r)
    return records


def summarise(records, minerals=None):
    """Counts by band and level, overall and per mineral."""
    out = {"method": METHOD, "levels": {str(i): 0 for i in LEVELS},
           "bands": {key: 0 for key, _, _ in BANDS}, "by_mineral": {}}
    for r in records:
        t = r.get("trl") or estimate_trl(r)
        out["levels"][str(t["level"])] += 1
        out["bands"][t["band"]] += 1
        for m in r.get("mineral_ids", []):
            if minerals and m not in minerals:
                continue
            row = out["by_mineral"].setdefault(m, {key: 0 for key, _, _ in BANDS})
            row[t["band"]] += 1
    out["records"] = len(records)
    return out

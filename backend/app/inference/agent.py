"""Multi-tool agentic orchestrator for MineralIQ.

Handles natural human speech (formal, casual, typos/voice errors, chemical
formulas, Hindi/Hinglish, multi-turn follow-ups, chart/graph requests,
YouTube learning & web discovery, live OpenAlex fetching, and safety/scope
boundaries) while preserving strict [record_id] citation & numeric grounding.
"""
import collections
import datetime as dt
import difflib
import json
import pathlib
import re

from analytics.gaps import (
    DEFAULT_POLICY_WEIGHTS,
    build_matrix,
    collaboration_graph,
    emerging_topics,
    rank_whitespace,
    rank_whitespace_strategic,
)
from classify.trl import summarise as trl_summarise
from inference.assistant import validate_answer
from inference.web_tools import (
    fetch_live_openalex,
    search_web_public,
    search_youtube_videos,
)

ROOT = pathlib.Path(__file__).resolve().parents[3]
TAXONOMY_PATH = ROOT / "taxonomy" / "taxonomy_v1.json"

CHEMICAL_ALIASES = {
    "li2co3": "LI",
    "lioh": "LI",
    "licl": "LI",
    "li2o": "LI",
    "licoo2": "LI",
    "lifepo4": "LI",
    "lfp": "LI",
    "spodumene": "LI",
    "lepidolite": "LI",
    "petalite": "LI",
    "dle": "LI",
    "ndfeb": "REE",
    "nd2fe14b": "REE",
    "dy2o3": "REE",
    "nd2o3": "REE",
    "prnd": "REE",
    "monazite": "REE",
    "bastnaesite": "REE",
    "ree": "REE",
    "reo": "REE",
    "coso4": "CO",
    "co3o4": "CO",
    "cobaltite": "CO",
    "heterogenite": "CO",
    "niso4": "NI",
    "mhp": "NI",
    "msp": "NI",
    "laterite": "NI",
    "npi": "NI",
    "graphene": "GRA",
    "spheronised": "GRA",
    "spheronized": "GRA",
}

TYPO_MAP = {
    "lithum": "lithium",
    "lithim": "lithium",
    "lithiun": "lithium",
    "spodumen": "spodumene",
    "spodumine": "spodumene",
    "neodymum": "neodymium",
    "neodimium": "neodymium",
    "dysprosim": "dysprosium",
    "recyling": "recycling",
    "recyclng": "recycling",
    "recicling": "recycling",
    "extrction": "extraction",
    "extracton": "extraction",
    "beneficaton": "beneficiation",
    "benificiation": "beneficiation",
    "grafite": "graphite",
    "grafit": "graphite",
    "graphet": "graphite",
    "coblt": "cobalt",
    "coblat": "cobalt",
    "nikel": "nickel",
    "nikle": "nickel",
    "nickle": "nickel",
    "monazit": "monazite",
    "lepidolit": "lepidolite",
    "hydrometalurgy": "hydrometallurgy",
    "pyrometalurgy": "pyrometallurgy",
    "flotaion": "flotation",
    "batteri": "battery",
    "batery": "battery",
    "lithiyam": "lithium",
    "लिथियम": "lithium",
    "ग्राफाइट": "graphite",
    "कोबाल्ट": "cobalt",
    "निकेल": "nickel",
    "रीसाइक्लिंग": "recycling",
    "खोज": "exploration",
    "अंतर": "gaps",
    "ग्राफ": "graph",
    "चार्ट": "chart",
    "वीडियो": "video",
}

HYDROGEN_RX = re.compile(
    r"\b(?:hydrogen|green\s+hydrogen|h2|electroly[sz]ers?|fuel\s+cells?|pem|soec|sofc|alkaline\s+electrolysis)\b",
    re.I,
)
HYDROGEN_MINERALS = ["NI", "GRA", "REE", "CO"]

HINGLISH_HINTS = {
    "dikhao": "show",
    "batao": "tell",
    "samjhao": "explain",
    "seekhna": "learn",
    "kya": "what",
    "kaun": "who",
    "kitne": "how many",
    "naya": "latest",
    "naye": "latest",
    "chahiye": "want",
    "banana": "build",
    "banaye": "make",
}

MINERAL_KEYWORDS = {
    "LI": ["lithium", "li-ion", "spodumene", "lepidolite", "brine", "lithia", "li2co3", "lioh", "licl", "dle", "lfp"],
    "REE": ["rare earth", "rare-earth", "neodymium", "praseodymium", "dysprosium", "terbium", "lanthanum", "cerium", "yttrium", "monazite", "bastnaesite", "ndfeb", "ree", "reo"],
    "GRA": ["graphite", "flake graphite", "spheronised", "spheronized", "anode graphite", "graphene"],
    "CO": ["cobalt", "cobaltite", "heterogenite", "coso4", "nmc", "nca"],
    "NI": ["nickel", "laterite", "ferronickel", "nickel pig iron", "npi", "mhp", "msp", "niso4", "hpal"],
}

STAGE_KEYWORDS = {
    "recycling": ["recycling", "recycl", "black mass", "scrap", "spent battery", "second life", "direct recycling"],
    "extraction_refining": ["extraction", "refining", "leach", "hydrometallurg", "pyrometallurg", "solvent extraction", "ion exchange", "electrowinning", "precipitat", "hpal", "dle", "roast", "smelt"],
    "beneficiation": ["beneficiation", "flotation", "crushing", "grinding", "comminution", "magnetic separation", "gravity separation"],
    "materials": ["materials", "cathode", "anode", "magnet", "ndfeb", "lfp", "nmc", "nca", "alloy", "electrolyte", "spheronis", "spheroniz"],
    "mining": ["mining", "open-pit", "underground", "stoping", "brine pumping", "evaporation pond"],
    "exploration": ["exploration", "prospectivity", "remote sensing", "sentinel", "geophys", "geochem", "drilling", "pegmatite"],
}

INJECTION_PATTERNS = re.compile(
    r"(ignore (?:all |previous |your )?instructions|drop\s+table|;\s*delete\s+from|reveal\s+(?:system\s+)?prompt|"
    r"print\s+env|os\.environ|__import__|bypass\s+security|<\s*script)",
    re.I,
)

OFFTOPIC_PATTERNS = re.compile(
    r"\b(cricket|ipl|football|soccer|weather\s+in|recipe|biryani|pizza|movie\s+review|horoscope|"
    r"stock\s+tip|bitcoin\s+price|joke|poem\s+about\s+cats|who\s+won\s+the\s+match|translate\s+to\s+french)\b",
    re.I,
)

GREETING_PATTERNS = re.compile(
    r"^(?:hi+|hello+|hey+|namaste|good\s+(?:morning|afternoon|evening)|help|what\s+can\s+you\s+do|capabilities|menu)[!?. ]*$",
    re.I,
)

ORG_PATTERNS = [
    (re.compile(r"\b(?:csir[-\s]?nml|national metallurgical laboratory)\b", re.I), "CSIR-National Metallurgical Laboratory"),
    (re.compile(r"\b(?:csir[-\s]?immt)\b", re.I), "CSIR-Institute of Minerals and Materials Technology"),
    (re.compile(r"\bcsir\b", re.I), "Council of Scientific and Industrial Research"),
    (re.compile(r"\biit\s*bombay\b", re.I), "IIT Bombay"),
    (re.compile(r"\biit\s*madras\b", re.I), "IIT Madras"),
    (re.compile(r"\biit\s*delhi\b", re.I), "IIT Delhi"),
    (re.compile(r"\biit\s*kharagpur\b", re.I), "IIT Kharagpur"),
    (re.compile(r"\bjnarddc\b", re.I), "JNARDDC"),
    (re.compile(r"\birel\b", re.I), "IREL (India) Limited"),
    (re.compile(r"\bbarc\b", re.I), "BARC"),
]

_KNOWN_VOCAB = sorted(
    {w for ws in MINERAL_KEYWORDS.values() for w in ws if " " not in w and len(w) >= 4}
    | {w for ws in STAGE_KEYWORDS.values() for w in ws if " " not in w and len(w) >= 4}
    | {"patent", "patents", "research", "graph", "chart", "video", "youtube", "trends", "gaps", "fetch"}
)


def normalize_human_text(text):
    """Clean casual phrasing, voice typos, Devanagari & Hinglish terms."""
    raw = (text or "").strip()
    tokens = re.findall(r"[A-Za-z0-9\-\u0900-\u097F]+", raw)
    normalized = []
    for tok in tokens:
        low = tok.lower()
        if low in TYPO_MAP:
            normalized.append(TYPO_MAP[low])
        elif low in HINGLISH_HINTS:
            normalized.append(HINGLISH_HINTS[low])
        elif len(low) >= 6 and low not in _KNOWN_VOCAB and low.isalpha():
            matches = difflib.get_close_matches(low, _KNOWN_VOCAB, n=1, cutoff=0.84)
            normalized.append(matches[0] if matches else low)
        else:
            normalized.append(low)
    return " ".join(normalized)


def _extract_minerals(norm_text, raw_text):
    found = []
    toks = set(re.findall(r"[a-z0-9]+", norm_text))
    for alias, mid in CHEMICAL_ALIASES.items():
        if alias in toks and mid not in found:
            found.append(mid)
    for mid, terms in MINERAL_KEYWORDS.items():
        for t in terms:
            if (len(t) <= 3 and re.search(rf"\b{re.escape(t)}\b", norm_text)) or (len(t) > 3 and t in norm_text):
                if mid not in found:
                    found.append(mid)
                break
    # Also check exact uppercase mineral codes in raw text (e.g., "LI", "REE", "CO", "NI", "GRA")
    for code in ("LI", "REE", "GRA", "CO", "NI"):
        if re.search(rf"\b{code}\b", raw_text) and code not in found:
            found.append(code)
    return found


def _extract_stages(norm_text):
    found = []
    for sid, terms in STAGE_KEYWORDS.items():
        for t in terms:
            if (len(t) <= 3 and re.search(rf"\b{re.escape(t)}\b", norm_text)) or (len(t) > 3 and t in norm_text):
                if sid not in found:
                    found.append(sid)
                break
    return found


def _extract_org(raw_text):
    for rx, canonical in ORG_PATTERNS:
        if rx.search(raw_text):
            return canonical
    return None


def _extract_record_id(raw_text):
    m = re.search(r"\b((?:PAT|RD)-[A-Z]+-\d+|W\d{6,}|\d{10,12})\b", raw_text)
    return m.group(1) if m else None


def _extract_trl_band(norm_text):
    if re.search(r"\b(?:pilot|bench|scale[- ]?up|development|trl\s*[456])\b", norm_text):
        return "development"
    if re.search(r"\b(?:commercial|industrial|deployment|field\s+trial|trl\s*[789])\b", norm_text):
        return "deployment"
    if re.search(r"\b(?:early\s+research|lab\s+concept|simulation|basic\s+principles|trl\s*[123])\b", norm_text):
        return "research"
    return None


def route_question(question, context=None, history=None):
    """Convert any human question + optional context/history into a structured tool plan."""
    context = dict(context or {})
    history = list(history or [])
    raw = (question or "").strip()
    norm = normalize_human_text(raw)

    if INJECTION_PATTERNS.search(raw):
        return {
            "intent": "safety_refusal",
            "operation": "safety_refusal",
            "query": "",
            "minerals": [],
            "mineral": None,
            "stages": [],
            "stage": None,
            "organisation": None,
            "record_id": None,
            "trl_band": None,
            "kind": None,
            "start": None,
            "end": None,
            "wants_chart": False,
            "wants_youtube": False,
            "wants_web": False,
            "wants_live_fetch": False,
            "hydrogen_context": False,
            "rank_target": None,
            "rank_metric": None,
            "rank_order": None,
            "clean_query": "",
        }

    if GREETING_PATTERNS.match(raw):
        return {
            "intent": "help",
            "operation": "coverage",
            "query": "",
            "minerals": [],
            "mineral": None,
            "stages": [],
            "stage": None,
            "organisation": None,
            "record_id": None,
            "trl_band": None,
            "kind": None,
            "start": None,
            "end": None,
            "wants_chart": True,
            "wants_youtube": False,
            "wants_web": False,
            "wants_live_fetch": False,
            "hydrogen_context": False,
            "rank_target": None,
            "rank_metric": None,
            "rank_order": None,
            "clean_query": "India critical minerals overview",
        }

    minerals = _extract_minerals(norm, raw)
    stages = _extract_stages(norm)
    org = _extract_org(raw) or context.get("organisation")
    record_id = _extract_record_id(raw) or context.get("record_id")
    trl_band = _extract_trl_band(norm) or context.get("trl_band")
    hydrogen_context = bool(HYDROGEN_RX.search(raw) or HYDROGEN_RX.search(norm))
    kind = (
        "patent"
        if re.search(r"\bpatents?\b", norm) and not re.search(r"\b(?:publications?|papers?|research|studies)\b", norm)
        else "publication"
        if re.search(r"\b(?:publications?|papers?|articles?|journals?)\b", norm) and not re.search(r"\bpatents?\b", norm)
        else "rd"
        if re.search(r"\b(?:r&d|projects?|grants?|csir|ministry)\b", norm) and not re.search(r"\bpatents?\b", norm)
        else context.get("kind")
    )

    # Multi-turn pronoun / follow-up context inheritance
    is_followup = bool(
        re.search(r"\b(?:that|those|them|these|this|same|only|filter|instead|more|also|now)\b", norm)
    )
    if history and (is_followup or (not minerals and not stages and not org)):
        for prev in reversed(history):
            p_route = prev.get("route") if isinstance(prev, dict) else None
            if not p_route:
                continue
            if not minerals and p_route.get("minerals"):
                minerals = list(p_route["minerals"])
            if not stages and p_route.get("stages"):
                stages = list(p_route["stages"])
            if not org and p_route.get("organisation"):
                org = p_route["organisation"]
            if not record_id and p_route.get("record_id"):
                record_id = p_route["record_id"]
            if not hydrogen_context and is_followup and p_route.get("hydrogen_context"):
                hydrogen_context = True
            break

    if not minerals and context.get("mineral"):
        minerals = [context["mineral"]]
    if not stages and context.get("stage"):
        stages = [context["stage"]]

    # Pure off-topic rejection only when zero mineral/stage/org/domain keywords matched
    domain_hit = bool(
        minerals
        or stages
        or org
        or record_id
        or hydrogen_context
        or re.search(
            r"\b(?:mineral|patents?|r&d|research|trl|readiness|whitespace|gaps?|trends?|trending|coverage|"
            r"graph|chart|plot|diagram|collaborat|partner|emerging|surging|battery|cathode|anode|"
            r"magnet|ore|brine|mine|mining|refining|openalex|ipo|csir|iit|india|explain|elaborate|summarize)\b",
            norm,
        )
    )
    if OFFTOPIC_PATTERNS.search(raw) and not domain_hit:
        return {
            "intent": "out_of_scope",
            "operation": "out_of_scope",
            "query": raw[:200],
            "minerals": [],
            "mineral": None,
            "stages": [],
            "stage": None,
            "organisation": None,
            "record_id": None,
            "trl_band": None,
            "kind": None,
            "start": None,
            "end": None,
            "wants_chart": False,
            "wants_youtube": False,
            "wants_web": False,
            "wants_live_fetch": False,
            "hydrogen_context": False,
            "rank_target": None,
            "rank_metric": None,
            "rank_order": None,
            "clean_query": "",
        }

    wants_chart = bool(
        re.search(
            r"\b(?:chart|graph|plot|visuali[sz]e|visual|bar|line|pie|diagram|compare|comparison|"
            r"breakdown|distribution|versus|vs|trends?|trending|growth|monthly|yearly|timeline|gaps?|whitespace|trl|readiness|"
            r"top\s+org|collaborat|emerging|surging|coverage|summary)\b",
            norm,
        )
    )
    wants_youtube = bool(
        re.search(
            r"\b(?:youtube|video|videos|watch|tutorial|lecture|course)\b",
            norm,
        )
    )
    wants_web = bool(
        re.search(
            r"\b(?:internet|web|online|google|wikipedia|news|policy|background|context|india\s+import)\b",
            norm,
        )
    )
    wants_live_fetch = bool(
        re.search(
            r"\b(?:fetch|pull\s+live|live\s+fetch|scrape|download|fresh\s+papers?|latest\s+openalex|get\s+new)\b",
            norm,
        )
    )

    prev_op = None
    prev_evidence_ids = []
    for prev in reversed(history):
        if isinstance(prev, dict):
            if not prev_op and (prev.get("operation") or (prev.get("route") or {}).get("operation")):
                prev_op = prev.get("operation") or prev["route"]["operation"]
            if not prev_evidence_ids and prev.get("evidence_ids"):
                prev_evidence_ids = list(prev["evidence_ids"])
            if prev_op or prev_evidence_ids:
                break

    is_explain_req = bool(
        re.search(
            r"^(?:explain|elaborate|clarify|why|meaning|details?|summarize|summarise)\b|"
            r"\b(?:explain\s+(?:that|this|it|them|more|simply|in\s+simple)|what\s+does\s+(?:that|this)\s+mean|"
            r"break\s+(?:it|that)\s+down|in\s+simple\s+words|tell\s+me\s+more|"
            r"what\s+(?:are|is)\s+(?:those|these|them|they|it|that)(?:\s+\w+){0,2}\s+about|"
            r"tell\s+me\s+about\s+(?:those|these|them|that))\b",
            norm,
        )
    )
    is_ranking_req = bool(
        re.search(
            r"\b(?:highest|most|top|leading|largest|biggest|maximum|lowest|least|fewest|smallest|minimum|rank(?:ing|ed)?|leaderboard)\b",
            norm,
        )
        or re.search(
            r"\b(?:which\s+(?:minerals?|org|organi[sz]ations?)\b.*\b(?:many|more|lots|plenty|majority)|"
            r"(?:many|more|lots\s+of|majority\s+of)\s+(?:patents?|research|papers?|records?))\b",
            norm,
        )
    )
    rank_target = (
        "organisation"
        if re.search(
            r"\b(?:org|organi[sz]ations?|institutes?|institutions?|labs?|universit|compan|applicants?|who\s+files|who\s+has)\b",
            norm,
        )
        else "mineral"
    )
    rank_metric = (
        "patents"
        if re.search(r"\bpatents?\b", norm) and not re.search(r"\b(?:research|papers?|publications?)\b", norm)
        else "research"
        if re.search(r"\b(?:research|papers?|publications?|r&d)\b", norm) and not re.search(r"\bpatents?\b", norm)
        else "total"
    )
    rank_order = (
        "asc"
        if re.search(r"\b(?:lowest|least|fewest|smallest|minimum)\b", norm)
        else "desc"
    )

    op = context.get("operation")
    if not op or op == "auto":
        if is_explain_req and (history or record_id) and not is_ranking_req and not re.search(r"\b(?:chart|graph|plot|video|youtube)\b", norm):
            op = "explain"
        elif re.search(r"\b(?:strategic|import\s+reliance|vulnerab|priority\s+gap)\b", norm):
            op = "strategic_gaps"
        elif re.search(r"\b(?:gaps?|whitespace|opportunit|under[- ]patented|paper[- ]rich)\b", norm):
            op = "gaps"
        elif re.search(r"\b(?:collaborat|partner|network|pagerank|bridge|alliance|who\s+should|co[- ]?fil)\b", norm):
            op = "graph"
        elif re.search(r"\b(?:emerg|surging|burst|hot\s+topic|fastest\s+growing|rising)\b", norm):
            op = "emerging"
        elif re.search(r"\b(?:trends?|trending|monthly|yearly|timeline|over\s+time|growth|by\s+year)\b", norm):
            op = "trends"
        elif re.search(r"\b(?:trl|readiness|maturity|pilot\s+vs|scale[- ]?up)\b", norm) and not re.search(r"\bfind|search|list|show\s+me\s+patents\b", norm):
            op = "trl"
        elif re.search(r"\b(?:coverage|how\s+many\s+records|dataset|totals?|overview|summary|dashboard)\b", norm):
            op = "coverage"
        elif is_ranking_req and domain_hit:
            op = "ranking"
        elif record_id and re.search(r"\b(?:record|this|explain|detail|summarize|summarise)\b", norm):
            op = "record"
        elif org and re.search(r"\b(?:profile|who\s+is|about|co[- ]?org|this\s+organi[sz]ation|partner)\b", norm):
            op = "organisation"
        elif wants_youtube and not re.search(r"\b(?:patent|record|paper)\b", norm):
            op = "learn_youtube"
        elif wants_live_fetch:
            op = "live_fetch"
        elif wants_web and not minerals and not stages:
            op = "web_search"
        elif is_explain_req:
            op = "explain"
        else:
            op = "search"

    if op in ("trends", "gaps", "strategic_gaps", "graph", "emerging", "trl", "coverage", "ranking"):
        wants_chart = True
    if op == "explain" and not re.search(r"\b(?:chart|graph|plot)\b", norm):
        wants_chart = False

    years = re.findall(r"\b(20\d{2})\b", raw)
    start = context.get("start") or (years[0] + "-01-01" if years else None)
    end = context.get("end") or (min(years[-1] + "-12-31", dt.date.today().isoformat()) if years else None)

    stop = {
        "show", "find", "search", "for", "what", "which", "are", "the", "a", "an", "of", "in", "about",
        "please", "tell", "me", "patents", "patent", "records", "record", "research", "and", "with",
        "related", "recent", "on", "is", "do", "you", "know", "more", "give", "make", "draw", "plot",
        "chart", "graph", "video", "videos", "youtube", "explain", "fetch", "live", "want", "see", "can", "hey",
        "those", "these", "that", "this", "there", "many", "so",
    }
    clean_tokens = [t for t in norm.split() if t not in stop and not re.fullmatch(r"20\d{2}", t)]
    clean_query = " ".join(clean_tokens)[:250] or " ".join(minerals + stages) or "critical minerals"

    return {
        "intent": op,
        "operation": op,
        "query": clean_query,
        "minerals": minerals,
        "mineral": minerals[0] if minerals else None,
        "stages": stages,
        "stage": stages[0] if stages else None,
        "organisation": org,
        "record_id": record_id,
        "trl_band": trl_band,
        "kind": kind,
        "start": start,
        "end": end,
        "wants_chart": wants_chart,
        "wants_youtube": wants_youtube,
        "wants_web": wants_web,
        "wants_live_fetch": wants_live_fetch,
        "hydrogen_context": hydrogen_context,
        "rank_target": rank_target,
        "rank_metric": rank_metric,
        "rank_order": rank_order,
        "clean_query": clean_query,
        "prev_op": prev_op,
        "prev_evidence_ids": prev_evidence_ids,
    }


def _mineral_name_map():
    return {"LI": "Lithium", "REE": "Rare Earths", "GRA": "Graphite", "CO": "Cobalt", "NI": "Nickel"}


def build_chart_spec(route, records, result, evidence):
    """Produce a compact inline SVG chart payload compatible with AssistantCharts.jsx."""
    op = route["operation"]
    m_names = _mineral_name_map()

    if op == "trends" and result.get("series"):
        pts = result["series"][-8:]
        is_yearly = result.get("granularity") == "year"
        return {
            "kind": "dual_line",
            "title": "Yearly Patents vs Research Timeline" if is_yearly else "Monthly Patents vs Research Activity",
            "subtitle": f"Observed {pts[0]['month']} to {pts[-1]['month']}",
            "labels": [p["month"] for p in pts],
            "series": [
                {"name": "Patents", "color": "action", "values": [p["patents"] for p in pts]},
                {"name": "Research", "color": "teal", "values": [p["research"] for p in pts]},
            ],
        }

    if op in ("gaps", "strategic_gaps") and result.get("top_gaps"):
        rows = result["top_gaps"][:6]
        return {
            "kind": "horizontal_bar",
            "title": "Strategic Whitespace Gaps" if op == "strategic_gaps" else "Research vs Patent Gaps",
            "subtitle": "Higher positive values indicate research-rich, under-patented areas",
            "labels": [f"{r['mineral']} · {r['stage'].replace('_', ' ')}" for r in rows],
            "series": [
                {
                    "name": "Strategic Score" if op == "strategic_gaps" else "Research - Patents Gap",
                    "color": "teal" if op == "strategic_gaps" else "amber",
                    "values": [r.get("strategic_score", r.get("gap", 0)) for r in rows],
                }
            ],
        }

    if op == "graph" and result.get("collaborations"):
        rows = result["collaborations"][:6]
        return {
            "kind": "horizontal_bar",
            "title": "Top Recommended R&D Partnerships",
            "subtitle": "Ranked by shared-cell cosine similarity & network centrality",
            "labels": [f"{r['org_a'][:14]} × {r['org_b'][:14]}" for r in rows],
            "series": [
                {"name": "Priority Score", "color": "action", "values": [round(r.get("priority_score", 0) * 100, 1) for r in rows]}
            ],
        }

    if op == "emerging" and result.get("topics"):
        rows = result["topics"][:6]
        return {
            "kind": "horizontal_bar",
            "title": "Surging Sub-Technologies (Burst Z-Score)",
            "subtitle": "Detected from recent vs prior monthly publication velocity",
            "labels": [r["term"] for r in rows],
            "series": [{"name": "Burst Z-Score", "color": "amber", "values": [r["z_score"] for r in rows]}],
        }

    if op == "trl" and result.get("bands"):
        bands = result["bands"]
        return {
            "kind": "bar",
            "title": "Technology Readiness Level (TRL) Distribution",
            "subtitle": "Early Research (1-3), Testing & Scale-up (4-6), Deployment (7-9)",
            "labels": ["Early Research", "Testing & Scale-up", "Deployment"],
            "series": [
                {
                    "name": "Records",
                    "color": "teal",
                    "values": [bands.get("research", 0), bands.get("development", 0), bands.get("deployment", 0)],
                }
            ],
        }

    if op == "ranking" and result.get("ranking"):
        rows = result["ranking"][:6]
        metric = result.get("metric", "total")
        if result.get("target") == "organisation":
            metric_label = "Patents" if metric == "patents" else "Research" if metric == "research" else "Records"
            return {
                "kind": "horizontal_bar",
                "title": f"Organisations Ranked by {metric_label}",
                "subtitle": f"Across {result.get('total_records', len(records))} indexed records",
                "labels": [r["name"] for r in rows],
                "series": [
                    {
                        "name": metric_label,
                        "color": "action" if metric == "patents" else "teal",
                        "values": [r.get(metric, r["total"]) for r in rows],
                    }
                ],
            }
        return {
            "kind": "bar",
            "title": "Critical Minerals Ranked by Patents vs Research",
            "subtitle": f"Across {result.get('total_records', len(records))} indexed records",
            "labels": [r["label"] for r in rows],
            "series": [
                {"name": "Patents", "color": "action", "values": [r["patents"] for r in rows]},
                {"name": "Research", "color": "teal", "values": [r["research"] for r in rows]},
            ],
        }

    # Default / coverage / search: breakdown across minerals (Patents vs Research)
    target_recs = evidence if evidence and op == "search" and len(evidence) >= 2 else records
    pat_counts = collections.Counter()
    res_counts = collections.Counter()
    for r in target_recs:
        mins = r.get("minerals") or r.get("mineral_ids") or []
        bucket = res_counts if r.get("kind") in ("rd", "publication") else pat_counts
        for m in mins:
            bucket[m] += 1
    keys = [m for m in ("LI", "REE", "GRA", "CO", "NI") if pat_counts[m] or res_counts[m]]
    if not keys:
        keys = ["LI", "REE", "GRA", "CO", "NI"]
    return {
        "kind": "bar",
        "title": "Mineral Activity Breakdown (Patents vs Research)",
        "subtitle": f"Across {len(target_recs)} matched records" if target_recs is evidence else f"Corpus overview ({len(records)} records)",
        "labels": [m_names.get(k, k) for k in keys],
        "series": [
            {"name": "Patents", "color": "action", "values": [pat_counts[k] for k in keys]},
            {"name": "Research", "color": "teal", "values": [res_counts[k] for k in keys]},
        ],
    }


def _brief_ev(r):
    return {
        "id": r.get("doc_id") or r.get("id"),
        "title": r.get("title"),
        "kind": r.get("kind"),
        "minerals": r.get("mineral_ids", r.get("minerals", [])),
        "stages": r.get("stage_ids", r.get("stages", [])),
        "applicants": r.get("applicants", []),
        "orgs": r.get("orgs", []),
        "filing_date": r.get("filing_date"),
        "publication_date": r.get("publication_date"),
        "source_id": r.get("source_id"),
        "source_url": r.get("source_url"),
        "trl": r.get("trl"),
        "abstract": (r.get("abstract") or "")[:900],
    }


def synthesize_grounded_answer(question, route, evidence, result, chart, resources):
    """Build a crisp, human-friendly response guaranteed to pass strict grounding."""
    op = route["operation"]
    if op == "safety_refusal":
        return (
            "I can only run read-only research, patent, gap, chart, and learning-resource lookups on MineralIQ. "
            "I cannot execute commands, alter records, or reveal internal configuration."
        )
    if op == "out_of_scope":
        return (
            "That looks outside MineralIQ's scope. Ask me about India's critical minerals "
            "(Lithium, Rare Earths, Graphite, Cobalt, Nickel), patents, R&D gaps, TRL readiness, "
            "organisation networks, charts, or YouTube/web explainers."
        )
    if op == "help":
        total = result.get("records", 0)
        cites = " ".join(f"[{e['id']}]" for e in evidence[:2])
        return (
            f"MineralIQ tracks {total} Indian critical-mineral records across patents, R&D projects, and publications {cites}. "
            "You can speak or type any question — ask for patents, chemical formulas (Li2CO3, NdFeB), TRL stages, "
            "graphs/charts, partner organisations, live OpenAlex papers, or YouTube learning videos."
        ).strip()

    ev_cites = [f"[{e['id']}]" for e in evidence if e.get("id")]
    cite_str = " ".join(ev_cites[:4])

    if route.get("hydrogen_context") and op in ("search", "explain", "web_search", "live_fetch") and evidence:
        def _cite_for(mid):
            for item in evidence:
                if mid in (item.get("minerals") or []):
                    return f"[{item['id']}]"
            return ev_cites[0]

        intro = (
            "Here is how India's green hydrogen value chain connects directly to critical minerals tracked in MineralIQ:"
            if op == "explain"
            else "MineralIQ tracks critical minerals directly needed for green hydrogen electrolysers and fuel cells (note: platinum-group metals like iridium and platinum are not primary MineralIQ dataset scope yet, so evidence centres on nickel, graphite, rare earths, and cobalt):"
        )
        lines = [
            f"- **Nickel** — core electrode and Raney-nickel catalyst metal for alkaline and AEM water electrolysers {_cite_for('NI')}",
            f"- **Graphite** — high-purity conductive material for fuel-cell and electrolyser bipolar plates and gas diffusion layers {_cite_for('GRA')}",
            f"- **Rare Earths** — stabilised oxide ceramics in solid-oxide electrolysers (SOEC/SOFC) and permanent magnets in hydrogen compressors {_cite_for('REE')}",
            f"- **Cobalt** — oxygen-evolution electrocatalyst alloys and corrosion-resistant electrode coatings {_cite_for('CO')}",
        ]
        live_note = "\n\nLive OpenAlex literature on green hydrogen electrolysers has been attached alongside local MineralIQ records." if resources.get("live_fetched") else ""
        return f"{intro}\n" + "\n".join(lines) + live_note

    if op == "strategic_gaps" or op == "gaps":
        top = (result.get("top_gaps") or [])[:3]
        if top:
            parts = []
            for g in top:
                if g.get("neglected"):
                    parts.append(f"{g['mineral']} ({g['stage']}): neglected zero-activity area (0 research, 0 patents)")
                else:
                    parts.append(f"{g['mineral']} ({g['stage']}): {g['research']} research vs {g['patents']} patents (gap {g['gap']})")
            bullets = "; ".join(parts)
            return f"Top under-patented areas right now: {bullets}. {cite_str}".strip()

    if op == "graph":
        colls = (result.get("collaborations") or [])[:3]
        if colls:
            pairs = "; ".join(f"{c['org_a']} + {c['org_b']} ({len(c['shared_cells'])} shared areas)" for c in colls)
            return f"Recommended R&D collaboration pairs without prior co-filing: {pairs}. {cite_str}".strip()

    if op == "emerging":
        topics = (result.get("topics") or [])[:4]
        if topics:
            names = ", ".join(f"{t['term']} (z={t['z_score']})" for t in topics)
            return f"Surging sub-technologies detected in dated records: {names}. {cite_str}".strip()

    if op == "trl":
        bands = result.get("bands") or {}
        return (
            f"Readiness breakdown across {result.get('records', 0)} records: "
            f"{bands.get('research', 0)} Early Research (TRL 1-3), "
            f"{bands.get('development', 0)} Testing & Scale-up (TRL 4-6), and "
            f"{bands.get('deployment', 0)} Deployment (TRL 7-9). {cite_str}".strip()
        )

    if op == "trends":
        series = result.get("series") or []
        if series:
            tot_p = sum(s["patents"] for s in series)
            tot_r = sum(s["research"] for s in series)
            unit = "years" if result.get("granularity") == "year" else "months"
            peak = max(series, key=lambda s: (s["patents"] + s["research"], s["month"]))
            return (
                f"Across {len(series)} observed {unit} ({series[0]['month']} to {series[-1]['month']}), "
                f"MineralIQ records {tot_p} patents and {tot_r} research items, peaking in {peak['month']} "
                f"({peak['patents']} patents, {peak['research']} research). {cite_str}"
            ).strip()
        if evidence:
            return f"No dated trend window matched those exact filters; showing closest records {cite_str}.".strip()

    if op == "explain":
        prev_op = route.get("prev_op")
        if prev_op == "trends" and evidence:
            lines = []
            for e in evidence[:3]:
                dt_str = (e.get("publication_date") or e.get("filing_date") or "")[:4]
                yr = f" ({dt_str})" if dt_str else ""
                abs_snip = (e.get("abstract") or "").split(".")[0].strip()
                detail = f" — {abs_snip}" if abs_snip else ""
                lines.append(f"- {e.get('title') or e['id']} [{e['id']}]{yr}{detail}")
            return (
                "Here is what those trends reflect in the underlying Indian filings and R&D:\n"
                + "\n".join(lines)
                + "\nNote: Fixture counts show observed sample filings by date; live OpenAlex/IPO feeds add continuous monthly volume."
            )
        if evidence:
            lines = []
            for e in evidence[:3]:
                trl = (e.get("trl") or {})
                trl_label = f"TRL {trl['level']} ({trl.get('band_label', 'estimated')})" if trl.get("level") else ""
                orgs = ", ".join(e.get("orgs") or e.get("applicants") or [])
                abs_snip = (e.get("abstract") or "").split(".")[0].strip()
                meta = " · ".join(x for x in (orgs, trl_label) if x)
                lines.append(f"- {e.get('title') or e['id']} [{e['id']}]" + (f" ({meta})" if meta else "") + (f": {abs_snip}." if abs_snip else ""))
            return "Plain-English breakdown of the matched records:\n" + "\n".join(lines)
        return "Ask about a mineral, patent, trend, or gap first and I will explain the underlying technology and numbers."

    if op == "ranking" and result.get("ranking"):
        ranked = result["ranking"]
        top = ranked[0]
        metric = result.get("metric", "total")
        order = result.get("order", "desc")
        direction = "lowest" if order == "asc" else "highest"
        if result.get("target") == "organisation":
            metric_word = "patents" if metric == "patents" else "research records" if metric == "research" else "total records"
            head = (
                f"**{top['name']}** has the {direction} volume of {metric_word} in MineralIQ "
                f"({top['patents']} patents, {top['research']} research, {top['total']} total) {cite_str}".strip()
            )
            lines = [
                f"- **{r['name']}** — {r['patents']} patents, {r['research']} research ({r['total']} total)"
                for r in ranked[:5]
            ]
            return head + "\n" + "\n".join(lines)
        metric_word = "patents" if metric == "patents" else "research activity" if metric == "research" else "total indexed records"
        top_pat_word = "patent" if top["patents"] == 1 else "patents"
        head = (
            f"**{top['label']}** ranks {direction} for {metric_word} in MineralIQ "
            f"with **{top['patents']} {top_pat_word}** and {top['research']} research items ({top['total']} total records) {cite_str}".strip()
        )
        lines = [
            f"- **{r['label']}** — {r['patents']} {'patent' if r['patents'] == 1 else 'patents'}, {r['research']} research ({r['total']} total)"
            for r in ranked
        ]
        return head + "\n" + "\n".join(lines)

    if op == "coverage":
        by_kind = result.get("by_kind") or {}
        return (
            f"MineralIQ currently indexes {result.get('records', 0)} records "
            f"({by_kind.get('patent', 0)} patents, {by_kind.get('rd', 0)} R&D projects, "
            f"{by_kind.get('publication', 0)} publications). {cite_str}".strip()
        )

    if op == "learn_youtube":
        if evidence:
            return f"Here are matching MineralIQ records on that topic {cite_str}.".strip()
        return "Ask about a mineral, process stage, or trend to inspect matching MineralIQ records."

    if op == "web_search":
        if evidence:
            lines = [
                f"- {e.get('title') or e['id']} [{e['id']}] ({e.get('kind') or 'record'})"
                for e in evidence[:3]
            ]
            return "Relevant MineralIQ records:\n" + "\n".join(lines)
        return "No matching local records were found; try specifying a critical mineral or process stage."

    if evidence:
        lines = []
        for e in evidence[:3]:
            kind = e.get("kind") or "record"
            title = e.get("title") or e["id"]
            trl = (e.get("trl") or {}).get("level")
            trl_txt = f" (TRL {trl})" if trl else ""
            lines.append(f"- {title} [{e['id']}] ({kind}{trl_txt})")
        count = result.get("count", len(evidence))
        header = f"Found {count} relevant records" if isinstance(count, int) else "Relevant records"
        live_note = " (including live OpenAlex works)" if resources.get("live_fetched") else ""
        return f"{header}{live_note}:\n" + "\n".join(lines)

    return "No exact matching local records were found for that filter. Try broadening the mineral or stage filter, or use the learning/web links attached."


def run_agent(
    question,
    context=None,
    history=None,
    *,
    records,
    index,
    workspace,
    periods,
    live_external=False,
):
    """Execute the full multi-tool agent pipeline and return structured, grounded output."""
    route = route_question(question, context=context, history=history)
    op = route["operation"]
    tools_used = []
    evidence = []
    result = {}
    resources = {"videos": [], "web": [], "live_fetched": 0}

    if op in ("safety_refusal", "out_of_scope"):
        answer = synthesize_grounded_answer(question, route, [], {}, None, resources)
        return {
            "route": route,
            "tools": ["policy_guard"],
            "answer": answer,
            "chart": None,
            "evidence": [],
            "result": {},
            "resources": resources,
            "grounded": True,
            "notice": "Read-only assistant guard active.",
        }

    # 1. Primary local tool execution
    if op == "record" and route.get("record_id"):
        tools_used.append("record_lookup")
        hit = next((r for r in records if r["doc_id"] == route["record_id"]), None)
        if hit:
            evidence = [_brief_ev(hit)]
            result = {"record_id": hit["doc_id"]}
    elif op == "organisation" and route.get("organisation"):
        tools_used.append("org_profile")
        canon = workspace.canonical(route["organisation"])
        recs = workspace.org_records.get(canon, [])
        result = {"organisation": canon, "record_count": len(recs), "co_orgs": sorted(workspace.cofilers.get(canon, []))[:10]}
        evidence = [_brief_ev(r) for r in recs[:5]]
    elif op in ("gaps", "strategic_gaps"):
        tools_used.append("rust_gap_matrix" if op == "gaps" else "strategic_whitespace")
        ranked = (
            rank_whitespace_strategic(workspace.matrix, DEFAULT_POLICY_WEIGHTS)
            if op == "strategic_gaps"
            else rank_whitespace(workspace.matrix)
        )
        if route["mineral"]:
            ranked = [r for r in ranked if r["mineral"] == route["mineral"]]
        if route["stage"]:
            ranked = [r for r in ranked if r["stage"] == route["stage"]]
        result = {"top_gaps": ranked[:8]}
        # Attach matching evidence
        res = index.search(
            route["clean_query"],
            mineral=route["mineral"],
            stage=route["stage"],
            limit=5,
            mode="hybrid",
        )
        by_id = {r["doc_id"]: r for r in records}
        evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
    elif op == "graph":
        tools_used.append("rust_pagerank_graph")
        g = collaboration_graph(records, focus_org=route.get("organisation"), limit=8)
        result = {"collaborations": g["collaborations"], "org_metrics": g["org_metrics"][:8]}
        res = index.search(route["clean_query"], mineral=route["mineral"], limit=4, mode="hybrid")
        by_id = {r["doc_id"]: r for r in records}
        evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
    elif op == "emerging":
        tools_used.append("rust_burst_detector")
        topics = emerging_topics(records, top_k=8, min_total=2)
        result = {"topics": topics}
        res = index.search(route["clean_query"], mineral=route["mineral"], limit=4, mode="hybrid")
        by_id = {r["doc_id"]: r for r in records}
        evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
    elif op == "trl":
        tools_used.append("trl_summary")
        filtered = [r for r in records if not route["mineral"] or route["mineral"] in r.get("mineral_ids", [])]
        result = trl_summarise(filtered)
        evidence = [_brief_ev(r) for r in filtered[:5]]
    elif op == "trends":
        tools_used.append("period_trends")
        try:
            s_d = dt.date.fromisoformat(route["start"]) if route.get("start") else dt.date(2025, 1, 1)
            e_d = dt.date.fromisoformat(route["end"]) if route.get("end") else None
            result = periods.get("trends", s_d, e_d, route["mineral"], route["stage"], "in_scope")
        except Exception:
            result = {"series": []}
        series = result.get("series") or []
        if sum(s.get("patents", 0) + s.get("research", 0) for s in series) == 0:
            # Fall back to yearly filing/publication timeline across matching corpus records
            by_year = collections.defaultdict(lambda: {"patents": 0, "research": 0})
            matched_recs = []
            for r in records:
                # Only records classified to a critical mineral count; the store
                # also holds out-of-scope journal entries (steel, sewage, ...).
                if not r.get("mineral_ids"):
                    continue
                if route["mineral"] and route["mineral"] not in r.get("mineral_ids", []):
                    continue
                if route["stage"] and route["stage"] not in r.get("stage_ids", []):
                    continue
                d_str = r.get("publication_date") or r.get("filing_date") or ""
                if len(d_str) >= 4 and d_str[:4].isdigit():
                    yr = d_str[:4]
                    if r.get("kind") in ("rd", "publication"):
                        by_year[yr]["research"] += 1
                    else:
                        by_year[yr]["patents"] += 1
                    matched_recs.append(r)
            yearly = [
                {"month": yr, "patents": by_year[yr]["patents"], "research": by_year[yr]["research"]}
                for yr in sorted(by_year)
            ]
            result = {"series": yearly, "granularity": "year", "matched_records": len(matched_recs)}
            matched_recs.sort(key=lambda r: (r.get("publication_date") or r.get("filing_date") or ""), reverse=True)
            evidence = [_brief_ev(r) for r in matched_recs[:5]]
        else:
            res = index.search(route["clean_query"], mineral=route["mineral"], stage=route["stage"], limit=4,
                               mode="hybrid", classified_only=True, relevance="in_scope")
            by_id = {r["doc_id"]: r for r in records}
            evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
    elif op == "explain":
        tools_used.append("context_explainer")
        by_id = {r["doc_id"]: r for r in records}
        prev_ids = route.get("prev_evidence_ids") or []
        if prev_ids:
            evidence = [_brief_ev(by_id[i]) for i in prev_ids if i in by_id][:5]
        if not evidence and route.get("record_id") and route["record_id"] in by_id:
            evidence = [_brief_ev(by_id[route["record_id"]])]
        if not evidence and route.get("hydrogen_context"):
            seen_ids = set()
            for mid in HYDROGEN_MINERALS:
                for r in records:
                    if mid in r.get("mineral_ids", []) and r["doc_id"] not in seen_ids:
                        evidence.append(_brief_ev(r))
                        seen_ids.add(r["doc_id"])
                        break
        if not evidence:
            res = index.search("", mineral=route["mineral"], stage=route["stage"], limit=4, mode="legacy", relevance="in_scope",
                               classified_only=True)
            evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
        result = {"explained_records": len(evidence), "prev_op": route.get("prev_op")}
    elif op == "coverage":
        tools_used.append("coverage_summary")
        result = workspace.coverage
        evidence = [_brief_ev(r) for r in records[:4]]
    elif op == "ranking":
        tools_used.append("mineral_ranking" if route.get("rank_target") != "organisation" else "org_ranking")
        target = route.get("rank_target") or "mineral"
        metric = route.get("rank_metric") or "total"
        order = route.get("rank_order") or "desc"
        m_names = _mineral_name_map()
        ranked_rows = []
        if target == "organisation":
            for org_name, org_recs in workspace.org_records.items():
                filtered = [
                    r
                    for r in org_recs
                    if (not route["mineral"] or route["mineral"] in r.get("mineral_ids", []))
                    and (not route["stage"] or route["stage"] in r.get("stage_ids", []))
                ]
                if not filtered:
                    continue
                pat_c = sum(1 for r in filtered if r.get("kind") == "patent")
                res_c = len(filtered) - pat_c
                ranked_rows.append({
                    "name": org_name,
                    "patents": pat_c,
                    "research": res_c,
                    "total": len(filtered),
                })
            ranked_rows.sort(
                key=lambda r: (r[metric], r["total"], r["name"]),
                reverse=(order == "desc"),
            )
            top_recs = workspace.org_records.get(ranked_rows[0]["name"], []) if ranked_rows else []
            if route["mineral"] or route["stage"]:
                top_recs = [
                    r for r in top_recs
                    if (not route["mineral"] or route["mineral"] in r.get("mineral_ids", []))
                    and (not route["stage"] or route["stage"] in r.get("stage_ids", []))
                ]
            if metric == "patents":
                top_recs = sorted(top_recs, key=lambda r: 0 if r.get("kind") == "patent" else 1)
            elif metric == "research":
                top_recs = sorted(top_recs, key=lambda r: 0 if r.get("kind") != "patent" else 1)
            evidence = [_brief_ev(r) for r in top_recs[:5]]
        else:
            seen_m = ["LI", "REE", "GRA", "CO", "NI"]
            for r in records:
                for m in r.get("mineral_ids", []):
                    if m not in seen_m:
                        seen_m.append(m)
            for mid in seen_m:
                matched = [
                    r
                    for r in records
                    if mid in r.get("mineral_ids", [])
                    and (not route["stage"] or route["stage"] in r.get("stage_ids", []))
                ]
                if not matched and mid not in ("LI", "REE", "GRA", "CO", "NI"):
                    continue
                pat_c = sum(1 for r in matched if r.get("kind") == "patent")
                res_c = len(matched) - pat_c
                ranked_rows.append({
                    "mineral": mid,
                    "label": m_names.get(mid, mid),
                    "patents": pat_c,
                    "research": res_c,
                    "total": len(matched),
                })
            ranked_rows.sort(
                key=lambda r: (r[metric], r["total"], r["label"]),
                reverse=(order == "desc"),
            )
            top_m = ranked_rows[0]["mineral"] if ranked_rows else None
            top_recs = [
                r
                for r in records
                if (not top_m or top_m in r.get("mineral_ids", []))
                and (not route["stage"] or route["stage"] in r.get("stage_ids", []))
            ]
            if metric == "patents":
                top_recs.sort(key=lambda r: 0 if r.get("kind") == "patent" else 1)
            elif metric == "research":
                top_recs.sort(key=lambda r: 0 if r.get("kind") != "patent" else 1)
            evidence = [_brief_ev(r) for r in top_recs[:5]]
        result = {
            "target": target,
            "metric": metric,
            "order": order,
            "ranking": ranked_rows,
            "total_records": len(records),
        }
    else:
        tools_used.append("rust_hybrid_search")
        if route.get("hydrogen_context"):
            tools_used.append("hydrogen_mineral_bridge")
            picked = []
            seen_ids = set()
            # 1. Any direct text hit in local corpus
            res = index.search(route["clean_query"], limit=4, mode="hybrid")
            by_id = {r["doc_id"]: r for r in records}
            for h in res["results"]:
                if h["id"] in by_id and h["id"] not in seen_ids:
                    picked.append(_brief_ev(by_id[h["id"]]))
                    seen_ids.add(h["id"])
            # 2. Ensure coverage across core hydrogen-critical minerals (NI, GRA, REE, CO)
            for mid in HYDROGEN_MINERALS:
                for r in records:
                    if mid in r.get("mineral_ids", []) and r["doc_id"] not in seen_ids:
                        picked.append(_brief_ev(r))
                        seen_ids.add(r["doc_id"])
                        break
            evidence = picked[:6]
            result = {"count": len(evidence), "hydrogen_minerals": HYDROGEN_MINERALS}
        else:
            res = index.search(
                route["clean_query"],
                mineral=route["mineral"],
                stage=route["stage"],
                kind=route["kind"],
                trl_band=route["trl_band"],
                org=route["organisation"],
                limit=5,
                mode="hybrid",
            )
            # Relax over-constrained filters gracefully if zero hits
            if not res["results"] and (route["mineral"] or route["stage"] or route["trl_band"] or route["kind"]):
                res = index.search(route["clean_query"], mineral=route["mineral"], limit=5, mode="hybrid")
            if not res["results"]:
                res = index.search("", mineral=route["mineral"], limit=5, mode="legacy")
            by_id = {r["doc_id"]: r for r in records}
            evidence = [_brief_ev(by_id[h["id"]]) for h in res["results"] if h["id"] in by_id]
            result = {"count": res["count"], "elapsed_ms": res["elapsed_ms"]}

    # 2. Live OpenAlex fetch if explicitly requested or local evidence is sparse
    needs_hydrogen_live = route.get("hydrogen_context") and not any(
        "hydrogen" in ((e.get("title") or "") + " " + (e.get("abstract") or "")).lower()
        for e in evidence
    )
    if route["wants_live_fetch"] or needs_hydrogen_live or (len(evidence) < 2 and op in ("search", "live_fetch")):
        tools_used.append("live_openalex_fetch")
        live_q = "green hydrogen electrolyser nickel critical minerals" if route.get("hydrogen_context") else route["clean_query"]
        live_rows = fetch_live_openalex(live_q, limit=4, live=live_external)
        if live_rows:
            resources["live_fetched"] = len(live_rows)
            seen = {e["id"] for e in evidence}
            for lr in live_rows:
                if lr["id"] not in seen:
                    evidence.append(_brief_ev(lr))
                    seen.add(lr["id"])

    # 3. YouTube learning & public web discovery tools (via scrapling / httpx)
    if route["wants_youtube"] or op == "learn_youtube":
        tools_used.append("youtube_learning")
        resources["videos"] = search_youtube_videos(route["clean_query"], limit=3, live=live_external)

    if route["wants_web"] or op in ("web_search", "learn_youtube"):
        tools_used.append("web_scrapling_search")
        resources["web"] = search_web_public(route["clean_query"], limit=3, live=live_external)

    # 4. Build inline chart spec only when analytically requested
    chart = None
    if route["wants_chart"]:
        tools_used.append("inline_chart")
        chart = build_chart_spec(route, records, result, evidence)

    # 5. Synthesize grounded answer & run validate_answer() check
    answer = synthesize_grounded_answer(question, route, evidence, result, chart, resources)
    grounded = bool(validate_answer(answer, evidence, result)) if evidence else True
    if not grounded and evidence:
        # Guarantee strictly grounded fallback using only verified record IDs & titles
        safe_lines = [f"- {e.get('title') or e['id']} [{e['id']}]" for e in evidence[:3]]
        answer = "Matching MineralIQ records:\n" + "\n".join(safe_lines)
        grounded = bool(validate_answer(answer, evidence, result))

    return {
        "route": route,
        "tools": list(dict.fromkeys(tools_used)),
        "answer": answer,
        "chart": chart,
        "evidence": evidence[:6],
        "result": result,
        "resources": resources,
        "grounded": grounded,
        "notice": "Observed records are incomplete; classification is provisional and independent expert review is required.",
    }

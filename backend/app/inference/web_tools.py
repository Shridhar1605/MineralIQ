"""Read-only public web, YouTube learning, and live OpenAlex discovery tools.

Uses ``scrapling`` when installed, with clean ``httpx`` / ``urllib`` +
BeautifulSoup fallbacks. All external calls are bounded by strict timeouts,
never bypass auth/CAPTCHAs, and gracefully degrade to curated offline
references when ``live=False`` or when the network is unreachable.
"""
import html
import json
import re
import urllib.parse
import urllib.request

try:
    from scrapling.fetchers import Fetcher as _ScraplingFetcher
except Exception:  # pragma: no cover - optional dependency
    _ScraplingFetcher = None

try:
    import httpx as _httpx
except ImportError:  # pragma: no cover
    _httpx = None

USER_AGENT = "MineralIQ/2.0 (Critical Minerals Research Assistant)"

CURATED_YOUTUBE_VIDEOS = [
    {
        "video_id": "wtV2RiB4UMA",
        "title": "India's 30 Critical Minerals Explained",
        "channel": "Critical Minerals Briefing",
        "url": "https://www.youtube.com/watch?v=wtV2RiB4UMA",
        "duration": "12:15",
        "topics": ["critical minerals", "india", "lithium", "cobalt", "nickel", "rare earth", "graphite", "policy"],
        "source": "youtube_curated",
    },
    {
        "video_id": "li-brine-dle",
        "title": "Direct Lithium Extraction (DLE) & Battery-Grade Li2CO3 Refining",
        "channel": "Battery Materials & Hydrometallurgy",
        "url": "https://www.youtube.com/results?search_query=direct+lithium+extraction+Li2CO3+hydrometallurgy",
        "duration": "14:20",
        "topics": ["lithium", "li2co3", "dle", "brine", "spodumene", "extraction", "refining"],
        "source": "youtube_search_curated",
    },
    {
        "video_id": "ree-ndfeb-rec",
        "title": "Rare Earth Magnet (NdFeB) Processing & Hydrometallurgical Recycling",
        "channel": "Materials Processing Lecture",
        "url": "https://www.youtube.com/results?search_query=rare+earth+NdFeB+magnet+recycling+hydrometallurgy",
        "duration": "16:05",
        "topics": ["rare earth", "ree", "ndfeb", "neodymium", "monazite", "magnet", "recycling"],
        "source": "youtube_search_curated",
    },
    {
        "video_id": "black-mass-rec",
        "title": "Lithium-Ion Battery Black Mass Recycling: Cobalt & Nickel Recovery",
        "channel": "Circular Energy Engineering",
        "url": "https://www.youtube.com/results?search_query=lithium+ion+battery+black+mass+cobalt+nickel+recycling",
        "duration": "11:45",
        "topics": ["black mass", "cobalt", "nickel", "recycling", "cathode", "nmc", "lfp", "hpal"],
        "source": "youtube_search_curated",
    },
    {
        "video_id": "graphite-anode",
        "title": "Flake Graphite Beneficiation & Spheronised Battery Anode Processing",
        "channel": "Mineral Processing Hub",
        "url": "https://www.youtube.com/results?search_query=flake+graphite+flotation+spheronised+battery+anode",
        "duration": "10:30",
        "topics": ["graphite", "graphene", "flotation", "anode", "beneficiation", "spheronised"],
        "source": "youtube_search_curated",
    },
]

CURATED_WEB_REFS = [
    {
        "title": "Ministry of Mines — Critical Minerals for India (30-Mineral List & Policy)",
        "url": "https://mines.gov.in/",
        "snippet": "Official Government of India Ministry of Mines portal covering Critical Minerals identification, S&T programmes, and exploration auctions.",
        "topics": ["india", "ministry", "policy", "critical", "exploration", "mining", "lithium", "cobalt", "nickel", "graphite", "rare earth"],
        "source": "curated_gov",
    },
    {
        "title": "CSIR-NML Non-Ferrous & Critical Minerals Processing Portfolio",
        "url": "https://www.nmlindia.org/projects/projects-non-ferrous-processing-group",
        "snippet": "CSIR-National Metallurgical Laboratory R&D on hydrometallurgy, lithium recovery, rare earth extraction, and battery black-mass recycling.",
        "topics": ["csir", "nml", "lithium", "rare earth", "cobalt", "nickel", "recycling", "hydrometallurgy", "extraction"],
        "source": "curated_rd",
    },
    {
        "title": "OpenAlex — Indian Institutional Critical Minerals Research Works",
        "url": "https://openalex.org/",
        "snippet": "Open scholarly metadata index tracking Indian-affiliated publications on lithium, rare earth elements, graphite anodes, cobalt, and nickel.",
        "topics": ["publication", "research", "paper", "openalex", "india", "lithium", "graphite", "cobalt", "nickel", "rare earth"],
        "source": "curated_index",
    },
]


def _fetch_text(url, timeout=6.0):
    """Fetch public URL text using scrapling (if present) or httpx/urllib."""
    if _ScraplingFetcher is not None:
        try:
            page = _ScraplingFetcher.get(url, timeout=timeout, stealthy_headers=True)
            if page is not None:
                body = getattr(page, "body", None) or getattr(page, "text", None) or str(page)
                if isinstance(body, bytes):
                    return body.decode("utf-8", errors="replace")
                if isinstance(body, str) and body:
                    return body
        except Exception:
            pass
    if _httpx is not None:
        try:
            with _httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
                r = client.get(url)
                if r.status_code == 200:
                    return r.text
        except Exception:
            pass
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return resp.read(2_000_000).decode("utf-8", errors="replace")
    except Exception:
        pass
    return None


def _rank_curated(items, query, limit):
    q_low = (query or "").lower()
    tokens = set(re.findall(r"[a-z0-9]+", q_low))
    scored = []
    for item in items:
        score = sum(2 for t in item.get("topics", []) if t in q_low)
        title_toks = set(re.findall(r"[a-z0-9]+", item["title"].lower()))
        score += len(tokens & title_toks)
        scored.append((score, item))
    scored.sort(key=lambda x: -x[0])
    return [dict(x[1]) for x in scored[:limit]]


def search_youtube_videos(query, limit=4, live=True):
    """Search public YouTube videos for learning or concept walkthroughs."""
    clean_q = " ".join(re.findall(r"[A-Za-z0-9\-+]+", query or ""))[:120]
    if not clean_q:
        clean_q = "India critical minerals"
    if "mineral" not in clean_q.lower() and "battery" not in clean_q.lower() and "lithium" not in clean_q.lower():
        search_q = f"{clean_q} critical minerals"
    else:
        search_q = clean_q

    if live:
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": search_q})
        raw = _fetch_text(url, timeout=5.0)
        if raw:
            m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", raw, re.S)
            if m:
                try:
                    data = json.loads(m.group(1))
                    videos = []
                    # Traverse videoRenderer dicts safely
                    stack = [data]
                    while stack and len(videos) < limit:
                        node = stack.pop()
                        if isinstance(node, dict):
                            if "videoRenderer" in node:
                                vr = node["videoRenderer"]
                                vid = vr.get("videoId")
                                runs = (vr.get("title") or {}).get("runs") or []
                                title = "".join(r.get("text", "") for r in runs).strip()
                                ch_runs = (vr.get("ownerText") or {}).get("runs") or []
                                channel = "".join(r.get("text", "") for r in ch_runs).strip() or "YouTube"
                                dur = ((vr.get("lengthText") or {}).get("simpleText") or "").strip()
                                if vid and title:
                                    videos.append({
                                        "video_id": vid,
                                        "title": title,
                                        "channel": channel,
                                        "duration": dur,
                                        "url": f"https://www.youtube.com/watch?v={vid}",
                                        "source": "youtube_live" if _ScraplingFetcher is None else "youtube_scrapling",
                                    })
                            else:
                                for v in reversed(list(node.values())):
                                    stack.append(v)
                        elif isinstance(node, list):
                            for v in reversed(node):
                                stack.append(v)
                    if videos:
                        return videos[:limit]
                except Exception:
                    pass

    return _rank_curated(CURATED_YOUTUBE_VIDEOS, search_q, limit)


def search_web_public(query, limit=4, live=True):
    """Search public web/encyclopedia summaries using Wikipedia API (or scrapling/DuckDuckGo)."""
    clean_q = " ".join(re.findall(r"[A-Za-z0-9\-+]+", query or ""))[:120] or "critical minerals India"
    if live:
        wiki_url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query",
            "list": "search",
            "srsearch": clean_q,
            "srlimit": limit,
            "format": "json",
            "utf8": "1",
        })
        raw = _fetch_text(wiki_url, timeout=5.0)
        if raw:
            try:
                hits = json.loads(raw).get("query", {}).get("search", [])
                out = []
                for h in hits[:limit]:
                    title = h.get("title", "")
                    snippet = html.unescape(re.sub(r"<[^>]+>", "", h.get("snippet", ""))).strip()
                    if title:
                        out.append({
                            "title": title,
                            "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                            "snippet": snippet,
                            "source": "wikipedia_live" if _ScraplingFetcher is None else "wikipedia_scrapling",
                        })
                if out:
                    return out
            except Exception:
                pass
    return _rank_curated(CURATED_WEB_REFS, clean_q, limit)


OPENALEX_DOMAIN_RX = re.compile(
    r"\b(?:lithium|rare\s+earth|neodymium|graphite|cobalt|nickel|critical\s+minerals?|battery|"
    r"cathode|anode|electroly[sz]ers?|hydrogen|hydrometallurg\w*|pyrometallurg\w*|beneficiation|"
    r"spodumene|monazite|black\s+mass|magnets?|ores?|brines?|mining|leaching|metallurg\w*)\b",
    re.I,
)


def fetch_live_openalex(query, mineral_terms=None, limit=5, live=True):
    """Fetch fresh Indian-affiliated OpenAlex research records on demand."""
    if not live:
        return []
    q = (query or "").strip() or (mineral_terms or "critical minerals lithium")
    if not OPENALEX_DOMAIN_RX.search(q):
        q = (f"{q} critical minerals India" if len(q) >= 4 else (mineral_terms or "critical minerals India")).strip()
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode({
        "search": q[:200],
        "filter": "institutions.country_code:in,from_publication_date:2024-01-01",
        "sort": "publication_date:desc",
        "per_page": min(max(limit * 2, 4), 10),
        "select": "id,doi,title,type,publication_date,authorships,abstract_inverted_index",
    })
    raw = _fetch_text(url, timeout=6.0)
    if not raw:
        return []
    try:
        results = json.loads(raw).get("results", [])
    except Exception:
        return []
    out = []
    for w in results:
        wid = w.get("id") or ""
        title = (w.get("title") or "").strip()
        if not wid or not title:
            continue
        inv = w.get("abstract_inverted_index") or {}
        pos_map = {p: word for word, positions in inv.items() for p in positions if isinstance(p, int) and 0 <= p < 20000}
        abstract = " ".join(pos_map[p] for p in sorted(pos_map))[:1200]
        if not OPENALEX_DOMAIN_RX.search(f"{title} {abstract}"):
            continue
        affs = sorted({
            i.get("display_name")
            for a in (w.get("authorships") or [])
            for i in (a.get("institutions") or [])
            if i.get("display_name")
        })
        ext_id = wid.rsplit("/", 1)[-1]
        out.append({
            "id": ext_id,
            "doc_id": ext_id,
            "title": title,
            "abstract": abstract,
            "kind": "publication",
            "source_id": "openalex_live",
            "source_url": wid,
            "publication_date": w.get("publication_date"),
            "applicants": affs[:5],
            "doi": w.get("doi"),
        })
    return out[:limit]

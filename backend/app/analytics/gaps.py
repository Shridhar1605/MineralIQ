"""Research-vs-patenting intensity matrix, whitespace ranking, and Rust graph analytics (Stage 5 + Upgrades).

Cell (mineral, stage): patents = kind=='patent' count, research =
kind in ('rd','publication') count. Ranking rule (documented, hand-checkable):
gap = research - patents (positive = under-patented); sort by gap desc, then
by total asc so empty (neglected) cells surface above merely balanced ones.
Full 5x6 grid is ranked — zeros are data, not omissions.
"""
import json
from itertools import combinations

try:
    from mineraliq_core import (
        build_gap_matrix_and_graph as _rust_gap_graph,
        detect_term_bursts_json as _rust_bursts,
    )
except ImportError:  # pragma: no cover - pure Python fallback
    _rust_gap_graph = None
    _rust_bursts = None

RESEARCH_KINDS = ("rd", "publication")

DEFAULT_POLICY_WEIGHTS = {
    "LI": 1.80,
    "REE": 1.75,
    "CO": 1.70,
    "NI": 1.50,
    "GRA": 1.35,
}


def build_matrix(records, minerals=None, stages=None):
    minerals = minerals or sorted({m for r in records for m in r.get("mineral_ids", [])})
    stages = stages or sorted({s for r in records for s in r.get("stage_ids", [])})
    cells = {m: {s: {"patents": 0, "research": 0} for s in stages} for m in minerals}
    for r in records:
        bucket = "research" if r.get("kind") in RESEARCH_KINDS else "patents"
        for m in r.get("mineral_ids", []):
            for s in r.get("stage_ids", []):
                if m in cells and s in cells[m]:
                    cells[m][s][bucket] += 1
    return {"minerals": minerals, "stages": stages, "cells": cells}


def rank_whitespace(matrix):
    ranked = []
    for m in matrix["minerals"]:
        for s in matrix["stages"]:
            c = matrix["cells"][m][s]
            total = c["patents"] + c["research"]
            ranked.append({
                "mineral": m,
                "stage": s,
                "patents": c["patents"],
                "research": c["research"],
                "gap": c["research"] - c["patents"],
                "neglected": total == 0,
            })
    ranked.sort(key=lambda e: (-e["gap"], e["patents"] + e["research"], e["mineral"], e["stage"]))
    return ranked


def rank_whitespace_strategic(matrix, policy_weights=None):
    """Rank whitespace cells weighted by critical-mineral import reliance & stage priority."""
    weights = policy_weights or DEFAULT_POLICY_WEIGHTS
    ranked = []
    for m in matrix["minerals"]:
        pw = float(weights.get(m, 1.0))
        for s in matrix["stages"]:
            c = matrix["cells"][m][s]
            total = c["patents"] + c["research"]
            gap = c["research"] - c["patents"]
            stage_boost = 1.25 if s in ("extraction_refining", "recycling") else 1.15 if s == "materials" else 1.0
            base = (1.5 * pw * stage_boost) if total == 0 else (gap * pw * stage_boost)
            ranked.append({
                "mineral": m,
                "stage": s,
                "patents": c["patents"],
                "research": c["research"],
                "gap": gap,
                "neglected": total == 0,
                "policy_weight": pw,
                "strategic_score": round(base, 3),
            })
    ranked.sort(key=lambda e: (-e["strategic_score"], e["mineral"], e["stage"]))
    return ranked


def collaborations(records):
    activity = {}
    for r in records:
        orgs = r.get("orgs", []) or []
        cells = {(m, s) for m in r.get("mineral_ids", []) for s in r.get("stage_ids", [])}
        for o in orgs:
            activity.setdefault(o, set()).update(cells)
    cofiled = set()
    for r in records:
        for a, b in combinations(sorted(r.get("orgs", []) or []), 2):
            cofiled.add((a, b))
    out = []
    for a, b in combinations(sorted(activity), 2):
        if (a, b) in cofiled:
            continue
        shared = sorted(activity[a] & activity[b])
        if shared:
            out.append({
                "org_a": a,
                "org_b": b,
                "shared_cells": [{"mineral": m, "stage": s} for m, s in shared],
            })
    return out


def collaboration_graph(records, focus_org=None, limit=20, policy_weights=None, minerals=None, stages=None):
    """Compute matrix, strategic whitespace, org PageRank/bridge metrics, and ranked collaborations."""
    weights = policy_weights or DEFAULT_POLICY_WEIGHTS
    if _rust_gap_graph is not None:
        raw = _rust_gap_graph(
            records,
            minerals=minerals,
            stages=stages,
            policy_weights=weights,
            focus_org=focus_org,
            collab_limit=limit,
        )
        data = json.loads(raw)
        for c in data.get("collaborations", []):
            c["shared_cells"] = [{"mineral": m, "stage": s} for m, s in c["shared_cells"]]
        return data

    matrix = build_matrix(records, minerals=minerals, stages=stages)
    colls = collaborations(records)
    if focus_org:
        colls = [c for c in colls if c["org_a"] == focus_org or c["org_b"] == focus_org]
    for c in colls:
        c["jaccard"] = 0.0
        c["cosine_sim"] = 0.0
        c["priority_score"] = float(len(c["shared_cells"]))
    colls.sort(key=lambda c: (-c["priority_score"], c["org_a"], c["org_b"]))
    return {
        "matrix": matrix["cells"],
        "strategic_whitespace": rank_whitespace_strategic(matrix, weights),
        "org_metrics": [],
        "collaborations": colls[:limit],
    }


def emerging_topics(records, top_k=15, min_total=2):
    """Detect surging sub-technologies (terms/bigrams) across dated publication/patent slices."""
    if _rust_bursts is not None:
        return json.loads(_rust_bursts(records, top_k=top_k, min_total=min_total))
    return []

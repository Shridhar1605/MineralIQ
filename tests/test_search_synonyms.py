"""Formula and ore-name synonyms in search: they add results, never reorder direct matches."""
import json
import pathlib
import pytest
from search.index import SearchIndex, expand, tokenize
from search.store import load_golden_records

pytestmark = pytest.mark.s4
ROOT = pathlib.Path(__file__).resolve().parents[1]


def rec(doc_id, title, abstract=""):
    return {"doc_id": doc_id, "title": title, "abstract": abstract, "applicants": [], "tax_text": ""}


def test_formula_finds_plain_word_records_after_exact_matches():
    index = SearchIndex([rec("A", "Lithium carbonate from brine"), rec("B", "Battery grade Li2CO3"),
                         rec("C", "Copper smelting")])
    result = index.search("Li2CO3")
    assert [r["id"] for r in result["results"]] == ["B", "A"] and result["count"] == 2


def test_multi_word_synonyms_need_every_word_in_one_field():
    index = SearchIndex([rec("A", "Rare earth magnets"), rec("B", "Rare metals", "earth moving equipment")])
    assert [r["id"] for r in index.search("NdFeB")["results"]] == ["A"]


def test_no_expansion_for_words_already_typed_or_unknown():
    assert expand(tokenize("nickel HPAL")) == []
    assert expand(tokenize("lithium extraction")) == []
    assert expand(tokenize("NMC cathode")) == [("nickel",), ("cobalt",)]


def test_golden_queries_keep_their_previous_results_first(monkeypatch):
    import search.index as search_index
    index = SearchIndex(load_golden_records())
    queries = json.loads((ROOT / "fixtures" / "golden_queries.json").read_text())["queries"]
    with_synonyms = {q["q"]: [r["id"] for r in index.search(q["q"], limit=100)["results"]] for q in queries}
    monkeypatch.setattr(search_index, "SYNONYMS", {})
    for q in queries:
        before = [r["id"] for r in index.search(q["q"], limit=100)["results"]]
        assert with_synonyms[q["q"]][:len(before)] == before, q["q"]

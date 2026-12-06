"""TRL estimates and the OAI-PMH repository adapter (no network, no database)."""
import pytest
from classify.trl import estimate_trl, annotate_trl, summarise, band
from ingest.oai import parse_oai_dc, REPOSITORIES

pytestmark = pytest.mark.live_feed


def trl(text, kind="patent", title="Lithium recovery"):
    return estimate_trl({"kind": kind, "title": title, "abstract": text})


def test_trl_reads_scale_of_work_from_text():
    assert trl("")["level"] == 3 and trl("")["basis"] == "record type" and trl("")["confidence"] == "low"
    assert trl("Leaching experiments at laboratory scale")["level"] == 4
    assert trl("Validated at bench-scale before scale-up")["level"] == 5
    assert trl("Results from the pilot plant at Jamshedpur")["level"] == 6
    assert trl("Field trials at an operating mine")["level"] == 7
    assert trl("A plant of 50 tonnes per day capacity was commissioned")["level"] == 8
    assert trl("The flowsheet is in commercial operation")["level"] == 9
    assert trl("Density functional theory simulation", kind="publication")["level"] == 2


def test_trl_ignores_claims_of_intended_use():
    # Patent boilerplate about future use is not evidence of maturity.
    assert trl("The process is suitable for industrial production.")["level"] == 3
    assert trl("This could enable commercial production of lithium.")["level"] == 3


def test_trl_reviews_and_evidence():
    r = trl("Covers pilot plants worldwide", kind="publication", title="A review of lithium extraction")
    assert r["level"] == 1 and r["evidence"] == ["review"]
    r = trl("A pilot-scale and pilot plant study")
    assert r["evidence"] and r["confidence"] == "moderate" and r["band"] == "development"
    expert = {"level": 7, "basis": "expert"}
    assert estimate_trl({"title": "x", "trl": expert}) is expert


def test_trl_summary_counts_reconcile():
    records = annotate_trl([
        {"kind": "patent", "title": "a", "abstract": "pilot plant", "mineral_ids": ["LI"]},
        {"kind": "publication", "title": "b", "abstract": "", "mineral_ids": ["LI", "CO"]},
        {"kind": "rd", "title": "c", "abstract": "commercial plant", "mineral_ids": []},
    ])
    s = summarise(records)
    assert s["records"] == 3 == sum(s["bands"].values()) == sum(s["levels"].values())
    assert s["by_mineral"]["LI"] == {"research": 1, "development": 1, "deployment": 0}
    assert [band(i)[0] for i in (1, 4, 9)] == ["research", "development", "deployment"]


OAI = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><ListRecords>
<record><header><identifier>oai:nopr:1</identifier></header><metadata>
<oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Cobalt recovery from spent batteries at bench scale</dc:title><dc:creator>Rao, A</dc:creator>
<dc:description>Leaching of cobalt.</dc:description><dc:date>2025-03-02T10:00:00Z</dc:date><dc:date>2025-01</dc:date>
<dc:identifier>http://nopr.niscpr.res.in/handle/123456789/1</dc:identifier><dc:identifier>10.5555/ABC</dc:identifier>
</oai_dc:dc></metadata></record>
<record><header><identifier>oai:nopr:2</identifier></header><metadata>
<oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Cobalt chemistry in 2019</dc:title><dc:date>2019-05</dc:date></oai_dc:dc></metadata></record>
<record><header><identifier>oai:nopr:3</identifier></header><metadata>
<oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Wheat yield forecasting</dc:title><dc:date>2025-05</dc:date></oai_dc:dc></metadata></record>
<record><header status="deleted"><identifier>oai:nopr:4</identifier></header></record>
<resumptionToken completeListSize="9">next-page</resumptionToken>
</ListRecords></OAI-PMH>"""


def test_oai_dc_keeps_recent_mineral_items_only():
    rows, token = parse_oai_dc(OAI, "niscpr_nopr", "2026-12-06T00:00:00+00:00")
    assert token == "next-page" and len(rows) == 1
    r = rows[0]
    assert r["publication_date"] == "2025-01-01"  # issue month, not the deposit timestamp
    assert r["source_url"] == "https://nopr.niscpr.res.in/handle/123456789/1"
    assert r["doi"] == "10.5555/abc" and r["kind"] == "publication" and r["authors"] == ["Rao, A"]
    assert r["applicants"] == []  # people are not organisations; no affiliation is invented
    assert estimate_trl(r)["level"] == 5


def test_oai_errors_and_empty_windows():
    empty = '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><error code="noRecordsMatch"/></OAI-PMH>'
    assert parse_oai_dc(empty, "nml_eprints", "2026-12-06T00:00:00+00:00") == ([], None)
    bad = '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><error code="badResumptionToken"/></OAI-PMH>'
    with pytest.raises(Exception, match="badResumptionToken"):
        parse_oai_dc(bad, "nml_eprints", "now")
    with pytest.raises(Exception, match="not XML"):
        parse_oai_dc("<html>maintenance", "nml_eprints", "now")
    assert all(r["base"].startswith("https://") for r in REPOSITORIES.values())

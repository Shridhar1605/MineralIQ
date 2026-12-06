"""Indian institutional repositories over OAI-PMH (Dublin Core metadata).

OAI-PMH is the standard harvesting protocol for open-access repositories, so
one adapter covers every Indian repository that exposes it. Endpoints were
checked with ``verb=Identify`` on 2026-12-06:

* ``nml_eprints``  Eprints@NML, CSIR-National Metallurgical Laboratory
  (Jamshedpur). Papers, reports and theses by NML staff.
* ``niscpr_nopr``  NIScPR Online Periodical Repository (CSIR). Restricted to
  the journals that carry mineral-processing and materials work: Indian
  Journal of Chemical Technology, Indian Journal of Engineering & Materials
  Sciences and Journal of Scientific & Industrial Research.

Only metadata is harvested (title, abstract, authors, date, identifiers);
full text is never downloaded. Records are kept only when the text mentions a
pilot mineral (same lexicon gate as OpenAlex) and the item date is on or
after January 2025. OAI ``from`` dates are datestamps (last modified), not
publication dates, so the date filter uses ``dc:date``.
"""
import datetime as dt
import re
import urllib.parse
import xml.etree.ElementTree as ET

from ingest.epo_ops import OPSError
from ingest.research import SINCE, ResearchHTTP, relevant, normalize_doi

NS = {"oai": "http://www.openarchives.org/OAI/2.0/",
      "dc": "http://purl.org/dc/elements/1.1/",
      "oai_dc": "http://www.openarchives.org/OAI/2.0/oai_dc/"}

REPOSITORIES = {
    "nml_eprints": {
        "name": "Eprints@NML (CSIR-NML repository)",
        "base": "https://eprints.nmlindia.org/cgi/oai2",
        "sets": [None],
        "publisher": "CSIR-National Metallurgical Laboratory",
    },
    "niscpr_nopr": {
        "name": "NIScPR Online Periodical Repository (CSIR journals)",
        "base": "https://nopr.niscpr.res.in/oai/request",
        "sets": ["com_123456789_55", "com_123456789_36", "com_123456789_46"],
        "publisher": "CSIR-National Institute of Science Communication and Policy Research",
    },
}
SOURCES = tuple(REPOSITORIES)
MAX_PAGES = 200  # resumption-token safety cap per set per run


def _date(values):
    """Earliest plausible publication date among dc:date values (YYYY[-MM[-DD]])."""
    found = []
    for v in values:
        m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", v.strip())
        if m and 1900 < int(m.group(1)) < 2100:
            found.append(dt.date(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)))
    # Repositories repeat deposit/available timestamps as dc:date; the shortest
    # (month- or year-precision) value is the issue date. Prefer the earliest.
    return min(found) if found else None


def parse_oai_dc(xml_text, source, fetched_at):
    """One ListRecords page -> (records, resumption_token)."""
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise OPSError(f"{source}: OAI-PMH response is not XML") from exc
    error = root.find("oai:error", NS)
    if error is not None:
        if error.get("code") == "noRecordsMatch":
            return [], None
        raise OPSError(f"{source}: OAI-PMH error {error.get('code')}")
    if root.find("oai:ListRecords", NS) is None:
        raise OPSError(f"{source}: OAI-PMH ListRecords element missing")
    repo = REPOSITORIES[source]
    records = []
    for rec in root.iterfind("oai:ListRecords/oai:record", NS):
        header = rec.find("oai:header", NS)
        if header is None or header.get("status") == "deleted":
            continue
        dc = rec.find("oai:metadata/oai_dc:dc", NS)
        if dc is None:
            continue
        field = lambda name: [(e.text or "").strip() for e in dc.findall("dc:" + name, NS) if (e.text or "").strip()]
        title = " ".join(field("title"))
        abstract = " ".join(field("description"))
        published = _date(field("date"))
        if not title or not published or published < SINCE or not relevant(title, abstract):
            continue
        identifier = (header.findtext("oai:identifier", "", NS) or "").strip()
        host = urllib.parse.urlsplit(repo["base"]).netloc
        links = [re.sub(r"^http://" + re.escape(host), "https://" + host, v)
                 for v in field("identifier") + field("relation") if v.startswith("http")]
        doi = next((d for d in (normalize_doi(v) for v in field("identifier") + field("relation")) if d), None)
        records.append({
            "source_id": source,
            "source_url": links[0] if links else repo["base"] + "?verb=GetRecord&metadataPrefix=oai_dc&identifier=" + urllib.parse.quote(identifier),
            "external_id": identifier,
            "kind": "publication",
            "title": title,
            "abstract": abstract,
            "publication_date": published.isoformat(),
            "doi": doi,
            "authors": field("creator"),
            # Creators are people; the repository owner is the only organisation the record proves.
            "applicants": [repo["publisher"]] if source == "nml_eprints" else [],
            "publisher": " ".join(field("publisher")) or repo["publisher"],
            "subjects": field("subject"),
            "document_type": ", ".join(field("type")) or None,
            "fetched_at": fetched_at,
            "matrix_eligible": True,
            "geography_evidence": f"Deposited in an Indian institutional repository ({repo['name']})",
            "raw_payload": ET.tostring(rec, encoding="unicode"),
        })
    token = root.find("oai:ListRecords/oai:resumptionToken", NS)
    return records, (token.text.strip() if token is not None and (token.text or "").strip() else None)


def harvest_oai(repository, source, day, client=None):
    """Incremental harvest: resumes from the last successful run's date."""
    from ingest.live import checkpoint
    repo = REPOSITORIES[source]
    client = client or ResearchHTTP(repository, source)
    client.allow(repo["base"])
    initial = not repository.completed(source, "bootstrap:v1")
    last = repository.cursor(source, "last-success").get("day")
    # Datestamps change on edits, so a full pass from 2025 is the bootstrap and
    # later runs overlap by a week; stable identifiers make repeats harmless.
    since = SINCE if initial or not last else dt.date.fromisoformat(last) - dt.timedelta(days=7)
    retrieved = 0
    for set_spec in repo["sets"]:
        params = {"verb": "ListRecords", "metadataPrefix": "oai_dc", "from": since.isoformat()}
        if set_spec:
            params["set"] = set_spec
        url = repo["base"] + "?" + urllib.parse.urlencode(params)
        for page in range(1, MAX_PAGES + 1):
            fetched = dt.datetime.now(dt.timezone.utc).isoformat()
            rows, token = parse_oai_dc(client.fetch(url), source, fetched)
            repository.ingest(rows, source, f"daily:{day}:{set_spec or 'all'}:page:{page}", bootstrap=initial,
                              metadata={"retrieved": len(rows), "set": set_spec, "from": since.isoformat()})
            retrieved += len(rows)
            if not token:
                break
            url = repo["base"] + "?" + urllib.parse.urlencode({"verb": "ListRecords", "resumptionToken": token})
        else:
            raise OPSError(f"{source}: resumption pages exceeded safety cap; incomplete")
    from psycopg.types.json import Jsonb
    with repository.connection() as c:
        c.execute("INSERT INTO feed_cursors(source_id,partition_key,state) VALUES(%s,%s,%s) "
                  "ON CONFLICT(source_id,partition_key) DO UPDATE SET state=excluded.state",
                  (source, "last-success", Jsonb({"day": day.isoformat()})))
    checkpoint(repository, source, "bootstrap:v1")
    return {"retrieved": retrieved, "from": since.isoformat(),
            "coverage": f"{repo['name']}: mineral-relevant items dated from January 2025"}

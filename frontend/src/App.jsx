import React, { useEffect, useRef, useState } from "react";
import { query, subscribe } from "./api";
import Assistant from "./Assistant";
import About from "./About";
import { useLocation, useResource } from "./hooks";
import "./styles.css";
import "./site.css";
import { Research, Quality, RelationshipList } from "./Research";
import {Trends, GapAnalysis, ClassifierNotice, displayName} from "./Analytics";
import { LangContext, STRINGS } from "./i18n";
import { TrlChip, TrlDetail } from "./trl";
import {
  NAV, SECONDARY, GovStrip, SiteHeader, Breadcrumb, SiteFooter, MethodsTabs,
  Home, Help, Sitemap, Policies, Contact, usePreferences, useExternalLinkNotice,
} from "./Site";

// "overview" is the old dashboard address; it now opens the home page.
const PAGES = [...NAV, ...Object.keys(SECONDARY)];
const READINESS = [
  ["research", "Early research (TRL 1–3)"],
  ["development", "Testing and scale-up (TRL 4–6)"],
  ["deployment", "Ready or near ready for use (TRL 7–9)"],
];
const MINERALS = [
  ["LI", "Lithium"],
  ["REE", "Rare earths"],
  ["GRA", "Graphite"],
  ["CO", "Cobalt"],
  ["NI", "Nickel"],
];
const STAGES = [
  ["exploration", "Exploration"],
  ["mining", "Mining"],
  ["beneficiation", "Beneficiation"],
  ["extraction_refining", "Extraction / refining"],
  ["materials", "Materials"],
  ["recycling", "Recycling"],
];
const mineralName = (id) => MINERALS.find(([key]) => key === id)?.[1] || id;
const stageName = (id) => STAGES.find(([key]) => key === id)?.[1] || id;
const kindName = (kind) =>
  ({ rd: "Research project", publication: "Research paper", patent: "Patent application" })[kind] || "Record";
const sourceName = (value) => {
  const id = typeof value === "object" ? value?.source_id : value;
  return (
    {
      ipo_journal: "IPO Journal",
      epo_ops: "EPO OPS",
      openalex: "OpenAlex",
      csir_nml_live: "CSIR-NML projects",
      mines_projects: "Ministry of Mines projects",
      nml_eprints: "CSIR-NML Eprints",
      niscpr_nopr: "NIScPR journals",
    }[id] ||
    id ||
    "Unknown source"
  );
};
const number = (n) => (n || 0).toLocaleString("en-IN");
const date = (value) =>
  value
    ? new Date(value).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "Not available";
const percent = (n, total) => (total ? Math.round((n / total) * 100) : 0);

function Icon({ name, ...props }) {
  const paths = {
    search: "m21 21-5-5 M10 18a8 8 0 1 0 0-16 8 8 0 0 0 0 16",
    overview: "M3 20h18 M6 16V9 M12 16V4 M18 16v-5",
    map: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    organisations:
      "M3 21V8l9-5 9 5v13 M8 21v-5h8v5 M7 10h1 M16 10h1 M7 13h1 M16 13h1",
    gaps: "M3 12h5l4-8 4 16 3-8h2",
    trends: "M3 18l6-6 4 3 8-11 M3 3v18h18",
    alerts: "M5 17h14l-2-4V8a5 5 0 0 0-10 0v5z M10 21h4",
    coverage: "m12 3 9 5v8l-9 5-9-5V8z M3 8l9 5 9-5 M12 13v8",
    arrow: "M5 12h14 m-5-5 5 5-5 5",
    close: "m6 6 12 12 M6 18 18 6",
    menu: "M4 6h16 M4 12h16 M4 18h16",
  };
  return (
    <svg
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <path d={paths[name] || paths.arrow} />
    </svg>
  );
}

function Panel({ resource, children, label = "data" }) {
  const { data, loading, error, retry } = resource;
  return (
    <div aria-busy={loading}>
      {error && (
        <div className="error" role="alert">
          <span>
            {error.status === 404
              ? error.message
              : `Could not load ${label}. ${error.message}`}
          </span>
          <button onClick={retry}>Retry</button>
        </div>
      )}
      {loading && !data && (
        <div className="loading" role="status">
          <span className="spinner" />
          Loading {label}…
        </div>
      )}
      {data && (
        <>
          {loading && (
            <p className="refreshing" role="status">
              Refreshing…
            </p>
          )}
          {children(data)}
        </>
      )}
    </div>
  );
}
function Empty({ title, children }) {
  return (
    <div className="empty">
      <Icon name="search" />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
function PageHead({ eyebrow, title, children, action }) {
  return (
    <div className="page-head">
      <div>
        <p className="eyebrow">{eyebrow || "MINERAL INTELLIGENCE"}</p>
        <h1>{title}</h1>
        {children && <p className="lede">{children}</p>}
      </div>
      {action}
    </div>
  );
}
function Select({ label, value, options, onChange, all = "All" }) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value || ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">{all}</option>
        {options.map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
function Pagination({ count, offset, size = 25, onChange }) {
  if (!count) return null;
  return (
    <div className="pagination">
      <span>
        {number(offset + 1)}–{number(Math.min(offset + size, count))} of{" "}
        {number(count)}
      </span>
      <div>
        <button
          disabled={!offset}
          onClick={() => onChange(Math.max(0, offset - size))}
        >
          Previous
        </button>
        <button
          disabled={offset + size >= count}
          onClick={() => onChange(offset + size)}
        >
          Next
        </button>
      </div>
    </div>
  );
}
function Badges({ minerals = [], stages = [] }) {
  return (
    <div className="badges">
      {minerals.map((id) => (
        <span className="badge mineral" key={id}>
          {mineralName(id)}
        </span>
      ))}
      {stages.map((id) => (
        <span className="badge" key={id}>
          {stageName(id)}
        </span>
      ))}
      {!minerals.length && (
        <span className="badge muted">Mineral unclassified</span>
      )}
    </div>
  );
}
function ResultList({ rows, navigate }) {
  return (
    <div className="results">
      {rows.map((r) => (
        <article className="result" key={r.id}>
          <div className="result-meta">
            <span className="mono">{r.id}</span>
            <span>{kindName(r.kind)}</span>
            {r.filing_date && <span>Filed {date(r.filing_date)}</span>}
          </div>
          <h3>
            <a
              href={query("/", { page: "search", record: r.id })}
              onClick={(e) => {
                e.preventDefault();
                navigate({ record: r.id });
              }}
            >
              {r.title || "Untitled record"}
            </a>
          </h3>
          <p className="applicants">
            {r.applicants?.join(" · ") || "Applicant not available"}
          </p>
          <div className="result-bottom">
            <Badges minerals={r.minerals} stages={r.stages} />
            <TrlChip trl={r.trl} />
            {r.sources && (
              <span className="source-label">
                {r.sources.map(sourceName).join(" + ")}
              </span>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
function RecordDrawer({ id, navigate, revision }) {
  const resource = useResource("/records/" + encodeURIComponent(id), revision);
  const close = useRef(null);
  const drawer = useRef(null);
  const navRef = useRef(navigate);
  navRef.current = navigate;
  useEffect(() => {
    const previous = document.activeElement;
    close.current?.focus();
    const key = (e) => {
      if (e.key === "Escape") navRef.current({ record: null });
      if (e.key === "Tab") {
        const els = [
          ...drawer.current.querySelectorAll(
            "a[href],button:not(:disabled),summary",
          ),
        ];
        const first = els[0],
          last = els[els.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", key);
    return () => {
      document.body.style.overflow = old;
      document.removeEventListener("keydown", key);
      previous?.focus();
    };
  }, []);
  return (
    <div className="drawer-backdrop" onClick={() => navigate({ record: null })}>
      <section
        className="drawer"
        ref={drawer}
        role="dialog"
        aria-modal="true"
        aria-label="Record detail"
        data-testid="record-detail"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="drawer-header">
          <span className="eyebrow">RECORD DETAILS</span>
          <button
            ref={close}
            className="icon-button"
            aria-label="Close record"
            onClick={() => navigate({ record: null })}
          >
            <Icon name="close" />
          </button>
        </header>
        <Panel resource={resource} label="record">
          {(r) => (
            <>
              <p className="mono muted">{r.id}</p>
              <h2>{r.title || "Untitled record"}</h2>
              <p className="record-summary">
                {kindName(r.kind)}
                {r.applicants?.length ? ` by ${r.applicants.slice(0, 2).join(" and ")}${r.applicants.length > 2 ? " and others" : ""}` : ""}
                {(r.filing_date || r.publication_date) && `, ${r.kind === "patent" ? "filed" : "published"} ${date(r.kind === "patent" ? r.filing_date : r.publication_date)}`}
                {r.minerals?.length ? `. About ${r.minerals.map(mineralName).join(", ")}` : ""}
                {r.stages?.length ? ` (${r.stages.map(stageName).join(", ").toLowerCase()})` : ""}.
              </p>
              <Badges minerals={r.minerals} stages={r.stages} />
              <TrlDetail trl={r.trl} />
              <dl className="record-facts">
                <div>
                  <dt>
                    {r.kind === "patent"
                      ? "Applicant"
                      : "Organisation / affiliation"}
                  </dt>
                  <dd>{r.applicants?.join("; ") || "Not available"}</dd>
                </div>
                <div>
                  <dt>
                    {r.kind === "patent" ? "Filing date" : "Publication date"}
                  </dt>
                  <dd>
                    {date(
                      r.kind === "patent" ? r.filing_date : r.publication_date,
                    )}
                  </dd>
                </div>
                <div>
                  <dt>Legal status</dt>
                  <dd>
                    {r.legal_status || "Not available"}
                    <small>
                      Publication does not establish current legal status.
                    </small>
                  </dd>
                </div>
                <div>
                  <dt>Sources</dt>
                  <dd>
                    {(r.sources || [r.source_id]).map(sourceName).join(" + ")}
                  </dd>
                </div>
                <div>
                  <dt>Retrieved</dt>
                  <dd>{date(r.fetched_at)}</dd>
                </div>
              </dl>
              {r.project_reference && <p className="mono">Project reference: {r.project_reference}{r.listing_page && ` · Listing page ${r.listing_page}`}</p>}
              {r.date_note && <p className="notice">{r.date_note}</p>}
              {r.project_status && (
                <p>
                  Project status: {r.project_status}.{" "}
                  {r.status_date && `Source status date: ${r.status_date}`}
                </p>
              )}
              {r.doi && <p className="mono">DOI: {r.doi}</p>}
              <section className="abstract">
                <h3>
                  Abstract <small>{r.abstract_language || ""}</small>
                </h3>
                {r.abstract ? (
                  <p>{r.abstract}</p>
                ) : (
                  <div className="notice">
                    An abstract is not available from the retrieved source.
                  </div>
                )}
              </section>
              {r.source_url && (
                <a
                  className="button primary"
                  href={r.source_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  View original source <Icon name="arrow" />
                </a>
              )}
              {!!r.quality_flags?.length && (
                <p className="muted">
                  Data notes: {r.quality_flags.join(", ").replaceAll("_", " ")}
                </p>
              )}
              <RelationshipList
                record={id}
                revision={revision}
                onOpen={(record) => navigate({ record })}
              />
              <details className="provenance">
                <summary>Field provenance & taxonomy</summary>
                <p>
                  Taxonomy {r.taxonomy_version || "version unavailable"} ·
                  Keyword classification
                </p>
                <dl>
                  {Object.entries(r.provenance || {}).map(([field, value]) => (
                    <div key={field}>
                      <dt>{field.replaceAll("_", " ")}</dt>
                      <dd>
                        {value?.source_url ? (
                          <a
                            href={value.source_url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {sourceName(value.source_id)}
                          </a>
                        ) : (
                          sourceName(value?.source_id)
                        )}
                      </dd>
                    </div>
                  ))}
                </dl>
                {!r.provenance && (
                  <p>
                    No field provenance available for this development record.
                  </p>
                )}
              </details>
            </>
          )}
        </Panel>
      </section>
    </div>
  );
}

function Search({ params, navigate, revision }) {
  const q = params.get("q") || "";
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]);
  const offset = Math.max(0, Number(params.get("offset")) || 0);
  const filters = Object.fromEntries(
    ["mineral", "stage", "kind", "trl_band", "org", "publication_from", "publication_to", "publication_months", "relevance", "classified_only"].map((k) => [k, params.get(k) || ""]),
  );
  const resource = useResource(
    query("/search", { q, ...filters, offset, limit: 25 }),
    revision,
  );
  const setFilter = (key, value) => navigate({ [key]: value, offset: null });
  return (
    <>
      <PageHead eyebrow="FIND RECORDS" title="Find patents and research">
        Search Indian patent applications, research papers and government-funded
        projects on five critical minerals. Each result shows what it is about,
        who is behind it and how close it is to practical use.
      </PageHead>
      <form
        className="search-bar"
        onSubmit={(e) => {
          e.preventDefault();
          navigate({ q: draft, offset: null });
        }}
      >
        <Icon name="search" />
        <label className="sr-only" htmlFor="search">
          Search patents
        </label>
        <input
          id="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="For example: lithium from brine, graphite anode, magnet recycling"
        />
        <button className="primary" data-testid="search-submit">
          Search
        </button>
      </form>
      <div className="filters">
        <Select
          label="Mineral"
          value={filters.mineral}
          options={MINERALS}
          onChange={(v) => setFilter("mineral", v)}
          all="All minerals"
        />
        <Select
          label="Stage (mine to recycling)"
          value={filters.stage}
          options={STAGES}
          onChange={(v) => setFilter("stage", v)}
          all="All stages"
        />
        <Select
          label="Readiness"
          value={filters.trl_band}
          options={READINESS}
          onChange={(v) => setFilter("trl_band", v)}
          all="Any readiness"
        />
        <Select
          label="Record type"
          value={filters.kind}
          options={[
            ["patent", "Patent applications"],
            ["rd", "Research projects"],
            ["publication", "Research papers"],
          ]}
          onChange={(v) => setFilter("kind", v)}
          all="All records"
        />
        {Object.values(filters).some(Boolean) && (
          <button
            className="text-button"
            onClick={() =>
              navigate({
                mineral: null,
                stage: null,
                kind: null,
                trl_band: null,
                org: null,
                publication_from: null,publication_to: null,publication_months: null,relevance: null,classified_only: null,
                offset: null,
              })
            }
          >
            Clear filters
          </button>
        )}
      </div>
      {(filters.publication_from||filters.publication_to||filters.relevance)&&<p className="notice">Publication dates: {filters.publication_from||'any'} to {filters.publication_to||'any'} · Relevance: {(filters.relevance||'all').replaceAll('_',' ')}{filters.publication_months&&` · Included months: ${filters.publication_months}`}{filters.classified_only==='true'&&' · Both mineral and stage labels required'}</p>}
      {filters.org && (
        <p className="notice">
          Organisation: {filters.org}{" "}
          <button
            className="text-button"
            onClick={() => setFilter("org", null)}
          >
            Remove
          </button>
        </p>
      )}
      <section className="card">
        <Panel resource={resource} label="search results">
          {(data) => (
            <>
              <div className="section-heading">
                <h2>{number(data.count)} records</h2>
                <span className="muted">Best matches first</span>
              </div>
              {data.results.length ? (
                <ResultList rows={data.results} navigate={navigate} />
              ) : (
                <Empty title="No records match these filters">
                  Try fewer or simpler words, or use “Clear filters” to widen the
                  search.
                </Empty>
              )}
              <Pagination
                count={data.count}
                offset={offset}
                onChange={(v) => navigate({ offset: v })}
              />
            </>
          )}
        </Panel>
      </section>
    </>
  );
}
function Matrix({ revision, navigate, research = false }) {
  const resource = useResource("/gaps/matrix", revision);
  return (
    <section className="card matrix-card">
      <div className="section-heading">
        <div>
          <h2>Patents by mineral and stage</h2>
          <p className="muted">
            {research
              ? "Patent and research counts for each mineral and stage."
              : "Each box counts patent applications for one mineral at one stage, from exploration to recycling. Darker boxes have more. Select a box to see its records."}
          </p>
        </div>
        <span className="legend">
          <i /> Darker = more patents
        </span>
      </div>
      <Panel resource={resource} label="technology matrix">
        {(data) => {
          const max = Math.max(
            1,
            ...Object.values(data.cells).flatMap((row) =>
              Object.values(row).map((c) => c.patents),
            ),
          );
          return (
            <>
              <div className="matrix-scroll">
                <table className="matrix">
                  <caption className="sr-only">
                    Patent counts by mineral and value-chain stage
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Mineral</th>
                      {STAGES.map(([s, name]) => (
                        <th scope="col" key={s}>
                          {name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {MINERALS.map(([m, name]) => (
                      <tr key={m}>
                        <th scope="row">
                          <span className="element">{m}</span>
                          <span>{name}</span>
                        </th>
                        {STAGES.map(([s, label]) => {
                          const c = data.cells[m]?.[s] || {
                            patents: 0,
                            research: 0,
                          };
                          return (
                            <td key={s}>
                              <button
                                style={{
                                  "--intensity":
                                    0.07 + 0.65 * Math.sqrt(c.patents / max),
                                }}
                                aria-label={`${name}, ${label}: ${c.patents} patents. View records`}
                                onClick={() =>
                                  navigate({
                                    page: "search",
                                    mineral: m,
                                    stage: s,
                                    kind: "patent",
                                    q: null,
                                    offset: null,
                                    org: null,
                                  })
                                }
                              >
                                <strong>{number(c.patents)}</strong>
                                {research && (
                                  <small>{number(c.research)} research</small>
                                )}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="footnote">
                A record can appear in more than one box. Records the software
                could not tag with a mineral and stage are left out of this grid
                but can still be found through search.
              </p>
            </>
          );
        }}
      </Panel>
    </section>
  );
}
function CoverageBars({ data }) {
  return (
    <div className="coverage-bars">
      {[
        ["Mineral classified", data.classified_mineral],
        ["Stage classified", data.classified_stage],
        ["Both labels", data.classified_both],
      ].map(([label, n]) => (
        <div key={label}>
          <div>
            <span>{label}</span>
            <strong>
              {percent(n, data.records)}% <small>{number(n)} records</small>
            </strong>
          </div>
          <progress
            max={Math.max(1, data.records)}
            value={n}
            aria-label={label}
          />
        </div>
      ))}
    </div>
  );
}
function Organisations({ params, navigate, revision }) {
  const q = params.get("orgQuery") || "";
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]);
  const offset = Math.max(0, Number(params.get("directoryOffset")) || 0);
  const selected = params.get("organisation");
  const orgOffset = Math.max(0, Number(params.get("orgOffset")) || 0);
  const directory = useResource(
    query("/orgs", { q, offset, limit: 25 }),
    revision,
  );
  const profile = useResource(
    selected
      ? query("/orgs/records", { name: selected, offset: orgOffset, limit: 25 })
      : null,
    revision,
  );
  return (
    <>
      <PageHead eyebrow="INSTITUTIONS" title="Who is working on critical minerals?">
        Universities, CSIR laboratories, public sector undertakings and companies
        that have filed patents or published research, with the most active first.
        Select a name to see its records and partners.
      </PageHead>
      <div className="org-layout">
        <section className="card directory">
          <form
            className="directory-search"
            onSubmit={(e) => {
              e.preventDefault();
              navigate({ orgQuery: draft, directoryOffset: null });
            }}
          >
            <label htmlFor="org-search">Find an organisation</label>
            <div>
              <input
                id="org-search"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Name or part of a name"
              />
              <button aria-label="Search organisations">
                <Icon name="search" />
              </button>
            </div>
          </form>
          <Panel resource={directory} label="organisation directory">
            {(d) => (
              <>
                <p className="directory-count">
                  {number(d.count)} organisations · ordered by activity
                </p>
                <div className="directory-list">
                  {d.results.map((o) => (
                    <button
                      key={o.name}
                      className={selected === o.name ? "selected" : ""}
                      onClick={() =>
                        navigate({ organisation: o.name, orgOffset: null })
                      }
                    >
                      <span>{o.name}</span>
                      <span className="mono">{number(o.count)}</span>
                    </button>
                  ))}
                </div>
                {!d.results.length && (
                  <Empty title="No organisations found">
                    Try a shorter part of the name.
                  </Empty>
                )}
                <Pagination
                  count={d.count}
                  offset={offset}
                  onChange={(v) => navigate({ directoryOffset: v })}
                />
              </>
            )}
          </Panel>
        </section>
        <section className="card profile">
          {!selected ? (
            <Empty title="Choose an organisation">
              Select a name from the directory to inspect its patents and
              co-filers.
            </Empty>
          ) : (
            <Panel resource={profile} label="organisation profile">
              {(p) => (
                <>
                  <p className="eyebrow">ORGANISATION PROFILE</p>
                  <h2 className="org-name">{p.org}</h2>
                  <p className="muted">
                    {number(p.count)} records in MineralIQ
                  </p>
                  <div className="profile-actions">
                    <button
                      onClick={() =>
                        navigate({
                          page: "search",
                          org: p.org,
                          q: null,
                          mineral: null,
                          stage: null,
                          kind: null,
                          offset: null,
                        })
                      }
                    >
                      Search these records <Icon name="arrow" />
                    </button>
                    <button
                      onClick={() =>
                        navigate({ page: "gaps", relatedOrg: p.org })
                      }
                    >
                      Organisations doing similar work
                    </button>
                  </div>
                  <details className="cofilers">
                    <summary>
                      Filed patents together with ({p.co_orgs.length}
                      {p.co_orgs.length === 100 ? "+" : ""})
                    </summary>
                    {p.co_orgs.length ? (
                      <div className="cofiler-list">
                        {p.co_orgs.map((o) => (
                          <button
                            className="text-button"
                            key={o}
                            onClick={() =>
                              navigate({ organisation: o, orgOffset: null })
                            }
                          >
                            {o}
                          </button>
                        ))}
                      </div>
                    ) : (
                      <p className="muted">
                        No co-filers observed in this corpus.
                      </p>
                    )}
                  </details>
                  <ResultList rows={p.results} navigate={navigate} />
                  <Pagination
                    count={p.count}
                    offset={orgOffset}
                    onChange={(v) => navigate({ orgOffset: v })}
                  />
                </>
              )}
            </Panel>
          )}
        </section>
      </div>
    </>
  );
}
function Gaps({ params, navigate, revision }) {
  const selected = params.get("relatedOrg") || "";
  const [draft, setDraft] = useState(selected);
  useEffect(() => setDraft(selected), [selected]);
  const related = useResource(
    selected
      ? query("/gaps/collaborations", { org: selected, limit: 20 })
      : null,
    revision,
  );
  return (
    <GapAnalysis params={params} navigate={navigate} revision={revision}>
      <section className="card" id="gap-partners" aria-labelledby="gap-partners-h">
        <h2 id="gap-partners-h">3. Find possible partners</h2>
        <p className="muted">
          Enter an organisation to see others with patents on the same
          minerals and stages. Organisations that already file patents
          together are left out.
        </p>
        <form
          className="inline-form"
          onSubmit={(e) => {
            e.preventDefault();
            navigate({ relatedOrg: draft });
          }}
        >
          <label className="field">
            <span>Organisation name</span>
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="For example, CSIR"
              required
            />
          </label>
          <button className="primary">Find similar organisations</button>
          <button
            type="button"
            onClick={() => navigate({ page: "organisations" })}
          >
            Browse organisations
          </button>
        </form>
        {!selected ? (
          <Empty title="Choose an organisation to begin">
            Type its name above, or open it under Organisations and select
            "Organisations doing similar work". Up to 20 are shown, closest
            first.
          </Empty>
        ) : (
          <Panel resource={related} label="similar organisations">
            {(r) =>
              r.suggestions.length ? (
                <>
                  <p>
                    Organisations with patents on the same topics as{" "}
                    <strong>{displayName(selected)}</strong>:
                  </p>
                  <div className="related-grid">
                    {r.suggestions.map((s) => (
                      <button
                        key={s.org_b}
                        onClick={() =>
                          navigate({
                            page: "organisations",
                            organisation: s.org_b,
                            orgOffset: null,
                          })
                        }
                      >
                        <strong>{displayName(s.org_b)}</strong>
                        <span>
                          {s.shared_cells.length} shared{" "}
                          {s.shared_cells.length === 1 ? "topic" : "topics"}
                        </span>
                        <small>
                          {s.shared_cells
                            .slice(0, 3)
                            .map(
                              (c) =>
                                mineralName(c.mineral) +
                                " / " +
                                stageName(c.stage),
                            )
                            .join(" · ")}
                        </small>
                      </button>
                    ))}
                  </div>
                </>
              ) : (
                <Empty title="No similar organisations found">
                  This organisation has no patents with an assigned mineral and
                  stage yet, or no other organisation shares its topics.
                </Empty>
              )
            }
          </Panel>
        )}
        <p className="footnote">
          Similar patents do not mean two organisations would work well
          together. Check before contacting them.
        </p>
      </section>
    </GapAnalysis>
  );
}
function Alerts({ revision, navigate }) {
  const resource = useResource("/alerts/events", revision, true);
  const [criteria, setCriteria] = useState({ mineral: "LI", stage: "", q: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setMessage("");
    setError("");
    try {
      await subscribe({
        ...criteria,
        mineral: criteria.mineral || null,
        stage: criteria.stage || null,
        kind: "patent",
      });
      setMessage(
        "Subscription saved. Future matching patents will appear in your inbox.",
      );
    } catch (err) {
      setError("Could not save subscription. " + err.message);
    } finally {
      setSaving(false);
    }
  };
  return (
    <>
      <PageHead eyebrow="GET ALERTS" title="Be told about new patents">
        Choose a mineral, a stage or some words. When a new matching patent
        application is published, it appears in the alert list below.
      </PageHead>
      <section className="card">
        <h2>Create a patent alert</h2>
        <form className="inline-form" onSubmit={save}>
          <Select
            label="Mineral"
            value={criteria.mineral}
            options={MINERALS}
            onChange={(v) => setCriteria({ ...criteria, mineral: v })}
            all="All minerals"
          />
          <Select
            label="Stage"
            value={criteria.stage}
            options={STAGES}
            onChange={(v) => setCriteria({ ...criteria, stage: v })}
            all="All stages"
          />
          <label className="field grow">
            <span>Keywords (optional)</span>
            <input
              value={criteria.q}
              maxLength={1000}
              onChange={(e) => setCriteria({ ...criteria, q: e.target.value })}
              placeholder="e.g. direct lithium extraction"
            />
          </label>
          <button className="primary" disabled={saving}>
            {saving ? "Saving…" : "Create alert"}
          </button>
        </form>
        {message && (
          <p className="success" role="status">
            {message}
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <p className="footnote">
          Alerts are shared by everyone using this installation. Only newly
          published applications trigger an alert; corrections to existing
          records do not.
        </p>
      </section>
      <section className="card">
        <div className="section-heading">
          <h2>Alert inbox</h2>
          <span className="muted">Checks automatically after ingestion</span>
        </div>
        <Panel resource={resource} label="alert inbox">
          {(data) =>
            data.events.length ? (
              <div className="results">
                {data.events.map((e) => (
                  <article className="result" key={e.id}>
                    <p className="result-meta">
                      {date(e.created_at)} · New match
                    </p>
                    <h3>
                      <a
                        href={query("/", {
                          page: "alerts",
                          record: e.record_id,
                        })}
                        onClick={(ev) => {
                          ev.preventDefault();
                          navigate({ record: e.record_id });
                        }}
                      >
                        {e.title}
                      </a>
                    </h3>
                  </article>
                ))}
              </div>
            ) : (
              <Empty title="No matching arrivals yet">
                Create an alert above. New matching records will appear after a
                scheduled or manual ingestion run.
              </Empty>
            )
          }
        </Panel>
      </section>
    </>
  );
}
function Coverage({ resource, feed }) {
  return (
    <>
      <PageHead eyebrow="DATA & METHODS" title="What the data covers">
        Where the records come from, how up to date they are, and how reliable
        the automatic tags are. Read this before quoting any figure.
      </PageHead>
      <Panel resource={resource} label="data coverage">
        {(c) => (
          <>
            <ClassifierNotice classifier={c.classifier}/>
            <div className="stats">
              <div className="stat">
                <p>Indexed records</p>
                <strong>{number(c.records)}</strong>
                <span>Canonical records after merging</span>
              </div>
              <div className="stat">
                <p>Mineral unclassified</p>
                <strong>{number(c.unclassified_mineral)}</strong>
                <span>Retained in search</span>
              </div>
              <div className="stat">
                <p>Stage unclassified</p>
                <strong>{number(c.unclassified_stage)}</strong>
                <span>Excluded from stage-specific cells</span>
              </div>
              <div className="stat">
                <p>Research records</p>
                <strong>{number(c.by_kind.rd + c.by_kind.publication)}</strong>
                <span>Live metadata and project portfolios</span>
              </div>
            </div>
            <div className="two-columns">
              <section className="card">
                <h2>Classification completeness</h2>
                <CoverageBars data={c} />
                <p className="footnote">
                  {c.classification_method}. Taxonomy {c.taxonomy_version}. The
                  AI-reference evaluation and deployment status are shown in Quality review.
                  Independent expert validation remains pending.
                </p>
              </section>
              <section className="card">
                <h2>What this data can and cannot show</h2>
                <ul className="explanation-list">
                  <li>
                    <strong>Patent discovery and source inspection</strong>
                    <p>
                      Indian publications from January 2025, retrieved through
                      the IPO Journal and available EPO OPS results.
                    </p>
                  </li>
                  <li>
                    <strong>Exploratory technology mapping</strong>
                    <p>
                      Mineral and stage labels use the active classifier. Its deployment
                      status and measured limitations remain visible in Quality review.
                    </p>
                  </li>
                  <li>
                    <strong>Technology readiness levels are estimates</strong>
                    <p>
                      Each record's TRL is estimated from the words it uses about
                      scale (laboratory, pilot plant, commercial plant). The words
                      used are shown on every record.
                    </p>
                  </li>
                  <li>
                    <strong>Research interpretation requires review</strong>
                    <p>
                      Live research metadata is ingested. Independent label
                      review and expert interpretation remain required; undated
                      project portfolios are excluded from the date-based
                      matrix.
                    </p>
                  </li>
                </ul>
              </section>
            </div>
          </>
        )}
      </Panel>
      <section className="card">
        <h2>Source freshness</h2>
        <SourceDetails resource={feed} />
        <p className="footnote">
          OPS returned sparse Indian coverage in the authenticated pilot. Source
          overlap is merged, so source totals are not additive.
        </p>
      </section>
    </>
  );
}
function SourceDetails({ resource }) {
  return (
    <Panel resource={resource} label="source status">
      {(f) =>
        f.mode !== "postgres" ? (
          <p className="notice">
            Development data. Live feed is not configured.
          </p>
        ) : (
          <>
            <div className="source-cards">
              {f.sources.map((s) => (
                <div key={s.source_id}>
                  <div>
                    <h3>{sourceName(s.source_id)}</h3>
                    <span
                      className={`status ${s.stale || s.status !== "success" ? "warn" : ""}`}
                    >
                      {s.stale ? "Stale" : s.status}
                    </span>
                  </div>
                  <strong>
                    {number(s.records)} <small>records observed</small>
                  </strong>
                  <p>
                    Last success:{" "}
                    {s.last_success
                      ? new Date(s.last_success).toLocaleString("en-IN")
                      : "Awaiting first success"}
                  </p>
                  {s.details?.reason && (
                    <p className="notice">{s.details.reason}</p>
                  )}
                  {s.details?.retry_at && (
                    <p>
                      Retry after{" "}
                      {new Date(s.details.retry_at).toLocaleString("en-IN")}
                    </p>
                  )}
                </div>
              ))}
            </div>
            <p className="footnote">
              Daily updates at 02:00 IST · Revision {f.revision} · Freshness
              threshold: 36 hours
            </p>
          </>
        )
      }
    </Panel>
  );
}
export default function App() {
  const [params, navigate] = useLocation();
  const requested = params.get("page") === "overview" ? "home" : params.get("page");
  const page = PAGES.includes(requested) ? requested : "home";
  const prefs = usePreferences();
  useExternalLinkNotice(prefs.lang);
  const [mobile, setMobile] = useState(false);
  const [sources, setSources] = useState(false);
  const feed = useResource("/ingest/status", 0, true);
  const revision = feed.data?.revision || 0;
  const coverage = useResource("/coverage", revision);
  const selectedRecord = params.get("record");
  const main = useRef(null);
  const previousPage = useRef(page);
  useEffect(() => {
    if (page !== previousPage.current) {
      setMobile(false);
      main.current?.focus();
      previousPage.current = page;
    }
  }, [page]);
  const t = STRINGS[prefs.lang];
  useEffect(() => {
    document.title = `${t.nav[page] || SECONDARY[page] || ""} | MineralIQ`;
  }, [page, t]);
  const freshness = feed.error
    ? "Source status unavailable"
    : !feed.data
      ? "Checking sources"
      : feed.data.mode !== "postgres"
        ? "Development data"
        : feed.data.sources.some((s) => s.stale || s.status !== "success")
          ? "Source attention needed"
          : "Sources up to date";
  const updated = feed.data?.sources
    ?.map((s) => s.last_success)
    .filter(Boolean)
    .sort()
    .pop();
  return (
    <LangContext.Provider value={prefs.lang}>
      <a className="skip-link" href="#main">
        {t.skip}
      </a>
      <div
        className="site"
        inert={selectedRecord ? "" : undefined}
        aria-hidden={selectedRecord ? true : undefined}
      >
        <GovStrip prefs={prefs} navigate={navigate} />
        <SiteHeader
          page={page}
          navigate={navigate}
          mobile={mobile}
          setMobile={setMobile}
          freshness={freshness}
          sourcesOpen={sources}
          onFreshness={() => setSources(!sources)}
        />
        {sources && (
          <div className="source-expand">
            <SourceDetails resource={feed} />
          </div>
        )}
        <main id="main" ref={main} tabIndex="-1" className="site-main">
          <div className="page-content">
            <Breadcrumb page={page} navigate={navigate} title={SECONDARY[page]} />
            {["coverage", "research", "quality"].includes(page) && (
              <MethodsTabs page={page} navigate={navigate} />
            )}
            {page === "home" && <Home navigate={navigate} revision={revision} />}
            {page === "search" && (
              <Search params={params} navigate={navigate} revision={revision} />
            )}
            {page === "map" && (
              <>
                <PageHead eyebrow="MINERALS MAP" title="From the mine to recycling">
                  Every mineral passes through six stages: exploration, mining,
                  beneficiation (upgrading ore), extraction and refining, making
                  materials, and recycling. The map shows how much patent activity
                  there is at each stage, so you can see where India is active.
                </PageHead>
                <Matrix revision={revision} navigate={navigate} />
              </>
            )}
            {page === "organisations" && (
              <Organisations params={params} navigate={navigate} revision={revision} />
            )}
            {page === "trends" && <Trends params={params} navigate={navigate} revision={revision} />}
            {page === "gaps" && (
              <Gaps params={params} navigate={navigate} revision={revision} />
            )}
            {page === "alerts" && <Alerts revision={revision} navigate={navigate} />}
            {page === "research" && (
              <Research revision={revision} navigate={navigate} params={params} />
            )}
            {page === "quality" && <Quality revision={revision} navigate={navigate} />}
            {page === "coverage" && <Coverage resource={coverage} feed={feed} />}
            {page === "help" && <Help navigate={navigate} />}
            {page === "sitemap" && <Sitemap navigate={navigate} />}
            {page === "policies" && <Policies />}
            {page === "contact" && <Contact />}
            {page === "about" && <About />}
          </div>
        </main>
        <SiteFooter navigate={navigate} updated={updated} />
      </div>
      <Assistant params={params} navigate={navigate} />
      {selectedRecord && (
        <RecordDrawer
          key={selectedRecord}
          id={selectedRecord}
          navigate={navigate}
          revision={revision}
        />
      )}
    </LangContext.Provider>
  );
}

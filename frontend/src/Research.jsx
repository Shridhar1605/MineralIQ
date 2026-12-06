import React, { useEffect, useState } from "react";
import AIReview from "./AIReview";
import { useResource } from "./hooks";
import { request, query } from "./api";

function State({ resource, children }) {
  return (
    <>
      {resource.error && (
        <div role="alert" className="error">
          {resource.error.message}
          <button onClick={resource.retry}>Retry</button>
        </div>
      )}
      {resource.loading && !resource.data && (
        <p role="status">Loading evidence…</p>
      )}
      {resource.data && children(resource.data)}
    </>
  );
}
export function RelationshipList({ record, revision, onOpen }) {
  const resource = useResource(
    query("/research/links", { record, limit: 10 }),
    revision,
  );
  return (
    <section className="research-evidence">
      <h3>Research relationships</h3>
      <State resource={resource}>
        {(data) =>
          data.count ? (
            <>
              <p className="footnote">
                {data.count.toLocaleString()} evidence entries. Inferred
                candidates require review and do not establish technology
                transfer.
              </p>
              <div className="related-grid">
                {data.results.map((link, i) => (
                  <article
                    className="relationship"
                    key={link.from_id + link.to_id + i}
                  >
                    <span className="badge">
                      {link.relation === "explicit_reference"
                        ? "Explicit source reference"
                        : `${link.review_state || "unreviewed"} topical candidate`}
                    </span>
                    <h4>
                      <button
                        className="text-button"
                        onClick={() => onOpen(link.from_id)}
                      >
                        {link.from_title}
                      </button>{" "}
                      →{" "}
                      <button
                        className="text-button"
                        onClick={() => onOpen(link.to_id)}
                      >
                        {link.to_title}
                      </button>
                    </h4>
                    <details>
                      <summary>Inspect evidence</summary>
                      <p>{link.evidence.meaning}</p>
                      {link.evidence.doi && <p>DOI: {link.evidence.doi}</p>}
                      {link.evidence.application && (
                        <p>Application: {link.evidence.application}</p>
                      )}
                      {link.evidence.shared_title_terms && (
                        <p>
                          Shared title terms:{" "}
                          {link.evidence.shared_title_terms.join(", ")}
                        </p>
                      )}
                      {link.evidence.shared_organisations?.length > 0 && (
                        <p>
                          Organisation overlap:{" "}
                          {link.evidence.shared_organisations.join(", ")}
                        </p>
                      )}
                      <small>
                        Method {link.method} · Input revision{" "}
                        {link.input_revision}
                      </small>
                    </details>
                  </article>
                ))}
              </div>
            </>
          ) : (
            <p className="muted">
              No supported reference or qualifying topical candidate was found
              in the indexed corpus.
            </p>
          )
        }
      </State>
    </section>
  );
}
export function Research({ revision, navigate, params }) {
  const [draft, setDraft] = useState(params.get('linkQuery') || '');
  const filters = { q: params.get('linkQuery'), mineral: params.get('linkMineral'), stage: params.get('linkStage'), relation: params.get('linkRelation'), review_state: params.get('linkReview'), ai_state: params.get('linkAI'), limit: 10, offset: Math.max(0, Number(params.get('linkOffset')) || 0) };
  const source = useResource(query('/research/links', filters), revision);
  const quality = useResource('/quality/status', revision);
  const change = (name, value) => navigate({ [name]: value, linkOffset: null, linkExpanded: null });
  const mineral = [['LI','Lithium'],['REE','Rare earths'],['GRA','Graphite'],['CO','Cobalt'],['NI','Nickel']];
  const stages = [['exploration','Exploration'],['mining','Mining'],['beneficiation','Beneficiation'],['extraction_refining','Extraction / refining'],['materials','Materials'],['recycling','Recycling']];
  return <>
    <div className="page-head"><div><p className="eyebrow">CONNECTED RESEARCH</p><h1>Research links</h1><p className="lede">Explore connections between research and patent records, and inspect the evidence behind each link.</p></div></div>
    <details className="link-method"><summary>How these links are found</summary><p>Explicit references identify a DOI, application or project number in source text. Topical candidates share terms, minerals, stages or organisations. A link does not establish that research produced a patent.</p></details>
    <section className="card link-explorer" aria-label="Research links">
      <form className="link-filters" onSubmit={e => { e.preventDefault(); change('linkQuery', draft); }}>
        <label>Search titles<input value={draft} onChange={e => setDraft(e.target.value)} placeholder="Search research or patent title" /></label><button type="submit">Search</button>
        {[['linkMineral','Mineral',mineral],['linkStage','Stage',stages],['linkRelation','Relationship',[['candidate','Topical candidate'],['explicit_reference','Explicit reference']]],['linkReview','Human review',[['unreviewed','Unreviewed'],['supported','Supported'],['rejected','Rejected'],['disputed','Disputed']]],['linkAI','AI assessment',[['unreviewed','Not assessed'],['supported','Supported'],['not_supported','Not supported'],['uncertain','Uncertain']]]].map(([name,label,options]) => <label key={name} htmlFor={name}>{label}<select id={name} value={params.get(name) || ''} onChange={e => change(name,e.target.value)}><option value="">All</option>{options.map(([v,l]) => <option key={v} value={v}>{l}</option>)}</select></label>)}
      </form>
      <State resource={source}>{data => <><p className="muted">{data.count.toLocaleString()} relationships · {data.count ? `${filters.offset + 1}–${filters.offset + data.results.length}` : 'No matching results'}</p>
        {data.results.map(link => { const key = `${link.from_id}|${link.to_id}`; const expanded = params.get('linkExpanded') === key; return <article className="link-card" key={`${key}|${link.method}`}>
          <div className="link-badges"><span className="badge">{link.relation === 'explicit_reference' ? 'Explicit reference' : 'Topical candidate'}</span><span className="badge">Human: {link.review_state || 'unreviewed'}</span>{link.ai_assessment && <span className="badge">AI: {(link.ai_state || 'uncertain').replaceAll('_',' ')}</span>}</div>
          <div className="link-pair">{[['Research record',link.from_id,link.from_title,link.from_kind,link.from_date,link.from_orgs],['Related record',link.to_id,link.to_title,link.to_kind,link.to_date,link.to_orgs]].map(([label,id,title,kind,date,orgs]) => <div key={id}><p className="link-label">{label}</p><button className={`text-button link-title ${expanded ? 'expanded' : ''}`} onClick={() => navigate({record:id})}>{title}</button><p className="link-meta">{[kind,date,Array.isArray(orgs) ? orgs.slice(0,2).join(', ') : ''].filter(Boolean).join(' · ')}</p></div>)}</div>
          <p className="link-summary">{link.relation === 'explicit_reference' ? 'A source references an identifier.' : 'Shared topic signals suggest a possible connection.'}</p>
          <button className="evidence-toggle" aria-expanded={expanded} onClick={() => navigate({linkExpanded:expanded ? null : key})}>{expanded ? 'Hide evidence' : 'View evidence'}</button>
          {expanded && <div className="link-evidence"><p>{link.evidence.meaning}</p>{link.evidence.shared_title_terms?.length > 0 && <p><strong>Shared terms:</strong> {link.evidence.shared_title_terms.join(', ')}</p>}{['doi','application','project_reference'].map(k => link.evidence[k] && <p key={k}><strong>{k.replaceAll('_',' ')}:</strong> {link.evidence[k]}</p>)}{link.evidence.shared_organisations?.length > 0 && <p><strong>Shared organisations:</strong> {link.evidence.shared_organisations.join(', ')}</p>}<p>Method {link.method} · Revision {link.input_revision}</p>{['from_url','to_url','source_url'].map(k => link.evidence[k] && /^https?:\/\//i.test(link.evidence[k]) && <a key={k} href={link.evidence[k]} target="_blank" rel="noreferrer">Open source ↗ </a>)}</div>}
        </article>; })}
        <div className="link-pagination"><button disabled={filters.offset === 0} onClick={() => navigate({linkOffset:Math.max(0,filters.offset-10),linkExpanded:null})}>Previous</button><span>Page {Math.floor(filters.offset/10)+1}</span><button disabled={filters.offset+10 >= data.count} onClick={() => navigate({linkOffset:filters.offset+10,linkExpanded:null})}>Next</button></div>
      </>}</State>
    </section>
    <section className="link-validation"><State resource={quality}>{s => <p>{s.validated ? 'Independent benchmark gates passed.' : 'Independent review is pending.'} <button className="text-button" onClick={() => navigate({page:'quality'})}>Open quality review</button></p>}</State></section>
  </>;
}
export function Quality({ revision, navigate }) {
  const [reviewer, setReviewer] = useState("");
  const [draft, setDraft] = useState("");
  const [kind, setKind] = useState("classification");
  const [attempt, setAttempt] = useState(0);
  const status = useResource("/quality/status", revision + attempt);
  const tasks = useResource(
    reviewer ? query("/quality/tasks", { kind, reviewer, limit: 1 }) : null,
    revision + attempt,
  );
  const task = tasks.data?.results[0];
  const [labels, setLabels] = useState({ mineral_ids: [], stage_ids: [] });
  const [human, setHuman] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const taxonomy = useResource("/taxonomy");
  useEffect(() => {
    setLabels({ mineral_ids: [], stage_ids: [] });
    setHuman(false);
    setError("");
  }, [task?.id]);
  const toggle = (key, id) =>
    setLabels({
      ...labels,
      [key]: labels[key].includes(id)
        ? labels[key].filter((v) => v !== id)
        : [...labels[key], id],
    });
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await request("/quality/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: task.id,
          reviewer,
          human_review: human,
          labels,
        }),
      });
      setMessage(
        "Independent review saved. The next unreviewed item is ready.",
      );
      setAttempt((n) => n + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };
  return (
    <>
      <div className="page-head">
        <div>
          <p className="eyebrow">BLINDED HUMAN REVIEW</p>
          <h1>Measure what is reliable.</h1>
          <p className="lede">
            Review frozen real records independently. Model predictions stay
            hidden; submissions are immutable.
          </p>
        </div>
      </div>
      <AIReview revision={revision} />
      <section className="card">
        <h2>Independent human validation</h2>
        <State resource={status}>
          {(s) =>
            s.batch ? (
              <>
                <p className="notice">
                  {s.validated
                    ? "Frozen benchmark gates passed."
                    : "Awaiting independent labels or unmet quality gates. No production accuracy claim is established."}
                </p>
                <p className="mono">
                  {s.batch} · corpus revision {s.revision}
                </p>
                <div className="stats">
                  <div className="stat">
                    <p>Classification reviewed</p>
                    <strong>
                      {s.classification.reviewed}/{s.classification.total}
                    </strong>
                    <span>First 50 need two independent reviewers</span>
                  </div>
                  <div className="stat">
                    <p>Organisation cases</p>
                    <strong>{s.organisation.reviewed}</strong>
                    <span>Minimum 50 real-name cases</span>
                  </div>
                  <div className="stat">
                    <p>Link cases reviewed</p>
                    <strong>{s.links.reviewed}</strong>
                    <span>Evidence support; recall is not estimated</span>
                  </div>
                </div>
                {s.classification.reviewed > 0 && (
                  <p>
                    Weighted mineral accuracy:{" "}
                    {(
                      s.classification.mineral.weighted_subset_accuracy * 100
                    ).toFixed(1)}
                    % · Weighted stage accuracy:{" "}
                    {(
                      s.classification.stage.weighted_subset_accuracy * 100
                    ).toFixed(1)}
                    %. Provisional until every gate passes.
                  </p>
                )}
                <details>
                  <summary>Sampling and gate requirements</summary>
                  <p className="footnote">
                    {s.manifest.sampling}. Estimates use population weights. A
                    minimum of 200 agreed/adjudicated labels, 50 double reviews,
                    80% initial agreement, five positives per taxonomy label,
                    85% subset accuracy and 0.75 macro-F1 are required. Entity
                    review also needs 50 cases, 90% agreement with reviewed
                    identities and zero errors among top-20 entities. Link
                    support requires 50 reviewed cases and 90% support.
                    Unresolved disagreements block validation.
                  </p>
                  <p className="footnote">
                    Organisation and link benchmarks are challenge/sample sets,
                    not evidence of population recall. The four-record legacy
                    fixture evaluation remains a regression test.
                  </p>
                </details>
              </>
            ) : (
              <p>
                No frozen real-data sample yet. It will be created after live
                research ingestion.
              </p>
            )
          }
        </State>
      </section>
      <section className="card">
        <h2>Review a record</h2>
        <form
          className="inline-form"
          onSubmit={(e) => {
            e.preventDefault();
            setReviewer(draft.trim());
            setMessage("");
          }}
        >
          <label className="field">
            <span>Independent reviewer name</span>
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              minLength={2}
              maxLength={100}
              required
            />
          </label>
          <button>Start review</button>
          <label className="field">
            <span>Review task</span>
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="classification">
                Mineral, stage and relevance
              </option>
              <option value="organisation">Organisation identity</option>
              <option value="link">Relationship evidence</option>
            </select>
          </label>
        </form>
        {message && (
          <p role="status" className="success">
            {message}
          </p>
        )}
        {reviewer && (
          <State resource={tasks}>
            {(data) =>
              !task ? (
                <p className="notice">
                  No remaining tasks for this reviewer and category. Independent
                  reviewers should use their own name.
                </p>
              ) : (
                <form className="review-form" onSubmit={save}>
                  <p className="mono">
                    {task.id} · {data.count} remaining for {reviewer}
                  </p>
                  {task.kind === "classification" ? (
                    <>
                      <h3>{task.input.title}</h3>
                      <p className="review-abstract">
                        {task.input.abstract ||
                          "Abstract missing. Review the available source and title; do not invent missing text."}
                      </p>
                      {task.input.source_url && (
                        <a
                          href={task.input.source_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Inspect source
                        </a>
                      )}
                      <fieldset>
                        <legend>
                          Relevant to critical-mineral technology?
                        </legend>
                        {[
                          [true, "Relevant"],
                          [false, "Not relevant"],
                        ].map(([v, text]) => (
                          <label key={text}>
                            <input
                              type="radio"
                              name="relevance"
                              required
                              checked={labels.relevant === v}
                              onChange={() =>
                                setLabels({ ...labels, relevant: v })
                              }
                            />
                            {text}
                          </label>
                        ))}
                      </fieldset>
                      {[
                        ["mineral_ids", "minerals", "Minerals"],
                        ["stage_ids", "value_chain_stages", "Stages"],
                      ].map(([key, tax, label]) => (
                        <fieldset key={key}>
                          <legend>{label} — leave empty if none apply</legend>
                          {taxonomy.data?.[tax].map((item) => (
                            <label key={item.id}>
                              <input
                                type="checkbox"
                                checked={labels[key].includes(item.id)}
                                onChange={() => toggle(key, item.id)}
                              />
                              {item.name}
                            </label>
                          ))}
                        </fieldset>
                      ))}
                      {task.reviews >= 2 && (
                        <label>
                          <input
                            type="checkbox"
                            checked={!!labels.adjudication}
                            onChange={(e) =>
                              setLabels({
                                ...labels,
                                adjudication: e.target.checked,
                              })
                            }
                          />
                          Third reviewer adjudication (explain your resolution
                          below)
                        </label>
                      )}
                    </>
                  ) : task.kind === "organisation" ? (
                    <>
                      <h3>{task.input.name}</h3>
                      <p>
                        Identify the institution or company independently. Keep
                        separate legal entities and laboratories distinct.
                      </p>
                      {task.input.evidence_urls.map((url) => (
                        <p key={url}>
                          <a href={url} target="_blank" rel="noreferrer">
                            Inspect observed source
                          </a>
                        </p>
                      ))}
                      <label className="field">
                        <span>Canonical organisation name</span>
                        <input
                          required
                          value={labels.canonical || ""}
                          onChange={(e) =>
                            setLabels({ ...labels, canonical: e.target.value })
                          }
                        />
                      </label>
                    </>
                  ) : (
                    <>
                      <h3>
                        {task.input.from_title} → {task.input.to_title}
                      </h3>
                      <button
                        type="button"
                        onClick={() => navigate({ record: task.input.from_id })}
                      >
                        Inspect research record
                      </button>{" "}
                      <button
                        type="button"
                        onClick={() => navigate({ record: task.input.to_id })}
                      >
                        Inspect related record
                      </button>
                      <p>{task.input.evidence.meaning}</p>
                      <p>
                        Shared terms:{" "}
                        {task.input.evidence.shared_title_terms?.join(", ") ||
                          "See identifier evidence"}
                      </p>
                      <fieldset>
                        <legend>
                          Does the source evidence support the displayed
                          reference or topical relationship?
                        </legend>
                        {[
                          [true, "Supported"],
                          [false, "Not supported"],
                        ].map(([v, text]) => (
                          <label key={text}>
                            <input
                              type="radio"
                              name="support"
                              required
                              checked={labels.supported === v}
                              onChange={() =>
                                setLabels({ ...labels, supported: v })
                              }
                            />
                            {text}
                          </label>
                        ))}
                      </fieldset>
                    </>
                  )}
                  <label className="field">
                    <span>
                      Review notes{" "}
                      {labels.adjudication
                        ? "(at least 20 characters)"
                        : "(optional)"}
                    </span>
                    <textarea
                      value={labels.notes || ""}
                      onChange={(e) =>
                        setLabels({ ...labels, notes: e.target.value })
                      }
                    />
                  </label>
                  <label className="human-confirm">
                    <input
                      type="checkbox"
                      required
                      checked={human}
                      onChange={(e) => setHuman(e.target.checked)}
                    />
                    I independently reviewed the evidence. These are human
                    labels, not copied model predictions.
                  </label>
                  {error && (
                    <p role="alert" className="error">
                      {error}
                    </p>
                  )}
                  <button className="primary" disabled={saving || !human}>
                    {saving ? "Saving…" : "Save independent review"}
                  </button>
                </form>
              )
            }
          </State>
        )}
      </section>
    </>
  );
}

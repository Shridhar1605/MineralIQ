import React, { useEffect, useState } from "react";
import { query } from "./api";
import { useResource } from "./hooks";
import { useT, STRINGS } from "./i18n";
import { ReadinessBars, TRL_LEVELS } from "./trl";
import { site } from "./team";

// Site structure following the Guidelines for Indian Government Websites
// (GIGW 3.0): identity strip with accessibility and language tools, header,
// primary navigation, breadcrumb, and a footer with the mandatory policy,
// help, sitemap, feedback and "last updated" links.

export const NAV = ["home", "search", "map", "organisations", "gaps", "trends", "alerts", "coverage", "help"];
// Pages reached from the footer, sitemap or another page rather than the menu.
export const SECONDARY = {
  about: "About",
  research: "Research links",
  quality: "Quality review",
  sitemap: "Sitemap",
  policies: "Website policies",
  contact: "Feedback & contact",
};
// Specialist pages sit under "Data & methods" in the breadcrumb.
export const PARENT = { research: "coverage", quality: "coverage" };

const pageLink = (page) => query("/", { page });

function Link({ to, navigate, children, ...props }) {
  return (
    <a
      href={pageLink(to)}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        navigate({ page: to, record: null });
      }}
      {...props}
    >
      {children}
    </a>
  );
}

const store = {
  get(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      /* preference is kept for this visit only */
    }
  },
};

export function usePreferences() {
  const [lang, setLang] = useState(() => (store.get("miq-lang") === "hi" ? "hi" : "en"));
  const [scale, setScale] = useState(() => Number(store.get("miq-scale")) || 1);
  const [contrast, setContrast] = useState(() => store.get("miq-contrast") === "high");
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.style.setProperty("--text-zoom", String(scale));
    document.documentElement.dataset.contrast = contrast ? "high" : "standard";
    store.set("miq-lang", lang);
    store.set("miq-scale", String(scale));
    store.set("miq-contrast", contrast ? "high" : "standard");
  }, [lang, scale, contrast]);
  return { lang, setLang, scale, setScale, contrast, setContrast };
}

// GIGW: users must be told before an external site opens.
export function useExternalLinkNotice(lang) {
  useEffect(() => {
    const onClick = (e) => {
      const a = e.target.closest?.("a[href]");
      if (!a || e.defaultPrevented) return;
      let url;
      try {
        url = new URL(a.href, location.href);
      } catch {
        return;
      }
      if (!/^https?:$/.test(url.protocol) || url.host === location.host) return;
      const message = (STRINGS[lang] || STRINGS.en).externalLink.replace("{url}", url.href);
      if (!window.confirm(message)) e.preventDefault();
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [lang]);
}

export function GovStrip({ prefs, navigate }) {
  const t = useT();
  const sizes = [
    [0.9, "A-", t.smaller],
    [1, "A", t.normal],
    [1.15, "A+", t.larger],
    [1.3, "A++", t.larger],
  ];
  return (
    <section className="gov-strip" aria-label="Government identity, accessibility and language options">
      <div className="gov-inner">
        <p className="gov-line">
          <span>{t.govLine}</span>
          <span className="gov-mission">{t.mission}</span>
        </p>
        <div className="gov-tools">
          <a className="gov-tool" href="#main">
            {t.skip}
          </a>
          <Link className="gov-tool" to="policies" navigate={navigate} onClick={(e) => {
            e.preventDefault();
            navigate({ page: "policies", record: null });
            setTimeout(() => document.getElementById("screen-reader")?.scrollIntoView(), 0);
          }}>
            {t.screenReader}
          </Link>
          <div className="text-size" role="group" aria-label={t.textSize}>
            {sizes.map(([value, label, title]) => (
              <button
                key={label}
                aria-pressed={prefs.scale === value}
                aria-label={`${title} (${label})`}
                title={title}
                onClick={() => prefs.setScale(value)}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            className="contrast-toggle"
            aria-pressed={prefs.contrast}
            onClick={() => prefs.setContrast(!prefs.contrast)}
            title={prefs.contrast ? t.standard : t.contrast}
          >
            <span aria-hidden="true">◐</span> {prefs.contrast ? t.standard : t.contrast}
          </button>
          <button
            className="lang-toggle"
            lang={prefs.lang === "en" ? "hi" : "en"}
            onClick={() => prefs.setLang(prefs.lang === "en" ? "hi" : "en")}
          >
            {t.otherLang}
          </button>
        </div>
      </div>
    </section>
  );
}

export function SiteHeader({ page, navigate, mobile, setMobile, freshness, onFreshness, sourcesOpen }) {
  const t = useT();
  const [draft, setDraft] = useState("");
  const current = PARENT[page] || page;
  return (
    <header className="site-header">
      <div className="site-header-inner">
        <a
          href="?page=home"
          className="site-brand"
          onClick={(e) => {
            e.preventDefault();
            navigate({ page: "home", record: null });
          }}
        >
          <span className="brand-mark" aria-hidden="true">
            M<span>IQ</span>
          </span>
          <span>
            <strong>{t.siteName}</strong>
            <small>{t.siteTag}</small>
          </span>
        </a>
        <form
          className="site-search"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            navigate({ page: "search", q: draft, offset: null, record: null });
          }}
        >
          <label className="sr-only" htmlFor="site-search">
            {t.searchSite}
          </label>
          <input
            id="site-search"
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={t.searchSite}
          />
          <button>{t.searchButton}</button>
        </form>
        <button className="freshness" aria-expanded={sourcesOpen} onClick={onFreshness}>
          <span className={`live-dot ${freshness !== "Sources up to date" ? "amber" : ""}`} />
          {freshness}
          <span className="chevron" aria-hidden="true">⌄</span>
        </button>
      </div>
      <nav className={`site-nav ${mobile ? "open" : ""}`} aria-label="Main navigation">
        <button
          className="menu-toggle"
          aria-label="Toggle navigation"
          aria-expanded={mobile}
          onClick={() => setMobile(!mobile)}
        >
          <span aria-hidden="true">☰</span> {t.menu}
        </button>
        <ul>
          {NAV.map((id) => (
            <li key={id}>
              <Link
                to={id}
                navigate={navigate}
                data-testid={`tab-${id}`}
                aria-current={current === id ? "page" : undefined}
              >
                {t.nav[id]}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}

export function Breadcrumb({ page, navigate, title }) {
  const t = useT();
  if (page === "home") return null;
  const parent = PARENT[page];
  return (
    <nav className="site-breadcrumb" aria-label="Breadcrumb">
      <ol>
        <li>
          <Link to="home" navigate={navigate}>{t.home}</Link>
        </li>
        {parent && (
          <li>
            <Link to={parent} navigate={navigate}>{t.nav[parent]}</Link>
          </li>
        )}
        <li aria-current="page">{t.nav[page] || title}</li>
      </ol>
    </nav>
  );
}

export function MethodsTabs({ page, navigate }) {
  const tabs = [
    ["coverage", "What the data covers"],
    ["research", "Research links"],
    ["quality", "Quality review"],
  ];
  return (
    <nav className="methods-tabs" aria-label="Data and methods sections">
      {tabs.map(([id, label]) => (
        <Link key={id} to={id} navigate={navigate} aria-current={page === id ? "page" : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}

export function SiteFooter({ navigate, updated }) {
  const t = useT();
  const f = t.footer;
  const policy = (anchor, label) => (
    <a
      href={query("/", { page: "policies" }) + "#" + anchor}
      onClick={(e) => {
        e.preventDefault();
        navigate({ page: "policies", record: null });
        setTimeout(() => document.getElementById(anchor)?.scrollIntoView(), 0);
      }}
    >
      {label}
    </a>
  );
  return (
    <footer className="site-footer">
      <div className="site-footer-inner">
        <nav aria-label="Footer">
          <ul>
            <li><Link to="about" navigate={navigate}>{f.about}</Link></li>
            <li><Link to="help" navigate={navigate}>{f.help}</Link></li>
            <li><Link to="sitemap" navigate={navigate}>{f.sitemap}</Link></li>
            <li><Link to="contact" navigate={navigate}>{f.feedback}</Link></li>
            <li>{policy("terms", f.terms)}</li>
            <li>{policy("privacy", f.privacy)}</li>
            <li>{policy("copyright", f.copyright)}</li>
            <li>{policy("hyperlinking", f.hyperlink)}</li>
            <li>{policy("disclaimer", f.disclaimer)}</li>
            <li>{policy("accessibility", f.accessibility)}</li>
          </ul>
        </nav>
        <div className="footer-team">
          <a href={pageLink("about")} onClick={(e) => { e.preventDefault(); navigate({ page: "about", record: null }); }}>
            <img src="/vit-logo.svg" alt="VIT logo" />
            <span>{f.team}</span>
          </a>
        </div>
        <p>{f.owner}</p>
        <p className="muted-on-dark">{f.sources}</p>
        <p className="footer-meta">
          <span>
            {f.updated}: {updated ? new Date(updated).toLocaleDateString("en-IN", { day: "2-digit", month: "2-digit", year: "numeric" }) : f.notAvailable}
          </span>
          <span>WCAG 2.1 AA target · GIGW 3.0 structure</span>
        </p>
      </div>
    </footer>
  );
}

function Loading({ resource, children }) {
  if (resource.error)
    return (
      <div className="error" role="alert">
        <span>Could not load this section. {resource.error.message}</span>
        <button onClick={resource.retry}>Retry</button>
      </div>
    );
  if (!resource.data)
    return (
      <div className="loading" role="status">
        <span className="spinner" /> Loading…
      </div>
    );
  return children(resource.data);
}

const n = (v) => (v || 0).toLocaleString("en-IN");
const MINERAL_IDS = ["LI", "REE", "GRA", "CO", "NI"];

export function Home({ navigate, revision }) {
  const t = useT();
  const h = t.homePage;
  const summary = useResource("/dashboard/summary?org_limit=8", revision);
  const orgs = useResource("/orgs?limit=1", revision);
  const readiness = useResource("/trl/summary", revision);
  const questions = [
    [h.q1, h.q1Help, { page: "organisations" }],
    [h.q2, h.q2Help, { page: "search", trl_band: "deployment", q: null }],
    [h.q3, h.q3Help, { page: "gaps" }],
    [h.q4, h.q4Help, { page: "trends" }],
  ];
  return (
    <>
      <section className="home-hero">
        <p className="eyebrow">{h.eyebrow}</p>
        <h1>{h.title}</h1>
        <p className="lede">{h.lede}</p>
      </section>
      <section aria-labelledby="questions-heading">
        <h2 id="questions-heading" className="home-section-title">{h.questions}</h2>
        <div className="question-grid">
          {questions.map(([title, help, target]) => (
            <a
              key={title}
              className="question-card"
              href={query("/", target)}
              onClick={(e) => {
                e.preventDefault();
                navigate({ ...target, record: null, offset: null });
              }}
            >
              <strong>{title}</strong>
              <span>{help}</span>
              <span className="question-arrow" aria-hidden="true">→</span>
            </a>
          ))}
        </div>
      </section>
      <section aria-labelledby="numbers-heading">
        <h2 id="numbers-heading" className="home-section-title">{h.numbers}</h2>
        <Loading resource={summary}>
          {(s) => (
            <div className="stats">
              {[
                [h.records, s.totals.records],
                [h.patents, s.totals.patents],
                [h.research, s.totals.rd + s.totals.publications],
                [h.institutions, orgs.data?.count],
              ].map(([label, value]) => (
                <div className="stat" key={label}>
                  <p>{label}</p>
                  <strong>{value == null ? "…" : n(value)}</strong>
                </div>
              ))}
            </div>
          )}
        </Loading>
      </section>
      <section className="card" aria-labelledby="readiness-heading">
        <h2 id="readiness-heading">{h.readiness}</h2>
        <p className="muted">{h.readinessLede}</p>
        <Loading resource={readiness}>
          {(r) => (
            <>
              <ReadinessBars
                bands={r.bands}
                total={r.records}
                onSelect={(band) => navigate({ page: "search", trl_band: band, offset: null, record: null })}
              />
              <p className="footnote">{h.estimateNote}</p>
            </>
          )}
        </Loading>
      </section>
      <section className="card home-orgs" aria-labelledby="orgs-heading">
        <div className="section-heading">
          <h2 id="orgs-heading">{h.mostActive}</h2>
          <a
            className="text-button"
            href={query("/", { page: "organisations" })}
            onClick={(e) => {
              e.preventDefault();
              navigate({ page: "organisations", record: null });
            }}
          >
            {h.allInstitutions} →
          </a>
        </div>
        <Loading resource={summary}>
          {(s) => (
            <div className="bar-chart">
              {s.top_orgs.map((o) => (
                <button
                  key={o.name}
                  onClick={() => navigate({ page: "organisations", organisation: o.name, orgOffset: null, record: null })}
                >
                  <span>{o.name}</span>
                  <strong>{n(o.count)}</strong>
                  <i style={{ width: `${(o.count / s.top_orgs[0].count) * 100}%` }} />
                </button>
              ))}
            </div>
          )}
        </Loading>
      </section>
      <section aria-labelledby="minerals-heading">
        <h2 id="minerals-heading" className="home-section-title">{h.mineralsTitle}</h2>
        <div className="mineral-cards">
          {MINERAL_IDS.map((id) => {
            const bands = readiness.data?.by_mineral?.[id];
            const total = bands ? bands.research + bands.development + bands.deployment : null;
            return (
              <article className="mineral-card" key={id}>
                <span className="element" aria-hidden="true">{id}</span>
                <h3>{t.minerals[id]}</h3>
                <p>{t.mineralUse[id]}</p>
                <p className="mineral-count">
                  <strong>{total == null ? "…" : n(total)}</strong> {h.recordsShort}
                  {bands && bands.deployment + bands.development > 0 && (
                    <small>
                      {n(bands.development + bands.deployment)} {t.trl.development.toLowerCase()} or later
                    </small>
                  )}
                </p>
                <button onClick={() => navigate({ page: "search", mineral: id, q: null, offset: null, record: null })}>
                  {h.view} →
                </button>
              </article>
            );
          })}
        </div>
      </section>
    </>
  );
}

const STAGE_HELP = [
  ["Exploration", "Finding where a mineral is in the ground: geological mapping, satellite and airborne surveys, drilling."],
  ["Mining", "Taking ore out of the ground or brine out of wells, and moving it."],
  ["Beneficiation", "Upgrading ore by crushing, grinding and separating the valuable mineral from waste rock."],
  ["Extraction / refining", "Chemical and high-temperature processes that turn concentrate into a pure metal or compound."],
  ["Materials", "Making products from the refined material: battery cathodes and anodes, magnets, alloys."],
  ["Recycling", "Recovering the mineral from used batteries, magnets, electronics and industrial waste."],
];

export function Help({ navigate }) {
  const go = (target) => (e) => {
    e.preventDefault();
    navigate({ ...target, record: null });
  };
  return (
    <>
      <div className="page-head">
        <div>
          <p className="eyebrow">HELP</p>
          <h1>How to use MineralIQ</h1>
          <p className="lede">
            No technical background is needed. This page explains what the website holds, how to find what you
            need, and what the terms on each page mean.
          </p>
        </div>
      </div>
      <section className="card">
        <h2>What is in MineralIQ?</h2>
        <p>
          Three kinds of record about five critical minerals (lithium, rare earths, graphite, cobalt and nickel):
        </p>
        <ul className="plain-list">
          <li><strong>Patent applications</strong> published in India, from the Official Journal of the Patent Office and the European Patent Office's database.</li>
          <li><strong>Research papers</strong> with at least one Indian author's institution, from OpenAlex and Indian repositories (CSIR-NML, NIScPR journals).</li>
          <li><strong>Research projects</strong> funded by the Ministry of Mines and listed by CSIR-NML.</li>
        </ul>
        <p>The database updates automatically every night at 2:00 am IST.</p>
      </section>
      <section className="card">
        <h2>Common tasks</h2>
        <ol className="task-list">
          <li><strong>See who works on a mineral.</strong> Open <a href="?page=organisations" onClick={go({ page: "organisations" })}>Institutions</a> and select a name, or search for a mineral and look at the names on each result.</li>
          <li><strong>Find technologies close to use.</strong> In <a href="?page=search" onClick={go({ page: "search" })}>Find records</a>, set <em>Readiness</em> to “Ready or near ready for use”.</li>
          <li><strong>Find weak areas.</strong> <a href="?page=gaps" onClick={go({ page: "gaps" })}>Gaps &amp; opportunities</a> compares research with patents for each mineral and stage.</li>
          <li><strong>Be told about new patents.</strong> <a href="?page=alerts" onClick={go({ page: "alerts" })}>Get alerts</a> lets you choose a mineral and stage to watch.</li>
          <li><strong>Read the original.</strong> Every record has a “View original source” button that opens the government or publisher page it came from.</li>
        </ol>
      </section>
      <section className="card" id="glossary">
        <h2>Glossary</h2>
        <dl className="glossary">
          <dt>Patent application</dt>
          <dd>A request to the Patent Office for exclusive rights to an invention. Publication means the application is public; it does not mean a patent has been granted.</dd>
          <dt>Applicant</dt>
          <dd>The person, institution or company that filed the patent application.</dd>
          <dt>Research paper</dt>
          <dd>A study published in a journal or repository. It shows research activity, not ownership of the technology.</dd>
          <dt>Value chain and stages</dt>
          <dd>
            The steps a mineral goes through from the ground to a product and back:
            <dl className="stage-glossary">
              {STAGE_HELP.map(([term, text]) => (
                <React.Fragment key={term}>
                  <dt>{term}</dt>
                  <dd>{text}</dd>
                </React.Fragment>
              ))}
            </dl>
          </dd>
          <dt>Technology Readiness Level (TRL)</dt>
          <dd>
            A 1-to-9 scale used by DST and the Ministry of Mines to describe how mature a technology is. MineralIQ
            estimates it from what each record says about the scale of work, and shows the words it relied on.
            <table className="trl-table">
              <caption className="sr-only">Technology readiness levels</caption>
              <thead>
                <tr><th scope="col">Level</th><th scope="col">Meaning</th><th scope="col">In plain words</th></tr>
              </thead>
              <tbody>
                {TRL_LEVELS.map(([level, label, plain]) => (
                  <tr key={level}><th scope="row">{level}</th><td>{label}</td><td>{plain}</td></tr>
                ))}
              </tbody>
            </table>
          </dd>
          <dt>Gap</dt>
          <dd>A mineral and stage where there is noticeably less patenting than research (or the other way round). A gap is a prompt to investigate, not a conclusion.</dd>
          <dt>Automatic tagging (classification)</dt>
          <dd>Records are tagged with minerals and stages by software. Tags can be wrong; the Data &amp; methods pages show how accurate they are.</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Questions</h2>
        <details className="faq"><summary>Is this the complete list of Indian patents?</summary><p>No. It covers patent applications published from January 2025 that mention the five minerals. Older filings, and filings that do not name a mineral, may be missing.</p></details>
        <details className="faq"><summary>Is a high readiness level a recommendation?</summary><p>No. It is an estimate from the record's own description. Treat it as a starting point and verify with the inventors or the source.</p></details>
        <details className="faq"><summary>Why do counts change from day to day?</summary><p>New records arrive every night and records are merged when two sources describe the same item.</p></details>
        <details className="faq"><summary>Can I use this in Hindi?</summary><p>Yes. Use the “हिन्दी” button at the top of every page. Menus, the home page and readiness labels are in Hindi; record titles and abstracts stay in the language of their source.</p></details>
      </section>
    </>
  );
}

export function Sitemap({ navigate }) {
  const t = useT();
  const groups = [
    ["Explore", ["home", "search", "map", "organisations"]],
    ["Analyse", ["gaps", "trends", "alerts"]],
    ["Data & methods", ["coverage", "research", "quality"]],
    ["About this website", ["help", "about", "contact", "policies"]],
  ];
  return (
    <>
      <div className="page-head"><div><p className="eyebrow">SITEMAP</p><h1>All pages</h1></div></div>
      <div className="sitemap-grid">
        {groups.map(([title, pages]) => (
          <section className="card" key={title}>
            <h2>{title}</h2>
            <ul className="plain-list">
              {pages.map((id) => (
                <li key={id}><Link to={id} navigate={navigate}>{t.nav[id] || SECONDARY[id]}</Link></li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}

export function Policies() {
  return (
    <>
      <div className="page-head">
        <div>
          <p className="eyebrow">WEBSITE POLICIES</p>
          <h1>Website policies</h1>
          <p className="lede">Terms of use, privacy, copyright, hyperlinking, disclaimer and accessibility for this prototype.</p>
        </div>
      </div>
      <section className="card policy" id="terms">
        <h2>Terms of use</h2>
        <p>MineralIQ is a prototype developed for the Critical Minerals Innovation Hackathon (CMiH 2026). It is provided for evaluation and research. Content is collected from public sources and may be incomplete or out of date. Use of this website means you accept these terms. Disputes are subject to the laws of India.</p>
      </section>
      <section className="card policy" id="privacy">
        <h2>Privacy policy</h2>
        <p>MineralIQ does not ask for your name, e-mail address or any other personal information, and does not use tracking or advertising cookies. Your language, text-size and contrast choices are stored only in your own browser. Alert subscriptions store only the mineral, stage and keywords you choose. Server logs may record IP addresses for security and are not shared.</p>
      </section>
      <section className="card policy" id="copyright">
        <h2>Copyright policy</h2>
        <p>Records remain subject to the terms of their sources. Patent data is from the Official Journal of the Patent Office, Government of India (public document) and EPO Open Patent Services (fair use). Research metadata is from OpenAlex (CC0) and open-access repositories (CSIR-NML Eprints, NIScPR), credited on each record. MineralIQ's own text, classifications and readiness estimates may be reproduced with acknowledgement, but not in a misleading context.</p>
      </section>
      <section className="card policy" id="hyperlinking">
        <h2>Hyperlinking policy</h2>
        <p>Links to external websites are provided for convenience; you will be told before leaving MineralIQ. We do not endorse external sites and are not responsible for their content or availability. You may link to MineralIQ pages without prior permission, but not inside frames on your own site.</p>
      </section>
      <section className="card policy" id="disclaimer">
        <h2>Disclaimer</h2>
        <p>Mineral and stage tags and readiness levels are produced automatically and are estimates. Publication of a patent application does not establish its legal status. Nothing on this website is legal, technical or investment advice. Always confirm with the original source before relying on any record.</p>
      </section>
      <section className="card policy" id="accessibility">
        <h2>Accessibility statement</h2>
        <p>MineralIQ aims to meet the Web Content Accessibility Guidelines (WCAG) 2.1 at level AA, as required by GIGW 3.0, so that it can be used by everyone, including people using assistive technologies.</p>
        <ul className="plain-list">
          <li>Every page can be used with a keyboard alone; a “Skip to main content” link appears first.</li>
          <li>Text size can be changed with the A- A A+ A++ buttons, and a high-contrast view is available at the top of every page.</li>
          <li>Charts have text equivalents, and colour is never the only way information is shown.</li>
          <li>The site works on mobile phones and at 200% browser zoom.</li>
        </ul>
        <p>Known limitations: record titles and abstracts are in the language of their source, and some specialist pages in Data &amp; methods contain dense tables. Please report any difficulty through the feedback page.</p>
      </section>
      <section className="card policy" id="screen-reader">
        <h2>Screen reader access</h2>
        <p>MineralIQ works with the following screen readers:</p>
        <table className="analysis-table">
          <caption className="sr-only">Screen readers</caption>
          <thead><tr><th scope="col">Screen reader</th><th scope="col">Platform</th><th scope="col">Licence</th></tr></thead>
          <tbody>
            <tr><td>NVDA (NonVisual Desktop Access)</td><td>Windows</td><td>Free</td></tr>
            <tr><td>JAWS</td><td>Windows</td><td>Commercial</td></tr>
            <tr><td>VoiceOver</td><td>macOS, iOS</td><td>Built in</td></tr>
            <tr><td>TalkBack</td><td>Android</td><td>Built in</td></tr>
          </tbody>
        </table>
      </section>
      <section className="card policy" id="archival">
        <h2>Content review and archival</h2>
        <p>Records are refreshed nightly from their sources. Records are kept with their source link and retrieval date; a record changed at the source is updated, not deleted. Policy pages are reviewed before each release.</p>
      </section>
    </>
  );
}

export function Contact() {
  return (
    <>
      <div className="page-head">
        <div>
          <p className="eyebrow">FEEDBACK &amp; CONTACT</p>
          <h1>Feedback and contact</h1>
          <p className="lede">Tell us about wrong tags, missing records, difficulty using the site, or features you need.</p>
        </div>
      </div>
      <section className="card">
        {site.contactEmail ? (
          <p>
            Write to <a href={`mailto:${site.contactEmail}`}>{site.contactEmail}</a>
            {site.owner && <> ({site.owner})</>}. Please include the record number (shown at the top of each record) if your
            feedback is about a record.
          </p>
        ) : (
          <p className="notice">
            Contact details will be published by the department that adopts this website. During the hackathon,
            please contact the team through the CMiH 2026 organisers.
          </p>
        )}
        <p>Website content is maintained by {site.owner || "the MineralIQ team"}.</p>
      </section>
    </>
  );
}

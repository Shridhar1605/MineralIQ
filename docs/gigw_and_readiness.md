# Government website structure, plain-language design and readiness levels

## Who the site is for

The main users are ministry officers who need answers, not search syntax:
who works on a mineral, how mature a technology is, where India is weak. The
site therefore opens on a **home page built around four questions**, uses
plain words everywhere ("Patent application", "Stage (mine to recycling)",
"Readiness"), explains every term on the **Help & glossary** page, and gives
each record a one-sentence summary ("Patent application by X, filed 11 Dec
2024. About lithium (recycling).") above the details. Specialist pages
(source status, research links, quality review) are grouped under
**Data & methods** so they do not crowd the main menu.

## GIGW 3.0 checklist (structure implemented in the frontend)

| Requirement | Where |
|---|---|
| Government identity strip, ownership statement | `GovStrip`, footer (`frontend/src/Site.jsx`). No State Emblem: its use is restricted by law to the government; the adopting department adds its own identity. |
| Bilingual (Hindi/English) with a language switch | `frontend/src/i18n.js`; `lang` attribute follows the choice. Menus, home page, footer and readiness labels are translated. |
| Skip to main content, screen reader access page | Strip links; `Policies` → *Screen reader access* |
| Text resize (A- A A+ A++) and high-contrast mode | Strip buttons; `site.css` (`--text-zoom`, `[data-contrast=high]`), remembered per browser |
| Primary navigation, breadcrumb, sitemap | `SiteHeader`, `Breadcrumb`, `Sitemap` |
| Footer: Help, Sitemap, Feedback/Contact, Terms, Privacy, Copyright, Hyperlinking, Disclaimer, Accessibility statement | `SiteFooter`, `Policies`, `Contact` |
| "Last updated" date | Footer, from the most recent successful source run |
| Warning before external links | `useExternalLinkNotice` |
| Source attribution | Footer and each record |
| WCAG 2.1 AA | Axe checks in `frontend/tests/workspace.spec.js` cover every main page |

**Before going live (department tasks, not code):** a qualified translator
reviews the Hindi; the department supplies the contact email and owner name
(`frontend/src/team.js` → `site`), its identity and logo; STQC GIGW
certification and a CERT-In empanelled security audit; hosting on a
`.gov.in` domain over HTTPS; and a full Hindi version of the specialist pages.

## Technology Readiness Level (TRL)

Every record carries an estimated TRL on the nine-level scale used by DST
and the Ministry of Mines S&T programme (`backend/app/classify/trl.py`).

- **How:** the title and abstract are scanned for phrases about the scale of
  work: "review" or "simulation" (TRL 1–2), "laboratory scale" (4), "bench
  scale" or "scale-up" (5), "pilot plant" (6), "field trials" (7), capacity
  in tonnes per day or "commissioned" (8), "commercial plant" (9). The
  highest supported level wins. Statements of intended use ("suitable for
  industrial production") are ignored, because patents use them as
  boilerplate. A review paper is placed at TRL 1, because it describes other
  people's work.
- **When the text is silent:** patents, papers and projects default to TRL 3
  (proof of concept), marked *low confidence*, with the basis "record type".
- **Transparency:** each record shows the phrases used, the confidence, and
  the 1–9 scale. A value with `basis: "expert"` (from future expert review)
  is never overwritten.
- **API:** `trl` on `/search` results and `/records/{id}`; `trl_band=research|development|deployment`
  filters search; `/trl/summary` gives counts by level, band and mineral.
- **Limits:** this is a text estimate, not an assessment. On the current
  fixture corpus about 98% of records sit at TRL 1–3, which matches what
  patent abstracts usually say but should be confirmed by sampling with
  domain experts (reuse the blinded review workflow in Quality review).

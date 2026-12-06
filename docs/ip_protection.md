# Protecting MineralIQ's IP when the source code is submitted

*Recommendation for the team. This is not legal advice: have the licence
wording below checked by your institution's IPR cell or a lawyer before use.*

## 1. What the rules already give you

CMiH 2026 Guidelines §12 (Intellectual Property):

- IP developed independently by a team during the hackathon **stays with the
  team** (subject to institutional rights).
- Submitting a prototype **does not transfer ownership** to JNARDDC or the
  Ministry of Mines.
- Taking a solution forward (funding, pilot, licensing, procurement,
  deployment) needs **a separate agreement before that work starts**.
- Teams are responsible for protecting proprietary work before disclosure.

So the ministry cannot take the code and deploy it for 33 minerals
without an agreement with you. Your protection should make that position
obvious, provable and enforceable. It should not depend on hiding things.

## 2. Your idea: ship a model trained on 5 minerals only

The instinct is right: keep the 33-mineral capability as a separate
deliverable. But a model alone is a weak lock in this codebase:

| Why it is weak | Evidence in the repo |
|---|---|
| Classification works without the model | `classify/lexicon.py` tags records from `taxonomy/taxonomy_v1.json`. Adding 28 minerals to that JSON makes the lexicon fallback cover them. |
| The model is easy to retrain | The learned classifier is a portable linear model (`classify/learned.py`), and `quality/training.py`, the labelling UI and the AI-review pipeline all ship with it. A competent team can label data and retrain in days. |
| Evaluators may see a crippled build | If parts look deliberately disabled, reviewers may score you down or treat it as misrepresentation (§15 lists "misrepresentation" as grounds for disqualification). |

The model is only one piece of the 33-mineral capability. Protect the whole
**knowledge pack**, which is the costly, expert-made part that code cannot
recreate:

1. The 33-mineral taxonomy and lexicons (minerals → stages → processes →
   sub-domains, with synonyms, formulae and Indian trade names).
2. Labelled gold and hold-out data, plus blinded review results.
3. Organisation alias tables (entity resolution for Indian institutions).
4. Trained model weights and their evaluation reports.
5. Calibrated TRL rules and source adapters for additional Indian portals.

## 3. Recommended approach: three layers

### Layer 1: legal (strongest and cheapest)

1. **Licence the submission for evaluation only.** Do not use MIT or Apache:
   those let anyone deploy it. Add a `LICENSE` file and a header line to
   each source file. Draft for review:

   > Copyright © 2026 <team members / institution>. All rights reserved.
   > This software and its data are provided to JNARDDC and the Ministry of
   > Mines solely to evaluate the team's entry to CMiH 2026. No right is
   > granted to deploy, operate in production, modify for deployment,
   > sublicense or redistribute it, in whole or in part, without a separate
   > written agreement with the copyright holders, as provided in Section 12
   > of the CMiH 2026 Guidelines.

2. **Register the copyright** of the source code and the taxonomy as literary
   works with the Copyright Office, India (copyright.gov.in). Registration is
   inexpensive and gives you prima facie evidence of authorship and date.
3. **Keep proof of authorship.** Keep the git history (dated commits). Before
   submitting, record the SHA-256 hash of the submitted archive and email it
   to yourselves and your mentor, so you have a dated, independent record.
4. **Don't count on a patent for the software.** Computer programmes "per
   se" are excluded under Section 3(k) of the Patents Act. A patent is only
   realistic for a genuinely technical method, and then only *before* public
   disclosure.
5. **Ask the organisers in writing** whether submitted code is kept
   confidential and who can access it (§12 says detailed conditions "may be
   notified").

### Layer 2: architecture (your idea, generalised)

- Make the code **mineral-agnostic**: the number of minerals is data, not
  code. Today `frontend/src/App.jsx` and `Analytics.jsx` hard-code the five
  minerals; load them from `/taxonomy` instead. This is also better
  engineering, which evaluators reward.
- Submit the **Pilot Pack** (5 minerals): taxonomy, lexicons, labels and
  model for lithium, rare earths, graphite, cobalt and nickel.
- Deliver the **National Pack** (33 minerals) only under a licence: taxonomy,
  lexicons, alias tables, labelled data, weights and TRL calibration.
- Keep the **operations** with the team: nightly source maintenance (portals
  change their HTML; the IPO and Ministry adapters already break-check), new
  Indian sources, quarterly re-labelling and model refresh. A deployed site
  that nobody maintains goes stale within weeks, and this ongoing work is the
  real reason the ministry would come back to you.

### Layer 3: commercial

Offer deployment as one agreement: **licence + data subscription + annual
maintenance (AMC)**, with a **source-code escrow**. Escrow lets the
government have the code released if the team stops supporting it, which
removes their main objection to depending on a small team, without handing
over rights today.

## 4. What not to do

- **No kill switches, time bombs, hidden licence checks or obfuscation.**
  Government sites must pass STQC/CERT-In security audits, which inspect the
  source. Hidden behaviour fails the audit, can count as misrepresentation
  under §15, and can create legal liability.
- **Don't strip working features from the prototype you demonstrated.**
  Submit what you showed, with the knowledge pack limited to the five pilot
  minerals.
- **Don't include secrets or bulk data.** Exclude `.env`, `data/` (database
  dumps, `backup.tgz`, the IPO PDF cache) and `node_modules/`. `.gitignore`
  already excludes these, so build the archive with `git archive`, not by
  zipping the folder.

## 5. Legitimate deterrents

- **Fingerprint the data:** add a few unique, harmless canary entries (for
  example an alias or lexicon variant only your team uses) to the pilot
  taxonomy and alias tables. If they turn up in another system, you can show
  it was copied.
- **Keep training data and the full labelled set out of the submission;**
  include only what the evaluation needs.
- **Version everything** (taxonomy `version`, model artefact hash) so any
  deployment can be traced to the version you supplied.

## 6. Checklist before you hand over code

- [ ] Evaluation-only `LICENSE` and copyright headers (reviewed by your IPR cell)
- [ ] Archive built with `git archive`; `.env`, `data/` and the caches excluded
- [ ] Only the Pilot Pack (5 minerals) included; the National Pack withheld
- [ ] Canary entries added and recorded privately
- [ ] SHA-256 of the archive recorded and emailed
- [ ] Copyright registration filed
- [ ] Written question to the organisers on confidentiality of submissions

import React from "react";
import { useT } from "./i18n";

// Technology Readiness Level display. Estimates come from the API
// (backend/app/classify/trl.py) with the phrases they were based on.
export const TRL_LEVELS = [
  [1, "Basic principles observed", "A scientific idea or principle is reported."],
  [2, "Technology concept formulated", "A practical use is proposed, often through modelling or simulation."],
  [3, "Proof of concept in the laboratory", "First experiments show the idea can work."],
  [4, "Validated in the laboratory", "The method works reliably in laboratory experiments."],
  [5, "Validated at bench or relevant scale", "Tested at a larger bench scale or with real ore, brine or waste."],
  [6, "Pilot plant or prototype demonstrated", "A pilot plant or working prototype has been run."],
  [7, "Demonstrated in an operational setting", "Field trials at a mine, plant or real site."],
  [8, "Complete system qualified at industrial scale", "The full process runs at industrial scale."],
  [9, "Proven in commercial operation", "In regular commercial use."],
];
export const BAND_KEYS = ["research", "development", "deployment"];

export function TrlChip({ trl }) {
  const t = useT();
  if (!trl) return null;
  return (
    <span className={`trl-chip ${trl.band}`} title={`${t.trl.name}: ${trl.label}`}>
      TRL {trl.level}
      <span> · {t.trl[trl.band]}</span>
    </span>
  );
}

export function TrlDetail({ trl }) {
  const t = useT();
  if (!trl) return null;
  return (
    <section className="trl-detail" aria-labelledby="trl-heading">
      <h3 id="trl-heading">
        {t.trl.name}: TRL {trl.level} of 9
      </h3>
      <ol className="trl-scale" aria-label="Technology readiness scale, 1 to 9">
        {TRL_LEVELS.map(([level, label]) => (
          <li
            key={level}
            className={level === trl.level ? "current" : level < trl.level ? "passed" : ""}
            aria-current={level === trl.level ? "step" : undefined}
            title={`TRL ${level}: ${label}`}
          >
            {level}
          </li>
        ))}
      </ol>
      <p>
        <strong>{trl.label}.</strong> {TRL_LEVELS[trl.level - 1][2]} This places it in{" "}
        <strong>{t.trl[trl.band].toLowerCase()}</strong>.
      </p>
      <p className="muted">
        {trl.evidence?.length
          ? <>Based on the words: {trl.evidence.map((e) => `“${e}”`).join(", ")}. </>
          : <>The text does not say at what scale the work was done, so the usual level for this type of record is shown. </>}
        This is an automatic estimate ({trl.confidence} confidence); confirm it with the original source.
      </p>
    </section>
  );
}

export function ReadinessBars({ bands, total, onSelect }) {
  const t = useT();
  return (
    <div className="readiness-bars">
      {BAND_KEYS.map((key) => {
        const n = bands?.[key] || 0;
        const pct = total ? (n / total) * 100 : 0;
        return (
          <button key={key} className={`readiness-row ${key}`} onClick={() => onSelect?.(key)}>
            <span className="readiness-label">
              <strong>{t.trl[key]}</strong>
              <small>{t.trl[key + "Help"]}</small>
            </span>
            <span className="readiness-track" aria-hidden="true">
              <i style={{ width: `${Math.max(pct, n ? 0.8 : 0)}%` }} />
            </span>
            <span className="readiness-count">
              {n.toLocaleString("en-IN")} <small>({pct < 1 && n ? "<1" : Math.round(pct)}%)</small>
            </span>
          </button>
        );
      })}
    </div>
  );
}

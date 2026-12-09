import React from 'react';

const COLOR_MAP = {
  action: 'var(--action, #285cc4)',
  teal: 'var(--teal, #167d8d)',
  amber: 'var(--amber, #a76512)',
};

export default function AssistantCharts({ chart }) {
  if (!chart || !Array.isArray(chart.labels) || !chart.labels.length || !Array.isArray(chart.series) || !chart.series.length) {
    return null;
  }

  const { kind, title, subtitle, labels, series } = chart;

  if (kind === 'horizontal_bar') {
    const values = series[0].values || [];
    const maxVal = Math.max(1, ...values.map(v => Math.abs(Number(v) || 0)));
    const rowH = 26;
    const padTop = 8;
    const height = padTop + labels.length * rowH + 8;
    const fill = COLOR_MAP[series[0].color] || COLOR_MAP.teal;

    return (
      <figure className="assistant-chart" aria-label={title || 'Chart'}>
        <div className="assistant-chart-head">
          <strong>{title}</strong>
          {subtitle && <small>{subtitle}</small>}
        </div>
        <svg viewBox={`0 0 360 ${height}`} className="assistant-chart-svg" role="img" aria-label={title}>
          {labels.map((label, idx) => {
            const raw = Number(values[idx]) || 0;
            const barW = Math.max(4, Math.round((Math.abs(raw) / maxVal) * 150));
            const y = padTop + idx * rowH;
            const short = label.length > 22 ? `${label.slice(0, 21)}…` : label;
            return (
              <g key={idx} transform={`translate(0, ${y})`}>
                <text x="0" y="14" className="chart-label">{short}</text>
                <rect x="148" y="4" width={barW} height="13" rx="2" fill={fill} opacity="0.88" />
                <text x={154 + barW} y="15" className="chart-val">{raw}</text>
              </g>
            );
          })}
        </svg>
      </figure>
    );
  }

  if (kind === 'dual_line') {
    const w = 360;
    const h = 150;
    const padL = 28;
    const padR = 14;
    const padT = 14;
    const padB = 26;
    const allVals = series.flatMap(s => s.values || []).map(v => Number(v) || 0);
    const maxVal = Math.max(1, ...allVals);
    const n = labels.length;
    const stepX = n > 1 ? (w - padL - padR) / (n - 1) : 0;

    return (
      <figure className="assistant-chart" aria-label={title || 'Trend chart'}>
        <div className="assistant-chart-head">
          <strong>{title}</strong>
          {subtitle && <small>{subtitle}</small>}
          <div className="assistant-chart-legend">
            {series.map(s => (
              <span key={s.name} className="legend-item">
                <i style={{ background: COLOR_MAP[s.color] || COLOR_MAP.action }} />
                {s.name}
              </span>
            ))}
          </div>
        </div>
        <svg viewBox={`0 0 ${w} ${h}`} className="assistant-chart-svg" role="img" aria-label={title}>
          <line x1={padL} y1={h - padB} x2={w - padR} y2={h - padB} stroke="var(--line, #dce4ed)" />
          {series.map(s => {
            const stroke = COLOR_MAP[s.color] || COLOR_MAP.action;
            const pts = (s.values || []).map((v, idx) => {
              const x = padL + idx * stepX;
              const y = h - padB - ((Number(v) || 0) / maxVal) * (h - padT - padB);
              return `${x.toFixed(1)},${y.toFixed(1)}`;
            });
            return (
              <g key={s.name}>
                <polyline fill="none" stroke={stroke} strokeWidth="2.2" points={pts.join(' ')} />
                {(s.values || []).map((v, idx) => {
                  const x = padL + idx * stepX;
                  const y = h - padB - ((Number(v) || 0) / maxVal) * (h - padT - padB);
                  return <circle key={idx} cx={x} cy={y} r="3" fill={stroke} />;
                })}
              </g>
            );
          })}
          {labels.map((lbl, idx) => {
            if (n > 5 && idx % 2 === 1 && idx !== n - 1) return null;
            const x = padL + idx * stepX;
            const textLbl = lbl.length === 4 ? lbl : lbl.slice(2);
            return (
              <text key={idx} x={x} y={h - 6} textAnchor="middle" className="chart-label">
                {textLbl}
              </text>
            );
          })}
        </svg>
      </figure>
    );
  }

  // Default grouped vertical bar chart
  const w = 360;
  const h = 152;
  const padL = 22;
  const padR = 10;
  const padT = 14;
  const padB = 30;
  const allVals = series.flatMap(s => s.values || []).map(v => Number(v) || 0);
  const maxVal = Math.max(1, ...allVals);
  const n = labels.length;
  const groupW = (w - padL - padR) / Math.max(1, n);
  const barW = Math.min(18, Math.max(8, (groupW - 10) / Math.max(1, series.length)));

  return (
    <figure className="assistant-chart" aria-label={title || 'Bar chart'}>
      <div className="assistant-chart-head">
        <strong>{title}</strong>
        {subtitle && <small>{subtitle}</small>}
        {series.length > 1 && (
          <div className="assistant-chart-legend">
            {series.map(s => (
              <span key={s.name} className="legend-item">
                <i style={{ background: COLOR_MAP[s.color] || COLOR_MAP.action }} />
                {s.name}
              </span>
            ))}
          </div>
        )}
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} className="assistant-chart-svg" role="img" aria-label={title}>
        <line x1={padL} y1={h - padB} x2={w - padR} y2={h - padB} stroke="var(--line, #dce4ed)" />
        {labels.map((lbl, idx) => {
          const gx = padL + idx * groupW + (groupW - series.length * (barW + 2)) / 2;
          const short = lbl.length > 12 ? `${lbl.slice(0, 11)}…` : lbl;
          return (
            <g key={idx}>
              {series.map((s, sIdx) => {
                const v = Number((s.values || [])[idx]) || 0;
                const bh = Math.max(2, (v / maxVal) * (h - padT - padB));
                const bx = gx + sIdx * (barW + 2);
                const by = h - padB - bh;
                const fill = COLOR_MAP[s.color] || COLOR_MAP.action;
                return (
                  <g key={s.name}>
                    <rect x={bx} y={by} width={barW} height={bh} rx="2" fill={fill} opacity="0.9" />
                    <text x={bx + barW / 2} y={by - 3} textAnchor="middle" className="chart-val">{v}</text>
                  </g>
                );
              })}
              <text x={padL + idx * groupW + groupW / 2} y={h - 9} textAnchor="middle" className="chart-label">
                {short}
              </text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

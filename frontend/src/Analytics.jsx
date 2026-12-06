import React, {useEffect,useState} from 'react';
import {query} from './api';
import {useResource} from './hooks';

const minerals=[['LI','Lithium'],['REE','Rare earths'],['GRA','Graphite'],['CO','Cobalt'],['NI','Nickel']];
const stages=[['exploration','Exploration'],['mining','Mining'],['beneficiation','Beneficiation'],['extraction_refining','Extraction / refining'],['materials','Materials'],['recycling','Recycling']];
const name=(list,id)=>list.find(([key])=>key===id)?.[1]||id;
const n=v=>(v||0).toLocaleString('en-IN');
const monthName=m=>new Date(m+'-01T12:00:00').toLocaleDateString('en-IN',{month:'short',year:'numeric'});
const today=()=>new Date().toLocaleDateString('en-CA',{timeZone:'Asia/Kolkata'});
const filtersFrom=params=>({start:params.get('analysisStart')||'2025-01-01',end:params.get('analysisEnd')||today(),mineral:params.get('analysisMineral')||'',stage:params.get('analysisStage')||'',relevance:params.get('analysisUncertain')==='1'?'include_uncertain':'in_scope'});

function DataPanel({resource,label,children}){
 return <div aria-label={label} aria-busy={resource.loading}>
  {resource.error&&<p role="alert">{label} could not load. {resource.error.message} <button onClick={resource.retry}>Retry {label}</button></p>}
  {resource.loading&&!resource.data&&<p role="status">Loading {label}…</p>}
  {resource.data&&children(resource.data)}
 </div>;
}

function Filters({params,navigate}){
 const f=filtersFrom(params);const [draft,setDraft]=useState(f);
 useEffect(()=>setDraft(filtersFrom(params)),[params]);
 return <form className="card analytics-filters" onSubmit={e=>{e.preventDefault();navigate({analysisStart:draft.start,analysisEnd:draft.end,analysisMineral:draft.mineral,analysisStage:draft.stage,analysisUncertain:draft.relevance==='include_uncertain'?'1':null,cellMineral:null,cellStage:null,ePat:null,eRes:null});}}>
  <div className="filters">
   <label className="field"><span>From publication date</span><input type="date" value={draft.start} max={draft.end} required onChange={e=>setDraft({...draft,start:e.target.value})}/></label>
   <label className="field"><span>To publication date</span><input type="date" value={draft.end} min={draft.start} max={today()} required onChange={e=>setDraft({...draft,end:e.target.value})}/></label>
   <label className="field"><span>Analysis mineral</span><select value={draft.mineral} onChange={e=>setDraft({...draft,mineral:e.target.value})}><option value="">All minerals</option>{minerals.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   <label className="field"><span>Analysis stage</span><select value={draft.stage} onChange={e=>setDraft({...draft,stage:e.target.value})}><option value="">All stages</option>{stages.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   <button className="primary">Apply analysis filters</button>
  </div>
  <label className="uncertain-toggle"><input type="checkbox" checked={draft.relevance==='include_uncertain'} onChange={e=>setDraft({...draft,relevance:e.target.checked?'include_uncertain':'in_scope'})}/>Include uncertain classifications</label>
  <p className="footnote">Counts use publication dates and records classified in scope. Uncertain records are included only when selected. Undated projects remain contextual evidence.</p>
 </form>;
}

export function ClassifierNotice({classifier}){
 if(!classifier)return null;
 return <div className="notice"><strong>{classifier.status==='provisional'?'Provisional AI classifier':classifier.version?'AI classifier':'Keyword baseline'}</strong>
  {classifier.status==='provisional'&&<p>Activated by an explicit exception. The saved quality checks remain unmet; independent expert validation is pending. Rollback is available.</p>}
  {classifier.deployment?.reason&&<details><summary>Activation exception and measured limits</summary><p>{classifier.deployment.reason}</p><p>Unmet checks: {classifier.deployment.failed_checks.join(', ').replaceAll('_',' ')}.</p></details>}
 </div>;
}

function CoverageNotes({data}){
 return <div className="analysis-notes">
  <p>{data.coverage_note}</p>
  <p>Comparable months: <strong>{data.effective_months.length?data.effective_months.map(monthName).join(', '):'None available'}</strong></p>
  <details><summary>Excluded months and records</summary>
   <ul>{data.excluded_months.map(m=><li key={m.month}>{monthName(m.month)}: {m.reason}</li>)}</ul>
   <p>{Object.entries(data.excluded_records).map(([k,v])=>`${k.replaceAll('_',' ')}: ${n(v)}`).join(' · ')||'No exclusions in this selection.'}</p>
  </details>
  <p className="footnote">{data.interpretation} · Revision {data.revision}</p>
 </div>;
}

function trendTarget(row,kind,f){
 const last=new Date(Number(row.month.slice(0,4)),Number(row.month.slice(5)),0).getDate();
 const from=row.month+'-01',to=row.month+'-'+last;
 return {page:'search',q:null,org:null,offset:null,record:null,mineral:f.mineral,stage:f.stage,kind,relevance:f.relevance,publication_from:from<f.start?f.start:from,publication_to:to>f.end?f.end:to,publication_months:null,classified_only:null};
}

function Timeline({data,navigate}){
 const rows=data.series,f=data.filters;const scope={...f,...data.requested_period};
 const width=1000,height=280,left=42,right=22,top=20,bottom=38;
 const max=Math.max(1,...rows.flatMap(r=>[r.patents,r.research]));
 const x=i=>left+(width-left-right)*(rows.length===1?.5:i/(rows.length-1));
 const y=v=>height-bottom-(height-top-bottom)*v/max;
 return <>
  <div className="chart-key"><span className="patent-key">Patents</span><span className="research-key">Research publications</span><span>Shaded: research retrieval partial or unknown</span></div>
  {!rows.some(r=>r.patents||r.research)&&<p>No dated, in-scope observations match these filters. Check the excluded-record counts or include uncertain classifications.</p>}
  <svg className="trend-chart" viewBox={`0 0 ${width} ${height}`} role="group" aria-labelledby="trend-chart-title trend-chart-description">
   <title id="trend-chart-title">Monthly indexed patent and research publication activity</title><desc id="trend-chart-description">Observed counts by publication month. Shading marks incomplete or unknown research retrieval. The table below provides the values and evidence links.</desc>
   {[0,.5,1].map(t=><g key={t}><line x1={left} x2={width-right} y1={y(max*t)} y2={y(max*t)} stroke="#dce4ed"/><text x={left-8} y={y(max*t)+4} textAnchor="end">{Math.round(max*t)}</text></g>)}
   {rows.map((r,i)=>r.research_coverage.status!=='complete'&&<rect key={r.month} x={x(i)-8} y={top} width="16" height={height-bottom-top} fill="#a76512" opacity=".09"/>)}
   {['patents','research'].map((kind,k)=><g key={kind}>
    <polyline points={rows.map((r,i)=>`${x(i)},${y(r[kind])}`).join(' ')} fill="none" stroke={k?'#167d8d':'#285cc4'} strokeWidth="2.5" strokeDasharray={k?'6 4':undefined}/>
    {rows.map((r,i)=><a key={r.month} href={query('/',trendTarget(r,k?'publication':'patent',scope))} aria-label={`View ${kind} for ${monthName(r.month)}`} onClick={e=>{e.preventDefault();navigate(trendTarget(r,k?'publication':'patent',scope));}}><circle cx={x(i)} cy={y(r[kind])} r="5" fill={k&&r.research_coverage.status!=='complete'?'white':k?'#167d8d':'#285cc4'} stroke={k?'#167d8d':'#285cc4'}><title>{monthName(r.month)}: {r[kind]} {kind}</title></circle></a>)}
   </g>)}
   {rows.map((r,i)=>(i===0||i===rows.length-1||i%3===0)&&<text key={r.month} x={x(i)} y={height-10} textAnchor="middle">{monthName(r.month)}</text>)}
  </svg>
  <div className="table-scroll"><table className="analysis-table"><caption>Monthly observations and retrieval coverage</caption><thead><tr><th>Month</th><th>Patents</th><th>Research publications</th><th>Research retrieval</th><th>Patent coverage</th></tr></thead><tbody>{rows.map(r=><tr key={r.month}><th>{monthName(r.month)}</th><td><button className="text-button" onClick={()=>navigate(trendTarget(r,'patent',scope))}>{n(r.patents)}</button></td><td><button className="text-button" onClick={()=>navigate(trendTarget(r,'publication',scope))}>{n(r.research)}</button></td><td><span className={`period-badge ${r.research_coverage.status}`}>{r.research_coverage.status}</span></td><td>{r.patent_coverage}</td></tr>)}</tbody></table></div>
 </>;
}

export function Trends({params,navigate,revision}){
 const f=filtersFrom(params),path=query('/analytics/trends',f);
 const trend=useResource(path,revision),growth=useResource(path,revision);
 return <>
  <div className="page-head"><div><p className="eyebrow">PUBLICATION ACTIVITY</p><h1>Follow the evidence over time.</h1><p className="lede">Compare indexed patents and Indian-affiliated research by publication month. Retrieval progress is shown alongside activity.</p></div></div>
  <Filters params={params} navigate={navigate}/>
  <section className="card"><h2>Patent and research timeline</h2><DataPanel resource={trend} label="publication timeline">{d=><><ClassifierNotice classifier={d.classifier}/><Timeline data={d} navigate={navigate}/><CoverageNotes data={d}/></>}</DataPanel></section>
  <section className="card"><h2>Change in indexed activity</h2><DataPanel resource={growth} label="activity change">{d=>d.growth.available?<><p>{d.growth.previous_months.map(monthName).join(', ')} compared with {d.growth.recent_months.map(monthName).join(', ')}.</p><div className="two-columns">{['patents','research'].map(k=><div key={k}><h3>{k==='patents'?'Patents':'Research publications'}</h3><p>{n(d.growth[k].previous)} → {n(d.growth[k].recent)} · {d.growth[k].change>=0?'+':''}{d.growth[k].change} records{d.growth[k].percent_change!==null?` (${d.growth[k].percent_change.toFixed(1)}%)`:'; no percentage for a zero starting count'}</p></div>)}</div></>:<p>{d.growth.reason}</p>}</DataPanel></section>
 </>;
}

function EvidencePanel({kind,params,navigate,revision,filters}){
 const key=kind==='patent'?'ePat':'eRes',offset=Math.max(0,Number(params.get(key))||0);
 const resource=useResource(filters?query('/search',{...filters,kind,q:'',offset,limit:5}):null,revision);
 const title=kind==='patent'?'Supporting patents':'Supporting research publications';
 return <section aria-label={title}><h3>{title}</h3><DataPanel resource={resource} label={title.toLowerCase()}>{d=><>
  <p>{n(d.count)} matching records</p>
  {d.results.length?<ul className="evidence-list">{d.results.map(r=><li key={r.id} data-record-id={r.id}><button className="text-button" onClick={()=>navigate({record:r.id})}>{r.title||r.id}</button><small>{r.publication_date||'Publication date missing'} · {r.applicants?.join('; ')||'Organisation not supplied'}</small></li>)}</ul>:<p>No observed records in this cell.</p>}
  <div className="inline-form"><button disabled={!offset} onClick={()=>navigate({[key]:Math.max(0,offset-5)})}>Previous {kind==='patent'?'patents':'publications'}</button><span>{d.count?`${offset+1}–${Math.min(offset+5,d.count)} of ${d.count}`:'0 records'}</span><button disabled={offset+5>=d.count} onClick={()=>navigate({[key]:offset+5})}>Next {kind==='patent'?'patents':'publications'}</button></div>
  <button className="text-button" onClick={()=>navigate({page:'search',...filters,kind,q:null,org:null,offset:null,record:null})}>Open all {kind==='patent'?'patents':'publications'} in Search →</button>
 </>}</DataPanel></section>;
}

export function GapAnalysis({params,navigate,revision}){
 const f=filtersFrom(params),matrix=useResource(query('/gaps/candidates',{...f,limit:1}),revision),shortlist=useResource(query('/gaps/candidates',{...f,limit:10}),revision);
 const select=(m,s)=>navigate({cellMineral:m,cellStage:s,ePat:null,eRes:null});
 const m=params.get('cellMineral'),s=params.get('cellStage'),data=matrix.data||shortlist.data;
 const evidence=data?.effective_months.length&&m&&s?{mineral:m,stage:s,relevance:f.relevance,publication_from:f.start,publication_to:f.end,publication_months:data.effective_months.join(','),classified_only:true}:null;
 return <>
  <div className="page-head"><div><p className="eyebrow">RESEARCH PLANNING</p><h1>Areas for investigation.</h1><p className="lede">Find differences in classified research and patent activity, then inspect the records behind each signal.</p></div></div>
  <Filters params={params} navigate={navigate}/>
  <section className="card"><h2>Comparable activity matrix</h2><DataPanel resource={matrix} label="comparable matrix">{d=><>
   <ClassifierNotice classifier={d.classifier}/><p>Each cell shows patents / research publications in the effective months. Empty cells mean no observed activity.</p>
   <div className="table-scroll"><table className="analysis-table comparison-matrix"><caption>Minerals and value-chain stages in completed research periods</caption><thead><tr><th>Mineral</th>{stages.map(([id,label])=><th key={id}>{label}</th>)}</tr></thead><tbody>{minerals.map(([id,label])=><tr key={id}><th>{label}</th>{stages.map(([sid])=>{const c=d.cells.find(c=>c.mineral===id&&c.stage===sid);return <td key={sid}><button disabled={!d.effective_months.length} aria-pressed={m===id&&s===sid} aria-label={`${label}, ${name(stages,sid)}: ${c.patents} patents, ${c.research} research publications`} onClick={()=>select(id,sid)}><strong>{n(c.patents)} / {n(c.research)}</strong>{c.empty&&<small>No observed activity</small>}</button></td>;})}</tr>)}</tbody></table></div>
   <CoverageNotes data={d}/>
  </>}</DataPanel></section>
  <section className="card"><h2>Evidence-backed shortlist</h2><DataPanel resource={shortlist} label="investigation shortlist">{d=><>
   <p>{d.denominator_note}</p><p>Comparison corpus: {n(d.totals.patents)} patents and {n(d.totals.research)} research publications. Screening requires five research records per cell and 20 records in each corpus.</p>
   {d.candidates.length?<ol className="investigation-list">{d.candidates.map(c=><li key={c.mineral+c.stage}><div className="section-heading"><h3>{name(minerals,c.mineral)} · {name(stages,c.stage)}</h3><span className="share-difference">+{c.difference_pp.toFixed(1)} percentage points</span></div><p>{n(c.research)} research publications ({(100*c.research_share).toFixed(1)}% of research) / {n(c.patents)} patents ({(100*c.patent_share).toFixed(1)}% of patents)</p><p className="muted">Observed organisations: {c.organisations.map(([o])=>o).join('; ')||'Not supplied'}</p><details><summary>Preview supporting records</summary>{[['research','Research publications'],['patents','Patents']].map(([key,label])=><div key={key}><h4>{label}</h4><ul>{c.evidence[key].map(r=><li key={r.id}><button className="text-button" onClick={()=>navigate({record:r.id})}>{r.title}</button>{r.source_url&&<> · <a href={r.source_url} target="_blank" rel="noreferrer">Source</a></>}</li>)}</ul></div>)}</details><button onClick={()=>select(c.mineral,c.stage)}>Inspect evidence: {name(minerals,c.mineral)} · {name(stages,c.stage)}</button></li>)}</ol>:<p>{d.reason}</p>}
   <p className="notice">These signals guide further investigation. They do not establish a validated opportunity, technology transfer, commercial viability or freedom to operate.</p>
  </>}</DataPanel></section>
  {evidence&&<section className="card" aria-label="Selected cell evidence"><h2>{name(minerals,m)} · {name(stages,s)} evidence</h2><p>Effective months: {data.effective_months.map(monthName).join(', ')}. Links below use the same dates and relevance selection as the matrix.</p><div className="two-columns"><EvidencePanel kind="patent" params={params} navigate={navigate} revision={revision} filters={evidence}/><EvidencePanel kind="publication" params={params} navigate={navigate} revision={revision} filters={evidence}/></div></section>}
 </>;
}

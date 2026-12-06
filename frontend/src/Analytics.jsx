import React, {useEffect,useRef,useState} from 'react';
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
  {resource.error&&<p role="alert">{label[0].toUpperCase()+label.slice(1)} could not load. {resource.error.message} <button onClick={resource.retry}>Retry {label}</button></p>}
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

// ---------------------------------------------------------------------------
// Gaps & opportunities. Written for readers without a technical background:
// the answer comes first, every number is said in words, and evidence opens
// next to whatever was clicked. The ranking itself is the backend's
// (research share minus patent share, with its screening minimums); this page
// only presents it.

const SMALL_WORDS=new Set(['of','and','for','the','in','at','on','de']);
const ACRONYMS=new Set(['iit','nit','iiit','iisc','iiser','csir','srm','sr','vit','barc','drdo','isro','bhu','amu','kiit']);
// Some sources give organisation names in lower case; show them as names.
export const displayName=s=>!s||s!==s.toLowerCase()?s:s.replace(/[a-z]+/g,(w,i)=>ACRONYMS.has(w)?w.toUpperCase():i&&SMALL_WORDS.has(w)?w:w[0].toUpperCase()+w.slice(1));
// Whole percentages, with one decimal below 10% so small shares never read as 0%.
const pct=v=>{const p=100*v;if(p>0&&p<0.1)return '<0.1';return p>=10||p===0?String(Math.round(p)):p.toFixed(1).replace(/\.0$/,'');};
const longDate=d=>new Date(d+'T12:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'});
const cellKey=(m,s)=>m+'|'+s;

const STATUS={
 research:{label:'Research ahead',long:'Research ahead of patents: possible opportunity'},
 patents:{label:'Patents ahead',long:'Patents ahead of research'},
 few:{label:'Too few records',long:'Too few records to compare'},
 none:{label:'Nothing found',long:'No records found'},
};

function cellStatus(c,candidates,minimum,screened){
 if(c.empty)return 'none';
 if(candidates.has(cellKey(c.mineral,c.stage)))return 'research';
 if(screened&&c.difference_pp<0&&c.patents>=minimum)return 'patents';
 return 'few';
}

function monthsText(months){
 if(!months.length)return 'no months';
 if(months.length===1)return monthName(months[0]);
 return `${monthName(months[0])} to ${monthName(months[months.length-1])}`;
}

function jumpTo(id){
 const el=document.getElementById(id);if(!el)return;
 el.scrollIntoView({behavior:'smooth',block:'start'});
 const heading=el.querySelector('h2');if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
}

function ShareBars({c}){
 return <div className="share-bars" aria-hidden="true">
  <span>Research papers</span><span className="share-track"><i className="research" style={{width:`${Math.max(1,100*c.research_share)}%`}}/></span><b>{pct(c.research_share)}%</b>
  <span>Patents</span><span className="share-track"><i className="patents" style={{width:`${Math.max(1,100*c.patent_share)}%`}}/></span><b>{pct(c.patent_share)}%</b>
 </div>;
}

function CellEvidence({mineral,stage,data,f,params,navigate,revision,onClose,focus}){
 const ref=useRef(null);
 useEffect(()=>{if(focus.current&&ref.current){focus.current=false;ref.current.scrollIntoView({behavior:'smooth',block:'nearest'});ref.current.querySelector('h3')?.focus({preventScroll:true});}},[mineral,stage]);
 if(!data.effective_months.length)return null;
 const filters={mineral,stage,relevance:f.relevance,publication_from:f.start,publication_to:f.end,publication_months:data.effective_months.join(','),classified_only:true};
 return <section ref={ref} className="gap-evidence" aria-label="Selected cell evidence">
  <div className="section-heading"><h3 tabIndex={-1}>Papers and patents: {name(minerals,mineral)} · {name(stages,stage)}</h3><button onClick={onClose}>Close</button></div>
  <p className="muted">Published {monthsText(data.effective_months)}. Open any title to read its summary.</p>
  <div className="two-columns">
   <EvidencePanel kind="publication" params={params} navigate={navigate} revision={revision} filters={filters}/>
   <EvidencePanel kind="patent" params={params} navigate={navigate} revision={revision} filters={filters}/>
  </div>
 </section>;
}

function OpportunityCard({c,rank,selected,onSelect,evidence}){
 const orgs=c.organisations.map(([o])=>displayName(o));
 return <li className="opportunity">
  <div className="opportunity-head">
   <span className="opportunity-rank" aria-hidden="true">{rank}</span>
   <h3>{name(minerals,c.mineral)} · {name(stages,c.stage)}</h3>
   <span className="gap-tag research">Research ahead</span>
  </div>
  <p className="opportunity-summary"><strong>{pct(c.research_share)}%</strong> of all research papers are on this topic, but only <strong>{pct(c.patent_share)}%</strong> of all patents.
   That is {n(c.research)} research papers against {n(c.patents)} patents.</p>
  <ShareBars c={c}/>
  {orgs.length>0&&<p className="muted">Most active: {orgs.slice(0,3).join(', ')}{orgs.length>3?` and ${orgs.length-3} more`:''}.</p>}
  <button className={selected?'':'primary'} aria-expanded={selected} aria-label={`${selected?'Hide':'See'} the papers and patents for ${name(minerals,c.mineral)} · ${name(stages,c.stage)}`} onClick={onSelect}>{selected?'Hide the papers and patents':'See the papers and patents'}</button>
  {selected&&evidence}
 </li>;
}

function SelectionBar({params,navigate,data}){
 const f=filtersFrom(params);
 const parts=[`${longDate(f.start)} to ${longDate(f.end)}`,f.mineral?name(minerals,f.mineral):'All minerals',f.stage?name(stages,f.stage):'All stages'];
 if(f.relevance==='include_uncertain')parts.push('including uncertain topics');
 return <div className="card gap-selection">
  <p><strong>Showing:</strong> {parts.join(' · ')}</p>
  {data&&<p className="muted">Comparisons use the {data.effective_months.length} {data.effective_months.length===1?'month':'months'} with complete research collection: {monthsText(data.effective_months)}.</p>}
  <details><summary>Change dates, mineral or stage</summary><Filters params={params} navigate={navigate}/></details>
 </div>;
}

function HowWorkedOut({d}){
 return <details className="how-worked-out"><summary>How these results are worked out</summary>
  <p>For each mineral and stage, we compare two shares: the share of all research papers on that topic, and the share of all patents on it. Where research has a clearly larger share, India's research may be ahead of its patents. That can point to technology worth developing further.</p>
  <p>A topic is listed only if it has at least {d.screening?.minimum_research_in_cell??5} research papers, and only if there are at least {d.screening?.minimum_records_per_corpus??20} papers and {d.screening?.minimum_records_per_corpus??20} patents overall. This period has {n(d.totals.research)} research papers and {n(d.totals.patents)} patents. One record can cover more than one topic.</p>
  <p>These results help decide what to look at more closely. They do not show that a technology works, can be sold, or is free to use.</p>
  <ClassifierNotice classifier={d.classifier}/>
  <CoverageNotes data={d}/>
 </details>;
}

export function GapAnalysis({params,navigate,revision,children}){
 const f=filtersFrom(params);
 const resource=useResource(query('/gaps/candidates',{...f,limit:30}),revision);
 const [showAll,setShowAll]=useState(false);
 const focus=useRef(false);
 const m=params.get('cellMineral'),s=params.get('cellStage');
 const select=(mineral,stage)=>{const same=m===mineral&&s===stage;focus.current=!same;navigate({cellMineral:same?null:mineral,cellStage:same?null:stage,ePat:null,eRes:null});};
 const close=()=>navigate({cellMineral:null,cellStage:null,ePat:null,eRes:null});
 const d=resource.data;
 // Arriving from an organisation profile: once the content above has loaded
 // (so the position is final), go straight to the partner section.
 const org=params.get('relatedOrg'),scrolledFor=useRef('');
 useEffect(()=>{if(d&&org&&scrolledFor.current!==org){scrolledFor.current=org;jumpTo('gap-partners');}},[d,org]);
 const evidence=d&&m&&s&&<CellEvidence key={cellKey(m,s)} mineral={m} stage={s} data={d} f={f} params={params} navigate={navigate} revision={revision} onClose={close} focus={focus}/>;
 const candidates=d?.candidates||[];
 const shown=showAll?candidates:candidates.slice(0,3);
 const inCard=shown.some(c=>c.mineral===m&&c.stage===s);
 const candidateKeys=new Set(candidates.map(c=>cellKey(c.mineral,c.stage)));
 const minimum=d?.screening?.minimum_research_in_cell??5;
 const screened=Boolean(d&&!d.reason);
 return <>
  <div className="page-head"><div><p className="eyebrow">GAPS &amp; OPPORTUNITIES</p><h1>Where is India's research ahead of its patents?</h1>
   <p className="lede">When many research papers but few patents cover a topic, there may be technology ready to be developed further. This page compares the two for each mineral and each stage from mining to recycling.</p></div></div>
  <nav className="page-toc" aria-label="On this page"><strong>On this page:</strong>
   {[['gap-top','1. Top opportunities'],['gap-map','2. Map of all minerals and stages'],['gap-partners','3. Find possible partners']].map(([id,label])=><a key={id} href={'#'+id} onClick={e=>{e.preventDefault();jumpTo(id);}}>{label}</a>)}
  </nav>
  <SelectionBar params={params} navigate={navigate} data={d}/>
  <p className="notice gap-caution"><strong>Early findings.</strong> Topics are assigned automatically and have not yet been checked by experts. Use these results to choose what to examine, not as final conclusions.</p>
  <DataPanel resource={resource} label="the comparison">{d=><>
   <section className="card" id="gap-top" aria-labelledby="gap-top-h">
    <h2 id="gap-top-h">1. Top opportunities</h2>
    {candidates.length?<>
     <p className="muted">Topics where research is most ahead of patents, largest gap first.</p>
     <ol className="opportunity-list">{shown.map((c,i)=><OpportunityCard key={cellKey(c.mineral,c.stage)} c={c} rank={i+1} selected={m===c.mineral&&s===c.stage} onSelect={()=>select(c.mineral,c.stage)} evidence={evidence}/>)}</ol>
     {candidates.length>3&&<button className="text-button" aria-expanded={showAll} onClick={()=>setShowAll(!showAll)}>{showAll?'Show only the top 3':`Show all ${candidates.length} opportunities`}</button>}
    </>:<p>{d.reason||'No topic has research clearly ahead of patents for this selection. Try a longer period or all minerals.'}</p>}
    <HowWorkedOut d={d}/>
   </section>
   <section className="card" id="gap-map" aria-labelledby="gap-map-h">
    <h2 id="gap-map-h">2. Map of all minerals and stages</h2>
    <p className="muted">Each box is one mineral at one stage. Select a box to see its records.</p>
    {d.totals.research>0&&d.totals.patents>0&&<p className="gap-why-share">There are {n(d.totals.research)} research papers and {n(d.totals.patents)} patents in this period, so the boxes compare <strong>percentages</strong>, not raw counts. A box is “research ahead” when its share of all papers is larger than its share of all patents.</p>}
    <ul className="gap-legend" aria-label="What the colours mean">{Object.entries(STATUS).map(([k,v])=><li key={k}><span className={`gap-swatch ${k}`} aria-hidden="true"/>{v.long}</li>)}</ul>
    <p className="scroll-hint muted">Scroll sideways to see every stage.</p>
    <div className="table-scroll"><table className="analysis-table comparison-matrix"><caption>Research papers and patents by mineral and stage</caption>
     <thead><tr><th scope="col">Mineral</th>{stages.map(([id,label])=><th scope="col" key={id}>{label}</th>)}</tr></thead>
     <tbody>{minerals.map(([id,label])=><tr key={id}><th scope="row">{label}</th>{stages.map(([sid])=>{const c=d.cells.find(c=>c.mineral===id&&c.stage===sid);const st=cellStatus(c,candidateKeys,minimum,screened);
      return <td key={sid}><button className={`gap-cell ${st}`} disabled={!d.effective_months.length} aria-pressed={m===id&&s===sid} aria-label={`${label}, ${name(stages,sid)}: ${STATUS[st].long}. ${c.research} research papers (${pct(c.research_share)}% of all papers), ${c.patents} patents (${pct(c.patent_share)}% of all patents)`} onClick={()=>select(id,sid)}>
       <span className="gap-cell-status">{STATUS[st].label}</span><span>Papers: <b>{n(c.research)}</b>{c.empty?'':` (${pct(c.research_share)}%)`}</span><span>Patents: <b>{n(c.patents)}</b>{c.empty?'':` (${pct(c.patent_share)}%)`}</span></button></td>;})}</tr>)}</tbody></table></div>
    {!inCard&&evidence}
   </section>
  </>}</DataPanel>
  {children}
 </>;
}

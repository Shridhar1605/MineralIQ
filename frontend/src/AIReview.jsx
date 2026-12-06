import React, { useEffect, useState } from 'react';
import { useResource } from './hooks';
import { query } from './api';
import {ClassifierNotice} from './Analytics';

export default function AIReview({revision}) {
  const [tick,setTick]=useState(0);
  const [kind,setKind]=useState('classification');
  const [split,setSplit]=useState('evaluation');
  const [offset,setOffset]=useState(0);
  useEffect(()=>{const timer=setInterval(()=>setTick(v=>v+1),30000);return()=>clearInterval(timer);},[]);
  const status=useResource('/quality/ai/status',`${revision}:${tick}`);
  const reviews=useResource(query('/quality/ai/reviews',{kind,split,offset,limit:10}),`${revision}:${tick}`);
  const change=(setter,value)=>{setter(value);setOffset(0);};
  const s=status.data;
  return <section className="card" aria-labelledby="ai-review-title">
    <h2 id="ai-review-title">AI assessment</h2>
    <p className="notice">AI-generated assessments help evaluate and train the classifier. Independent human validation remains separate and pending.</p>
    {status.error&&<p role="alert">{status.error.message} <button onClick={status.retry}>Retry AI status</button></p>}
    {status.loading&&!s&&<p role="status">Loading AI assessment…</p>}
    {s&&!s.run&&<p>No AI review batch has been prepared.</p>}
    {s?.run&&<>
      <p>{s.model} · {s.effort} effort · rubric {s.rubric_version}</p>
      <div className="stats">{s.counts.map(row=><div className="stat" key={row.kind+row.split}>
        <p>{row.kind} · {row.split}</p><strong>{row.reviewed}/{row.total}</strong>
        <span>{row.uncertain} uncertain or disputed · {row.total-row.reviewed} pending</span>
      </div>)}</div>
      <p>{s.consistency_checks} repeated model consistency checks; {s.consistency_disagreements || 0} disagreements excluded from decisive labels. These do not count as independent human reviews.</p>
      <p>Active classifier: <strong>{s.active_classifier||'Keyword baseline'}</strong></p>
      <ClassifierNotice classifier={s.active_deployment}/>
      {s.classifier&&<details><summary>Classifier comparison and activation checks</summary>
        <p>{s.classifier.report.origin}</p>
        <p>{s.classifier.report.candidate.reviewed} of {s.classifier.report.evaluation_records} reserved records have decisive reference labels. Training: {s.classifier.report.training_records}; development: {s.classifier.report.development_records}. Mean inference: {(s.classifier.report.seconds_per_record*1000).toFixed(1)} ms per record.</p>
        <p>{s.classifier.report.eligible?'Candidate passed the activation checks.':'Candidate did not pass all activation checks; inspect the reasons below.'}</p>
        <ul>{Object.entries(s.classifier.report.checks).map(([name,pass])=><li key={name}>{name.replaceAll('_',' ')}: {pass?'passed':'not met'}</li>)}</ul>
        <table><caption>AI-reference agreement on the reserved sample</caption><thead><tr><th>Measure</th><th>Keyword baseline</th><th>Trained candidate</th></tr></thead>
          <tbody>{['mineral','stage'].map(type=><tr key={type}><th>{type} macro-F1</th><td>{s.classifier.report.baseline[type].weighted_macro_f1.toFixed(3)}</td><td>{s.classifier.report.candidate[type].weighted_macro_f1.toFixed(3)}</td></tr>)}</tbody></table>
      </details>}
      <div className="inline-form"><label className="field"><span>AI review category</span><select value={kind} onChange={e=>{change(setKind,e.target.value);setSplit(e.target.value==='classification'?'evaluation':'challenge');}}>
        <option value="classification">Classification</option><option value="organisation">Organisation identity</option><option value="link">Relationship evidence</option>
      </select></label>
      {kind==='classification'&&<label className="field"><span>Dataset purpose</span><select value={split} onChange={e=>change(setSplit,e.target.value)}><option value="evaluation">Reserved evaluation</option><option value="train">Training</option><option value="development">Development</option></select></label>}
      <button onClick={()=>setTick(v=>v+1)}>Refresh AI assessments</button></div>
      {reviews.error&&<p role="alert">{reviews.error.message} <button onClick={reviews.retry}>Retry assessments</button></p>}
      {reviews.data?.results.map(task=><article className="result" key={task.id}>
        <h3>{task.input.title||task.input.name||`${task.input.from_title} → ${task.input.to_title}`}</h3>
        {task.consistency_conflict&&<p className="notice">The two AI passes disagree. This case is excluded from decisive training and evaluation labels.</p>}
        {task.assessments.length?task.assessments.map((a,index)=><div key={index}>
          <p className="badge">AI {a.assessment.decision==='insufficient_evidence'?'insufficient evidence':'reviewed'} · {a.pass}</p>
          <p>{a.assessment.rationale}</p>
          {task.kind==='classification'&&<p>Relevance: {a.assessment.labels.relevant===null?'uncertain':a.assessment.labels.relevant?'in scope':'out of scope'} · Minerals: {a.assessment.labels.mineral_ids.join(', ')||'none established'} · Stages: {a.assessment.labels.stage_ids.join(', ')||'none established'}</p>}
          {task.kind==='organisation'&&<p>Canonical identity: {a.assessment.labels.canonical||'unresolved'}</p>}
          {task.kind==='link'&&<p>Relationship support: {a.assessment.decision==='insufficient_evidence'?'uncertain':a.assessment.labels.supported?'supported':'not supported'}</p>}
          <details><summary>Assessment evidence</summary>{a.assessment.evidence.map((item,n)=><p key={n}>{item.quote?`“${item.quote}” (${item.field})`: <><a href={item.url} target="_blank" rel="noreferrer">Inspected source</a> — {item.note}</>}</p>)}</details>
        </div>):<p>AI assessment pending.</p>}
      </article>)}
      <div className="inline-form"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-10))}>Previous assessments</button><span>{reviews.data?.count?`${offset+1}–${Math.min(offset+10,reviews.data.count)} of ${reviews.data.count}`:'No assessments'}</span><button disabled={!reviews.data||offset+10>=reviews.data.count} onClick={()=>setOffset(offset+10)}>Next assessments</button></div>
    </>}
  </section>;
}

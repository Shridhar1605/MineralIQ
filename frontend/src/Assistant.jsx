import React, { useEffect, useRef, useState } from 'react';
import { contextFromPage } from './assistantLogic';
import './assistant.css';
const BASE = import.meta.env?.VITE_API_BASE || '';
const EXAMPLES = ['Find lithium recycling patents', 'Show graphite publication trends', 'Which areas are shortlisted as gaps?'];
export default function Assistant({ params, navigate }) {
  const [open, setOpen] = useState(false), [question, setQuestion] = useState(''), [operation, setOperation] = useState('auto');
  const [messages, setMessages] = useState([]), [busy, setBusy] = useState(false), [error, setError] = useState(''), [last, setLast] = useState('');
  const abort = useRef(null), focus = useRef(null), launcher = useRef(null);
  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => { if (!open) return; focus.current?.focus(); const key = e => { if (e.key === 'Escape') { setOpen(false); launcher.current?.focus(); } }; document.addEventListener('keydown', key); return () => document.removeEventListener('keydown', key); }, [open]);
  const close = () => { setOpen(false); launcher.current?.focus(); };
  const stop = () => { abort.current?.abort(); setBusy(false); };
  const submit = async (input = question) => {
    const text = input.trim(); if (!text || busy) return;
    setQuestion(''); setLast(text); setError(''); setBusy(true);
    const id = `${Date.now()}-${Math.random()}`;
    setMessages(old => [...old, { role: 'user', text }, { role: 'assistant', id, text: 'Retrieving evidence…' }]);
    const controller = new AbortController(); abort.current = controller;
    const context = { ...contextFromPage(params), ...(operation !== 'auto' ? { operation } : {}) };
    try {
      const response = await fetch(BASE + '/assistant/answer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: text, context }), signal: controller.signal });
      if (!response.ok || !response.body) throw new Error('Could not retrieve evidence. Please retry.');
      const reader = response.body.getReader(), decoder = new TextDecoder(); let pending = '';
      const event = line => { const value = JSON.parse(line);
        if (value.type === 'evidence') setMessages(old => old.map(m => m.id === id ? { ...m, text: 'Review the evidence below.', data: value.data } : m));
        else if (value.type === 'answer') setMessages(old => old.map(m => m.id === id ? { ...m, text: value.text, model: value.model } : m));
        else if (value.type === 'unavailable') setError(value.message);
      };
      while (true) { const { value, done } = await reader.read(); pending += decoder.decode(value || new Uint8Array(), { stream: !done }); const lines = pending.split('\n'); pending = lines.pop(); lines.filter(Boolean).forEach(event); if (done) { if (pending.trim()) event(pending); break; } }
    } catch (err) { if (!controller.signal.aborted) setError(err.message || 'Unable to answer. Please retry.'); }
    finally { if (abort.current === controller) { abort.current = null; setBusy(false); } }
  };
  return <><button ref={launcher} className="assistant-launch" onClick={() => setOpen(true)} aria-expanded={open} aria-controls="assistant-panel">✦ <span>Ask MineralIQ</span></button>
    {open && <section id="assistant-panel" className="assistant-panel" aria-label="Ask MineralIQ">
      <header className="assistant-header"><div><span className="assistant-eyebrow">RESEARCH ASSISTANT</span><h2>Ask MineralIQ</h2></div><button ref={focus} className="assistant-close" aria-label="Close assistant" onClick={close}>×</button></header>
      <div className="assistant-meta"><strong>Evidence-backed answers</strong><span>Answers are generated on the MineralIQ server. Review the linked sources.</span></div>
      <div className="assistant-body" aria-live="polite">
        {!messages.length && <div className="assistant-intro"><h3>Explore the evidence.</h3><p>Ask about patents, research activity or investigation areas.</p><div className="assistant-suggestions">{EXAMPLES.map(example => <button key={example} onClick={() => submit(example)} disabled={busy}>{example} <span>↗</span></button>)}</div></div>}
        {messages.map((message, i) => <div className={`assistant-message ${message.role}`} key={i}><div className="assistant-role">{message.role === 'user' ? 'YOU' : 'MINERALIQ'}</div><p>{message.text}</p>{message.model && <p className="assistant-status">Generated answer · Review the evidence</p>}{message.data && <div className="assistant-evidence"><p>{message.data.notice}</p>{message.data.evidence?.map(row => <button key={row.id} onClick={() => { navigate({ page: 'search', record: row.id }); close(); }}><span>{row.title || row.id}<small>{row.id} · {row.kind || 'record'}</small></span><span>↗</span></button>)}{['trends', 'gaps', 'coverage'].includes(message.data.operation) && <button onClick={() => { navigate({ page: message.data.operation }); close(); }}>Open {message.data.operation} ↗</button>}</div>}</div>)}
        {busy && <p role="status">Retrieving evidence and preparing an answer…</p>}{error && <div role="alert" className="assistant-error">{error} {last && !busy && <button onClick={() => submit(last)}>Retry</button>}</div>}
      </div>
      <div className="assistant-controls"><form onSubmit={e => { e.preventDefault(); submit(); }}><label htmlFor="assistant-operation">Research type</label><select id="assistant-operation" value={operation} onChange={e => setOperation(e.target.value)}><option value="auto">Choose automatically</option>{['search','record','organisation','trends','gaps','coverage'].map(item => <option key={item} value={item}>{item[0].toUpperCase() + item.slice(1)}</option>)}</select><label htmlFor="assistant-question">Your question</label><textarea id="assistant-question" value={question} onChange={e => setQuestion(e.target.value)} maxLength={1000} placeholder="Ask about mineral research…" rows="2"/><div className="assistant-actions"><button type="button" onClick={() => { stop(); setMessages([]); setError(''); setLast(''); }}>New chat</button>{busy ? <button type="button" onClick={stop}>Stop</button> : <button className="primary" type="submit" disabled={!question.trim()}>Search evidence →</button>}</div></form></div>
    </section>}</>;
}

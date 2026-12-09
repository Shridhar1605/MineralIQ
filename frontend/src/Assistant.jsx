import React, { useEffect, useRef, useState } from 'react';
import AssistantCharts from './AssistantCharts';
import { contextFromPage } from './assistantLogic';
import './assistant.css';

const BASE = import.meta.env?.VITE_API_BASE || '';
const EXAMPLES = [
  'Find lithium recycling patents',
  'Show graphite publication trends',
  'Which areas are shortlisted as gaps?',
  'Chart strategic mineral gaps & YouTube explainers',
];

export default function Assistant({ params, navigate }) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState('');
  const [operation, setOperation] = useState('auto');
  const [messages, setMessages] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [last, setLast] = useState('');
  const [listening, setListening] = useState(false);
  const [speakingId, setSpeakingId] = useState(null);
  const [voiceLang, setVoiceLang] = useState('en-IN');

  const abort = useRef(null);
  const focus = useRef(null);
  const launcher = useRef(null);
  const recogRef = useRef(null);

  const speechSupported =
    typeof window !== 'undefined' &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;

  useEffect(() => () => {
    abort.current?.abort();
    recogRef.current?.stop?.();
    if (ttsSupported) window.speechSynthesis.cancel();
  }, [ttsSupported]);

  useEffect(() => {
    if (!open) return;
    focus.current?.focus();
    const key = e => {
      if (e.key === 'Escape') {
        setOpen(false);
        launcher.current?.focus();
      }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [open]);

  const close = () => {
    setOpen(false);
    launcher.current?.focus();
  };

  const stop = () => {
    abort.current?.abort();
    setBusy(false);
  };

  const speakText = (id, text) => {
    if (!ttsSupported || !text) return;
    if (speakingId === id) {
      window.speechSynthesis.cancel();
      setSpeakingId(null);
      return;
    }
    window.speechSynthesis.cancel();
    const clean = text.replace(/\[[^\]]+\]/g, '').replace(/\s+/g, ' ').trim();
    const utter = new SpeechSynthesisUtterance(clean);
    utter.lang = voiceLang;
    utter.onend = () => setSpeakingId(null);
    utter.onerror = () => setSpeakingId(null);
    setSpeakingId(id);
    window.speechSynthesis.speak(utter);
  };

  const toggleVoiceInput = () => {
    if (!speechSupported || busy) return;
    if (listening && recogRef.current) {
      recogRef.current.stop();
      setListening(false);
      return;
    }
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const recog = new SpeechRec();
    recog.lang = voiceLang;
    recog.interimResults = true;
    recog.maxAlternatives = 1;
    recog.onresult = event => {
      const transcript = Array.from(event.results)
        .map(r => r[0]?.transcript || '')
        .join(' ')
        .trim();
      setQuestion(transcript);
      if (event.results[event.results.length - 1]?.isFinal) {
        setListening(false);
        if (transcript) submit(transcript);
      }
    };
    recog.onerror = () => setListening(false);
    recog.onend = () => setListening(false);
    recogRef.current = recog;
    setListening(true);
    recog.start();
  };

  const submit = async (input = question) => {
    const text = input.trim();
    if (!text || busy) return;
    setQuestion('');
    setLast(text);
    setError('');
    setBusy(true);
    const id = `${Date.now()}-${Math.random()}`;
    const history = messages
      .filter(m => m.route || m.role === 'user')
      .slice(-6)
      .map(m => ({ role: m.role, text: m.text, route: m.route || null }));

    setMessages(old => [
      ...old,
      { role: 'user', text },
      { role: 'assistant', id, text: 'Retrieving evidence…' },
    ]);

    const controller = new AbortController();
    abort.current = controller;
    const context = {
      ...contextFromPage(params),
      ...(operation !== 'auto' ? { operation } : {}),
    };

    try {
      const response = await fetch(BASE + '/assistant/answer', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, context, history, live_tools: true }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error('Could not retrieve evidence. Please retry.');
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let pending = '';
      const event = line => {
        const value = JSON.parse(line);
        if (value.type === 'evidence') {
          setMessages(old =>
            old.map(m =>
              m.id === id ? { ...m, text: 'Review the evidence below.', data: value.data } : m
            )
          );
        } else if (value.type === 'enrichment') {
          setMessages(old =>
            old.map(m =>
              m.id === id
                ? {
                    ...m,
                    route: value.route,
                    tools: value.tools,
                    chart: value.chart,
                    resources: value.resources,
                  }
                : m
            )
          );
        } else if (value.type === 'answer') {
          setMessages(old =>
            old.map(m =>
              m.id === id ? { ...m, text: value.text, model: value.model } : m
            )
          );
        } else if (value.type === 'unavailable') {
          setError(value.message);
        }
      };
      while (true) {
        const { value, done } = await reader.read();
        pending += decoder.decode(value || new Uint8Array(), { stream: !done });
        const lines = pending.split('\n');
        pending = lines.pop();
        lines.filter(Boolean).forEach(event);
        if (done) {
          if (pending.trim()) event(pending);
          break;
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err.message || 'Unable to answer. Please retry.');
      }
    } finally {
      if (abort.current === controller) {
        abort.current = null;
        setBusy(false);
      }
    }
  };

  return (
    <>
      <button
        ref={launcher}
        className="assistant-launch"
        onClick={() => setOpen(true)}
        aria-expanded={open}
        aria-controls="assistant-panel"
      >
        ✦ <span>Ask MineralIQ</span>
      </button>
      {open && (
        <section id="assistant-panel" className="assistant-panel" aria-label="Ask MineralIQ">
          <header className="assistant-header">
            <div>
              <span className="assistant-eyebrow">RESEARCH ASSISTANT</span>
              <h2>Ask MineralIQ</h2>
            </div>
            <button
              ref={focus}
              className="assistant-close"
              aria-label="Close assistant"
              onClick={close}
            >
              ×
            </button>
          </header>
          <div className="assistant-meta">
            <strong>Evidence-backed answers</strong>
            <span>Answers, charts, and resources are grounded in MineralIQ records.</span>
          </div>
          <div className="assistant-body" aria-live="polite">
            {!messages.length && (
              <div className="assistant-intro">
                <h3>Explore the evidence.</h3>
                <p>
                  Ask by voice or text about patents, R&amp;D gaps, TRL readiness, charts,
                  live OpenAlex papers, or learning videos.
                </p>
                <div className="assistant-suggestions">
                  {EXAMPLES.map(example => (
                    <button key={example} onClick={() => submit(example)} disabled={busy}>
                      {example} <span>↗</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((message, i) => (
              <div className={`assistant-message ${message.role}`} key={i}>
                <div className="assistant-role-row">
                  <span className="assistant-role">
                    {message.role === 'user' ? 'YOU' : 'MINERALIQ'}
                  </span>
                  {message.role === 'assistant' && ttsSupported && message.text && (
                    <button
                      type="button"
                      className="assistant-speak-btn"
                      onClick={() => speakText(message.id || i, message.text)}
                      aria-label={speakingId === (message.id || i) ? 'Stop audio' : 'Listen to answer'}
                    >
                      {speakingId === (message.id || i) ? '■ Stop' : '🔊 Listen'}
                    </button>
                  )}
                </div>
                {message.tools?.length > 0 && (
                  <div className="assistant-tools" aria-label="Tools used">
                    {message.tools.map(t => (
                      <span key={t} className="assistant-tool-pill">
                        {t.replace(/_/g, ' ')}
                      </span>
                    ))}
                  </div>
                )}
                <p>{message.text}</p>
                {message.model && (
                  <p className="assistant-status">Generated answer · Review the evidence</p>
                )}
                {message.chart && <AssistantCharts chart={message.chart} />}
                {message.data && (
                  <div className="assistant-evidence">
                    <p>{message.data.notice}</p>
                    {message.data.evidence?.map(row => (
                      <button
                        key={row.id}
                        onClick={() => {
                          navigate({ page: 'search', record: row.id });
                          close();
                        }}
                      >
                        <span>
                          {row.title || row.id}
                          <small>
                            {row.id} · {row.kind || 'record'}
                          </small>
                        </span>
                        <span>↗</span>
                      </button>
                    ))}
                    {['trends', 'gaps', 'coverage'].includes(message.data.operation) && (
                      <button
                        onClick={() => {
                          navigate({ page: message.data.operation });
                          close();
                        }}
                      >
                        Open {message.data.operation} ↗
                      </button>
                    )}
                  </div>
                )}
                {(message.resources?.videos?.length > 0 || message.resources?.web?.length > 0) && (
                  <div className="assistant-resources">
                    {message.resources.videos?.length > 0 && (
                      <div className="resource-group">
                        <strong>Learning videos (YouTube)</strong>
                        {message.resources.videos.map((v, idx) => (
                          <a
                            key={idx}
                            href={v.url}
                            target="_blank"
                            rel="noreferrer"
                            className="resource-link"
                          >
                            <span>
                              ▶ {v.title}
                              <small>
                                {v.channel}
                                {v.duration ? ` · ${v.duration}` : ''}
                              </small>
                            </span>
                            <span>↗</span>
                          </a>
                        ))}
                      </div>
                    )}
                    {message.resources.web?.length > 0 && (
                      <div className="resource-group">
                        <strong>Public references</strong>
                        {message.resources.web.map((w, idx) => (
                          <a
                            key={idx}
                            href={w.url}
                            target="_blank"
                            rel="noreferrer"
                            className="resource-link"
                          >
                            <span>
                              {w.title}
                              {w.snippet && <small>{w.snippet.slice(0, 120)}…</small>}
                            </span>
                            <span>↗</span>
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
            {busy && <p role="status">Retrieving evidence and preparing an answer…</p>}
            {error && (
              <div role="alert" className="assistant-error">
                {error}{' '}
                {last && !busy && <button onClick={() => submit(last)}>Retry</button>}
              </div>
            )}
          </div>
          <div className="assistant-controls">
            <form
              onSubmit={e => {
                e.preventDefault();
                submit();
              }}
            >
              <div className="assistant-control-row">
                <div className="assistant-control-col">
                  <label htmlFor="assistant-operation">Research type</label>
                  <select
                    id="assistant-operation"
                    value={operation}
                    onChange={e => setOperation(e.target.value)}
                  >
                    <option value="auto">Choose automatically</option>
                    {['search', 'record', 'organisation', 'trends', 'gaps', 'coverage'].map(
                      item => (
                        <option key={item} value={item}>
                          {item[0].toUpperCase() + item.slice(1)}
                        </option>
                      )
                    )}
                  </select>
                </div>
                {speechSupported && (
                  <div className="assistant-voice-lang">
                    <label htmlFor="assistant-voice-lang">Voice</label>
                    <select
                      id="assistant-voice-lang"
                      value={voiceLang}
                      onChange={e => setVoiceLang(e.target.value)}
                    >
                      <option value="en-IN">English (IN)</option>
                      <option value="hi-IN">हिन्दी (IN)</option>
                    </select>
                  </div>
                )}
              </div>
              <label htmlFor="assistant-question">Your question</label>
              <textarea
                id="assistant-question"
                value={question}
                onChange={e => setQuestion(e.target.value)}
                maxLength={1000}
                placeholder="Ask or speak about mineral research, charts, or videos…"
                rows="2"
              />
              <div className="assistant-actions">
                <div className="assistant-actions-left">
                  <button
                    type="button"
                    onClick={() => {
                      stop();
                      setMessages([]);
                      setError('');
                      setLast('');
                    }}
                  >
                    New chat
                  </button>
                  {speechSupported && (
                    <button
                      type="button"
                      className={listening ? 'assistant-mic active' : 'assistant-mic'}
                      onClick={toggleVoiceInput}
                      disabled={busy}
                      aria-pressed={listening}
                    >
                      {listening ? '● Listening…' : '🎙 Speak'}
                    </button>
                  )}
                </div>
                {busy ? (
                  <button type="button" onClick={stop}>
                    Stop
                  </button>
                ) : (
                  <button className="primary" type="submit" disabled={!question.trim()}>
                    Search evidence →
                  </button>
                )}
              </div>
            </form>
          </div>
        </section>
      )}
    </>
  );
}

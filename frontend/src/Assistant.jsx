import React, { useEffect, useRef, useState } from 'react';
import AssistantCharts from './AssistantCharts';
import { contextFromPage } from './assistantLogic';
import './assistant.css';

const BASE = import.meta.env?.VITE_API_BASE || '';
const EXAMPLES = [
  'What about green hydrogen in India?',
  'Find lithium recycling patents',
  'Show critical mineral trends & gaps',
];

function renderInlineSegments(text, evidenceById, onOpenRecord) {
  const tokens = String(text || '').split(/(\*\*[^*]+\*\*|\[[A-Za-z0-9._:/-]+\])/g);
  return tokens.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('[') && part.endsWith(']') && part.length > 2) {
      const id = part.slice(1, -1);
      if (evidenceById[id]) {
        return (
          <button
            key={idx}
            type="button"
            className="assistant-cite-chip"
            title={evidenceById[id].title || id}
            onClick={() => onOpenRecord(id)}
          >
            [{id}]
          </button>
        );
      }
      return (
        <span key={idx} className="assistant-cite-tag">
          [{id}]
        </span>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function FormattedAnswer({ text, evidence, onOpenRecord }) {
  const evidenceById = Object.fromEntries((evidence || []).map(r => [r.id, r]));
  const lines = String(text || '').split('\n');
  const blocks = [];
  let listItems = [];

  const flushList = () => {
    if (listItems.length) {
      blocks.push({ type: 'list', items: listItems });
      listItems = [];
    }
  };

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushList();
      continue;
    }
    const bulletMatch = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
    } else {
      flushList();
      blocks.push({ type: 'p', text: trimmed });
    }
  }
  flushList();

  if (!blocks.length) return <p>{text}</p>;

  return (
    <div className="assistant-prose">
      {blocks.map((block, idx) =>
        block.type === 'list' ? (
          <ul key={idx} className="assistant-list">
            {block.items.map((item, liIdx) => (
              <li key={liIdx}>{renderInlineSegments(item, evidenceById, onOpenRecord)}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>{renderInlineSegments(block.text, evidenceById, onOpenRecord)}</p>
        )
      )}
    </div>
  );
}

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

  const abort = useRef(null);
  const focus = useRef(null);
  const launcher = useRef(null);
  const recogRef = useRef(null);
  const bodyRef = useRef(null);
  const textareaRef = useRef(null);

  const speechSupported =
    typeof window !== 'undefined' &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;
  const voiceLang =
    typeof document !== 'undefined' && document.documentElement.lang === 'hi'
      ? 'hi-IN'
      : 'en-IN';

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

  useEffect(() => {
    if (bodyRef.current) {
      bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
    }
  }, [messages, busy]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 92)}px`;
  }, [question, open]);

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
    const clean = text.replace(/\[[^\]]+\]/g, '').replace(/\*\*/g, '').replace(/\s+/g, ' ').trim();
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

  const openRecord = recordId => {
    navigate({ page: 'search', record: recordId });
    close();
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
      .filter(m => m.route || m.data?.evidence || m.role === 'user')
      .slice(-6)
      .map(m => ({
        role: m.role,
        text: m.text,
        operation: m.route?.operation || m.data?.operation || null,
        evidence_ids: (m.data?.evidence || []).map(e => e.id).filter(Boolean),
        route: m.route || null,
      }));

    setMessages(old => [
      ...old,
      { role: 'user', text },
      { role: 'assistant', id, text: 'Thinking…' },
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
              m.id === id ? { ...m, text: 'Review the matched MineralIQ evidence below.', data: value.data } : m
            )
          );
        } else if (value.type === 'enrichment') {
          setMessages(old =>
            old.map(m =>
              m.id === id
                ? { ...m, route: value.route, chart: value.chart }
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
        aria-expanded={open}
        aria-controls="assistant-panel"
        onClick={() => setOpen(true)}
      >
        Ask MineralIQ
      </button>
      {open && (
        <section id="assistant-panel" className="assistant-panel" aria-label="Ask MineralIQ">
          <header className="assistant-header">
            <div className="assistant-title-group">
              <h2>Ask MineralIQ</h2>
              <span className="assistant-subline">Evidence-backed research assistant</span>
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

          <div ref={bodyRef} className="assistant-body" aria-live="polite">
            {!messages.length && (
              <div className="assistant-intro">
                <h3>Ask anything about critical minerals</h3>
                <p>Search Indian patents, R&amp;D gaps, trends, green hydrogen links, or technical explainers.</p>
                <div className="assistant-suggestions">
                  {EXAMPLES.map(example => (
                    <button key={example} onClick={() => submit(example)} disabled={busy}>
                      <span>{example}</span>
                      <span className="assistant-arrow">↗</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="assistant-thread">
              {messages.map((message, i) => (
                <div className={`assistant-message ${message.role}`} key={message.id || i}>
                  {message.role === 'user' ? (
                    <div className="assistant-user-bubble">{message.text}</div>
                  ) : (
                    <div className="assistant-reply-block">
                      <FormattedAnswer
                        text={message.text}
                        evidence={message.data?.evidence}
                        onOpenRecord={openRecord}
                      />

                      {message.chart && <AssistantCharts chart={message.chart} />}

                      {(message.model || (ttsSupported && message.text)) && (
                        <div className="assistant-reply-meta">
                          {message.model && (
                            <span className="assistant-status">Evidence-backed · MineralIQ</span>
                          )}
                          {ttsSupported && message.text && (
                            <button
                              type="button"
                              className="assistant-speak-btn"
                              onClick={() => speakText(message.id || i, message.text)}
                              aria-label={speakingId === (message.id || i) ? 'Stop audio' : 'Listen to answer'}
                            >
                              {speakingId === (message.id || i) ? 'Stop' : 'Listen'}
                            </button>
                          )}
                        </div>
                      )}

                      {message.data && (
                        <div className="assistant-evidence">
                          {message.data.notice && (
                            <p className="assistant-evidence-notice">{message.data.notice}</p>
                          )}
                          <div className="assistant-evidence-list">
                            {message.data.evidence?.map(row => (
                              <button
                                key={row.id}
                                type="button"
                                onClick={() => openRecord(row.id)}
                              >
                                <span className="assistant-ev-title">
                                  <strong>{row.title || row.id}</strong>
                                  <small>
                                    {row.id} · {row.kind || 'record'}
                                  </small>
                                </span>
                                <span className="assistant-arrow">↗</span>
                              </button>
                            ))}
                            {['trends', 'gaps', 'coverage'].includes(message.data.operation) && (
                              <button
                                type="button"
                                className="assistant-ev-nav"
                                onClick={() => {
                                  navigate({ page: message.data.operation });
                                  close();
                                }}
                              >
                                <span>Open {message.data.operation} view</span>
                                <span className="assistant-arrow">↗</span>
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
              {busy && (
                <p role="status" className="assistant-busy-status">
                  Searching MineralIQ records…
                </p>
              )}
              {error && (
                <div role="alert" className="assistant-error">
                  <span>{error}</span>{' '}
                  {last && !busy && (
                    <button type="button" onClick={() => submit(last)}>
                      Retry
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="assistant-controls">
            <form
              className="assistant-composer"
              onSubmit={e => {
                e.preventDefault();
                submit();
              }}
            >
              <label htmlFor="assistant-question" className="sr-only">
                Your question
              </label>
              <textarea
                ref={textareaRef}
                id="assistant-question"
                value={question}
                onChange={e => setQuestion(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    submit();
                  }
                }}
                maxLength={1000}
                placeholder="Ask anything about minerals, patents, or green hydrogen…"
                rows="1"
              />
              <div className="assistant-actions">
                <div className="assistant-actions-left">
                  <label htmlFor="assistant-operation" className="sr-only">
                    Research type
                  </label>
                  <select
                    id="assistant-operation"
                    className="assistant-op-select"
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
                  <button
                    type="button"
                    className="assistant-pill-btn"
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
                      className={listening ? 'assistant-pill-btn assistant-mic active' : 'assistant-pill-btn assistant-mic'}
                      onClick={toggleVoiceInput}
                      disabled={busy}
                      aria-pressed={listening}
                    >
                      {listening ? 'Listening…' : 'Speak'}
                    </button>
                  )}
                </div>
                {busy ? (
                  <button type="button" className="assistant-pill-btn assistant-stop-btn" onClick={stop}>
                    Stop
                  </button>
                ) : (
                  <button
                    className="assistant-send primary"
                    type="submit"
                    disabled={!question.trim()}
                  >
                    Search evidence ↑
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

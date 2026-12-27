import React, { useEffect, useRef, useState } from 'react';
import {
  Bot,
  CheckCircle2,
  Cpu,
  Edit3,
  Globe,
  MessageSquarePlus,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Trash2,
  User,
} from 'lucide-react';
import { api } from '../api/client';
import { ChatMessage, ChatSession, ModelsStatus } from '../api/types';
import { Badge, Button, EmptyState, PageHeader, Panel } from '../components/ui';

export function AssistantPage() {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [modelsStatus, setModelsStatus] = useState<ModelsStatus | null>(null);
  const [selectedProvider, setSelectedProvider] = useState<'ollama' | 'gemini'>('ollama');
  const [useRag, setUseRag] = useState(true);
  const [composer, setComposer] = useState('');
  const [sending, setSending] = useState(false);
  const [checkingModel, setCheckingModel] = useState(false);
  const [checkFeedback, setCheckFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastFailedPrompt, setLastFailedPrompt] = useState<string | null>(null);
  const [editingTitleId, setEditingTitleId] = useState<string | null>(null);
  const [editingTitleVal, setEditingTitleVal] = useState('');
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadSessions = async () => {
    try {
      const list = await api.getChatSessions();
      setSessions(list);
      if (list.length > 0 && !activeSessionId) {
        setActiveSessionId(list[0].session_id);
      }
    } catch (err) {
      console.error('Failed to load chat sessions:', err);
    }
  };

  const loadModelsStatus = async () => {
    try {
      const st = await api.getModelsStatus();
      setModelsStatus(st);
      setSelectedProvider(st.active_provider);
    } catch (err) {
      console.error('Failed to load models status:', err);
    }
  };

  useEffect(() => {
    loadSessions();
    loadModelsStatus();
  }, []);

  useEffect(() => {
    if (!activeSessionId) {
      setMessages([]);
      return;
    }
    api
      .getChatMessages(activeSessionId)
      .then((msgs) => setMessages(msgs))
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : 'Failed to load messages'));
  }, [activeSessionId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleNewSession = async () => {
    setErrorMsg(null);
    try {
      const created = await api.createChatSession('New LARA Conversation', selectedProvider);
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.session_id);
      setMessages([]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to create conversation');
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await api.deleteChatSession(sessionId);
      const remaining = sessions.filter((s) => s.session_id !== sessionId);
      setSessions(remaining);
      if (activeSessionId === sessionId) {
        setActiveSessionId(remaining.length > 0 ? remaining[0].session_id : null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to delete conversation');
    }
  };

  const handleRenameSubmit = async (sessionId: string) => {
    if (!editingTitleVal.trim()) {
      setEditingTitleId(null);
      return;
    }
    try {
      const updated = await api.updateChatSession(sessionId, { title: editingTitleVal.trim() });
      setSessions((prev) => prev.map((s) => (s.session_id === sessionId ? updated : s)));
      setEditingTitleId(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to rename conversation');
    }
  };

  const handleProviderChange = async (provider: 'ollama' | 'gemini') => {
    setErrorMsg(null);
    setCheckFeedback(null);
    try {
      const updated = await api.selectModelProvider(provider);
      setSelectedProvider(provider);
      setModelsStatus((prev) => (prev ? { ...prev, ...updated } : updated));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to switch provider');
    }
  };

  const handleCheckModel = async () => {
    setCheckingModel(true);
    setCheckFeedback(null);
    setErrorMsg(null);
    try {
      const res = await api.checkModelConnection(selectedProvider);
      if (res.status === 'ready') {
        setCheckFeedback(
          `${selectedProvider === 'ollama' ? 'Local Ollama' : 'Gemini API'} connected (${String(res.configured_model)})`
        );
      } else {
        setErrorMsg(String(res.error || `Provider ${selectedProvider} status: ${String(res.status)}`));
      }
      await loadModelsStatus();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Model check failed');
    } finally {
      setCheckingModel(false);
    }
  };

  const sendPrompt = async (textToSend: string) => {
    const clean = textToSend.trim();
    if (!clean || sending) return;
    setErrorMsg(null);
    setLastFailedPrompt(null);
    setSending(true);

    try {
      let targetSessionId = activeSessionId;
      if (!targetSessionId) {
        const created = await api.createChatSession('New LARA Conversation', selectedProvider);
        setSessions((prev) => [created, ...prev]);
        targetSessionId = created.session_id;
        setActiveSessionId(targetSessionId);
      }

      const res = await api.sendChatMessage(targetSessionId, clean, selectedProvider, useRag);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setSessions((prev) =>
        prev.map((s) => (s.session_id === res.session.session_id ? res.session : s))
      );
      setComposer('');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to generate response';
      setErrorMsg(msg);
      setLastFailedPrompt(clean);
    } finally {
      setSending(false);
    }
  };

  const handleComposerKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendPrompt(composer);
    }
  };

  const geminiConfigured = Boolean(modelsStatus?.gemini?.configured);
  const ollamaReady = modelsStatus?.ollama?.status === 'ready';

  return (
    <div className="page">
      <PageHeader
        title="LARA Assistant"
        subtitle="Grounded operational intelligence across local SOPs, incidents, assets, and Information Highways."
        actions={
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <Badge tone={selectedProvider === 'ollama' ? 'green' : 'amber'}>
              {selectedProvider === 'ollama' ? <Cpu size={12} /> : <Globe size={12} />}
              {selectedProvider === 'ollama' ? 'Local Inference' : 'External Gemini API'}
            </Badge>
            <Button variant="secondary" onClick={handleCheckModel} disabled={checkingModel}>
              <RefreshCw size={14} />
              {checkingModel ? 'Checking...' : 'Check Model'}
            </Button>
            <Button variant="primary" onClick={handleNewSession}>
              <MessageSquarePlus size={15} />
              New Conversation
            </Button>
          </div>
        }
      />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '280px minmax(0, 1fr)',
          gap: '16px',
          alignItems: 'start',
        }}
      >
        {/* Conversation History Panel */}
        <Panel title="Conversations" subtitle={`${sessions.length} saved locally`}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '560px', overflowY: 'auto' }}>
            {sessions.length === 0 ? (
              <p className="muted" style={{ fontSize: '0.88rem' }}>
                No conversations yet. Start a new conversation to ask LARA about local SOPs or incidents.
              </p>
            ) : (
              sessions.map((s) => {
                const isActive = s.session_id === activeSessionId;
                return (
                  <div
                    key={s.session_id}
                    style={{
                      padding: '10px',
                      borderRadius: '8px',
                      border: isActive ? '1px solid var(--accent-500, #2563eb)' : '1px solid var(--border-subtle, #e2e8f0)',
                      background: isActive ? 'var(--accent-50, #eff6ff)' : 'var(--surface-0, #fff)',
                      cursor: 'pointer',
                    }}
                    onClick={() => setActiveSessionId(s.session_id)}
                  >
                    {editingTitleId === s.session_id ? (
                      <div style={{ display: 'flex', gap: '4px' }} onClick={(e) => e.stopPropagation()}>
                        <input
                          type="text"
                          value={editingTitleVal}
                          onChange={(e) => setEditingTitleVal(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && handleRenameSubmit(s.session_id)}
                          style={{ flex: 1, fontSize: '0.85rem', padding: '4px 6px' }}
                          autoFocus
                        />
                        <Button variant="secondary" onClick={() => handleRenameSubmit(s.session_id)}>
                          Save
                        </Button>
                      </div>
                    ) : (
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px' }}>
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div
                            style={{
                              fontWeight: 600,
                              fontSize: '0.88rem',
                              whiteSpace: 'nowrap',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                            }}
                          >
                            {s.title}
                          </div>
                          <div className="muted" style={{ fontSize: '0.75rem' }}>
                            {s.message_count} msgs · {s.provider}
                          </div>
                        </div>
                        <div style={{ display: 'flex', gap: '4px' }} onClick={(e) => e.stopPropagation()}>
                          <button
                            type="button"
                            aria-label="Rename conversation"
                            onClick={() => {
                              setEditingTitleId(s.session_id);
                              setEditingTitleVal(s.title);
                            }}
                            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '4px' }}
                          >
                            <Edit3 size={13} />
                          </button>
                          <button
                            type="button"
                            aria-label="Delete conversation"
                            onClick={() => handleDeleteSession(s.session_id)}
                            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '4px' }}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </Panel>

        {/* Main Chat Panel */}
        <Panel
          title="Assistant Workspace"
          subtitle={
            modelsStatus
              ? `Active: ${modelsStatus.active_provider.toUpperCase()} (${modelsStatus.active_model})`
              : 'Loading model status...'
          }
          action={
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.85rem' }}>
                <input
                  type="checkbox"
                  checked={useRag}
                  onChange={(e) => setUseRag(e.target.checked)}
                />
                Use Local RAG
              </label>
              <select
                aria-label="Model Provider"
                value={selectedProvider}
                onChange={(e) => handleProviderChange(e.target.value as 'ollama' | 'gemini')}
                style={{ padding: '6px 10px', borderRadius: '6px', fontSize: '0.85rem' }}
              >
                <option value="ollama">
                  Local Ollama — {modelsStatus?.ollama?.configured_model || 'gemma4:e2b-it-q4_K_M'}
                </option>
                <option value="gemini" disabled={!geminiConfigured}>
                  Gemini API (External) — {modelsStatus?.gemini?.configured_model || 'gemini-3.8-flash'}
                  {!geminiConfigured ? ' (Configure GEMINI_API_KEY in .env)' : ''}
                </option>
              </select>
            </div>
          }
        >
          {/* Provider / Connection Banners */}
          {selectedProvider === 'ollama' && modelsStatus?.ollama && !ollamaReady && (
            <div className="login-error-alert" role="alert" style={{ marginBottom: '12px' }}>
              <ShieldAlert size={16} />
              <div>
                <strong>Local Ollama Unavailable</strong>
                <p>
                  {modelsStatus.ollama.error || 'Ollama is not running.'} Start it with:{' '}
                  <code>ollama serve</code>
                </p>
              </div>
            </div>
          )}

          {selectedProvider === 'gemini' && (
            <div
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                background: '#fffbeb',
                border: '1px solid #fde68a',
                fontSize: '0.85rem',
                marginBottom: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <Globe size={15} />
              <span>
                <strong>External Network Mode:</strong> Message context and retrieved excerpts will be sent to Google Gemini Developer API.
              </span>
            </div>
          )}

          {checkFeedback && (
            <div
              style={{
                padding: '8px 12px',
                borderRadius: '8px',
                background: '#ecfdf5',
                border: '1px solid #a7f3d0',
                fontSize: '0.85rem',
                marginBottom: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <CheckCircle2 size={15} />
              <span>{checkFeedback}</span>
            </div>
          )}

          {errorMsg && (
            <div className="login-error-alert" role="alert" style={{ marginBottom: '12px' }}>
              <ShieldAlert size={16} />
              <div style={{ flex: 1 }}>
                <strong>Inference Error</strong>
                <p>{errorMsg}</p>
              </div>
              {lastFailedPrompt && (
                <Button variant="secondary" onClick={() => sendPrompt(lastFailedPrompt)}>
                  <RotateCcw size={14} /> Retry
                </Button>
              )}
            </div>
          )}

          {/* Messages Feed */}
          <div
            style={{
              minHeight: '360px',
              maxHeight: '460px',
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: '12px',
              padding: '8px 4px',
              marginBottom: '14px',
            }}
          >
            {messages.length === 0 ? (
              <EmptyState
                title="Ask LARA Assistant"
                description="Ask about SOP-MNT-014, pump P-204 incidents, uploaded documents, or general operational questions."
              />
            ) : (
              messages.map((m) => (
                <div
                  key={m.message_id}
                  style={{
                    alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                    maxWidth: '85%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    background: m.role === 'user' ? '#eff6ff' : '#f8fafc',
                    border: '1px solid #e2e8f0',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      marginBottom: '6px',
                      fontSize: '0.78rem',
                      flexWrap: 'wrap',
                    }}
                  >
                    {m.role === 'user' ? <User size={13} /> : <Bot size={13} />}
                    <strong>{m.role === 'user' ? 'You' : 'LARA Assistant'}</strong>
                    {m.model && (
                      <Badge tone={m.is_local ? 'green' : 'amber'}>
                        {m.provider} · {m.model}
                      </Badge>
                    )}
                    {m.grounding_label && (
                      <Badge
                        tone={
                          m.grounding_label === 'Grounded in local sources'
                            ? 'green'
                            : m.grounding_label === 'Insufficient local evidence'
                            ? 'amber'
                            : 'neutral'
                        }
                      >
                        {m.grounding_label}
                      </Badge>
                    )}
                  </div>
                  <div style={{ whiteSpace: 'pre-wrap', fontSize: '0.92rem', lineHeight: 1.5 }}>
                    {m.content}
                  </div>
                  {m.sources && m.sources.length > 0 && (
                    <div
                      style={{
                        marginTop: '10px',
                        paddingTop: '8px',
                        borderTop: '1px solid #e2e8f0',
                        fontSize: '0.8rem',
                      }}
                    >
                      <div style={{ fontWeight: 600, marginBottom: '4px' }}>Local Sources Referenced:</div>
                      <ul style={{ margin: 0, paddingLeft: '18px' }}>
                        {m.sources.map((src, idx) => (
                          <li key={`${src.source_id}-${idx}`}>
                            <strong>{src.source_title}</strong> ({src.source_id} · Rev {src.source_revision}
                            {src.location ? ` · ${src.location}` : ''}) —{' '}
                            <span className="muted">
                              {src.classification} · score {src.relevance_score.toFixed(2)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              ))
            )}
            {sending && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.88rem' }}>
                <span className="spinner" />
                <span>Generating response via {selectedProvider}...</span>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Composer */}
          <div style={{ display: 'flex', gap: '10px', alignItems: 'flex-end' }}>
            <textarea
              aria-label="Message LARA Assistant"
              rows={2}
              value={composer}
              onChange={(e) => setComposer(e.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder="Ask about pump P-204, SOP-MNT-014, uploaded documents, or operational procedures..."
              disabled={sending}
              style={{
                flex: 1,
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid #cbd5e1',
                fontFamily: 'inherit',
                fontSize: '0.92rem',
                resize: 'vertical',
              }}
            />
            <Button
              variant="primary"
              onClick={() => sendPrompt(composer)}
              disabled={sending || !composer.trim()}
            >
              <Send size={15} />
              {sending ? 'Sending...' : 'Send'}
            </Button>
          </div>
        </Panel>
      </div>
    </div>
  );
}

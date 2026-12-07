import { useCallback, useEffect, useState } from 'react';
import { Send, Trash2 } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import FormattedContent from '../components/FormattedContent';
import { SkeletonBlock } from '../components/LoadingSkeleton';
import { chatWithAssistant, clearChatHistory, getChatHistory } from '../services/api';

const SUGGESTED_QUESTIONS = [
  'How should I structure my resume for ATS readability?',
  'How do I answer behavioral interview questions using STAR?',
  'What SQL and backend fundamentals should I prepare?',
  'How should I split my weekly placement preparation time?',
];

function deduplicateCitations(citations = []) {
  const bySource = new Map();
  for (const item of citations) {
    if (!item?.source_name) continue;
    const key = `${item.source_name}::${item.category || ''}`;
    const prev = bySource.get(key);
    const sim = Number(item.similarity || 0);
    if (!prev || sim > Number(prev.similarity || 0)) {
      bySource.set(key, { ...item, similarity: sim });
    }
  }
  return Array.from(bySource.values()).sort((a, b) => b.similarity - a.similarity);
}

export default function AiAssistantPage() {
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');

  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      const list = await getChatHistory();
      setMessages(list || []);
    } catch (err) {
      setError(err.message || 'Unable to load conversation history.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const sendMessage = async (text) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError('');
    setInfo('');
    setSending(true);
    try {
      const res = await chatWithAssistant(trimmed);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setQuestion('');
    } catch (err) {
      setError(err.message || 'Unable to reach AI Career Assistant.');
    } finally {
      setSending(false);
    }
  };

  const handleClear = async () => {
    setError('');
    try {
      await clearChatHistory();
      setMessages([]);
      setInfo('Started a new conversation.');
    } catch (err) {
      setError(err.message || 'Unable to clear history.');
    }
  };

  return (
    <div>
      <AuroraPageHeader
        title="AI Career Assistant"
        subtitle="Ask career questions grounded in your profile and VidyaMitra's ChromaDB knowledge base."
        badge="RAG Mentor"
        theme="navy"
        illustration="assistant"
        action={
          <button type="button" className="btn btn-aurora-outline" onClick={handleClear} disabled={messages.length === 0}>
            <Trash2 size={15} />
            <span>New Chat</span>
          </button>
        }
      />

      {info && (
        <div role="status" className="alert-banner alert-info">
          {info}
        </div>
      )}

      {error && (
        <div role="alert" className="alert-banner alert-error">
          {error}
        </div>
      )}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '1rem' }}>
        {SUGGESTED_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            className="btn btn-secondary"
            style={{ fontSize: '0.8rem', padding: '0.42rem 0.8rem' }}
            onClick={() => sendMessage(q)}
            disabled={sending}
          >
            {q}
          </button>
        ))}
      </div>

      <div className="card card-pastel-lavender" style={{ display: 'flex', flexDirection: 'column', minHeight: '420px' }}>
        <div className="assistant-chat-box">
          {loading ? (
            <div role="status" aria-label="Loading conversation" aria-busy="true" style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <SkeletonBlock width="68%" height="48px" radius="12px" />
              <SkeletonBlock width="82%" height="72px" radius="12px" />
            </div>
          ) : messages.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
              Ask any question about resumes, skill gaps, interviews, or career roadmaps.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.95rem' }}>
              {messages.map((m) => {
                const uniqueCitations = m.role === 'assistant' ? deduplicateCitations(m.citations) : [];
                return (
                  <div
                    key={m.id}
                    className={`assistant-message ${m.role === 'user' ? 'assistant-message-user' : 'assistant-message-ai'}`}
                  >
                    {m.role === 'user' ? (
                      <div style={{ whiteSpace: 'pre-wrap', fontSize: '0.92rem' }}>{m.message}</div>
                    ) : (
                      <FormattedContent text={m.message} />
                    )}
                    {uniqueCitations.length > 0 && (
                      <div className="assistant-citations">
                        <span className="assistant-citations-label">
                          Retrieved sources (chunk similarity, not answer confidence):
                        </span>
                        <div className="assistant-citations-list">
                          {uniqueCitations.map((c) => (
                            <span
                              key={`${c.source_name}-${c.category}`}
                              className="badge badge-purple"
                              style={{ fontSize: '0.72rem' }}
                            >
                              {c.source_name} · {Math.round(c.similarity * 100)}% retrieval similarity
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
              {sending && (
                <div className="typing-indicator" role="status" aria-live="polite">
                  <div className="typing-dots" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </div>
                  <span>VidyaMitra AI is thinking...</span>
                </div>
              )}
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(question);
          }}
          className="assistant-form"
        >
          <input
            type="text"
            className="form-input"
            placeholder="Ask about resume improvements, interview prep, or career paths..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={sending}
          />
          <button type="submit" className="btn btn-primary" disabled={sending || !question.trim()}>
            <Send size={16} />
            <span>{sending ? 'Thinking...' : 'Send'}</span>
          </button>
        </form>
      </div>
    </div>
  );
}

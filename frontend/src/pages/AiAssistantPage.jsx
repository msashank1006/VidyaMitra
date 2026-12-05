import { useCallback, useEffect, useState } from 'react';
import { Send, Trash2, BookOpen } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { chatWithAssistant, clearChatHistory, getChatHistory, indexKnowledgeBase } from '../services/api';

const SUGGESTED_QUESTIONS = [
  'How should I structure my resume for ATS readability?',
  'How do I answer behavioral interview questions using STAR?',
  'What SQL and backend fundamentals should I prepare?',
  'How should I split my weekly placement preparation time?',
];

export default function AiAssistantPage() {
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [indexing, setIndexing] = useState(false);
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

  const handleIndexKb = async () => {
    if (indexing) return;
    setError('');
    setInfo('');
    setIndexing(true);
    try {
      const res = await indexKnowledgeBase();
      setInfo(`Knowledge base ready (${res.total_chunks} chunks indexed).`);
    } catch (err) {
      setError(err.message || 'Unable to index knowledge base.');
    } finally {
      setIndexing(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="AI Career Assistant"
        subtitle="Ask career questions grounded in your profile and VidyaMitra's ChromaDB knowledge base."
        action={
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary" onClick={handleIndexKb} disabled={indexing}>
              <BookOpen size={15} />
              <span>{indexing ? 'Indexing...' : 'Sync Knowledge Base'}</span>
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleClear} disabled={messages.length === 0}>
              <Trash2 size={15} />
              <span>New Chat</span>
            </button>
          </div>
        }
      />

      {info && (
        <div role="status" style={{ padding: '0.75rem 1rem', borderRadius: 'var(--radius-sm)', background: 'var(--info-bg)', color: 'var(--info)', marginBottom: '1rem' }}>
          {info}
        </div>
      )}

      {error && (
        <div role="alert" style={{ padding: '0.75rem 1rem', borderRadius: 'var(--radius-sm)', background: '#fef2f2', color: '#b91c1c', border: '1px solid #fecaca', marginBottom: '1rem' }}>
          {error}
        </div>
      )}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '1rem' }}>
        {SUGGESTED_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            className="btn btn-secondary"
            style={{ fontSize: '0.8rem', padding: '0.4rem 0.75rem' }}
            onClick={() => sendMessage(q)}
            disabled={sending}
          >
            {q}
          </button>
        ))}
      </div>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', minHeight: '420px' }}>
        <div style={{ flex: 1, padding: '1rem', background: 'var(--bg-light)', borderRadius: 'var(--radius-md)', marginBottom: '1rem', overflowY: 'auto', maxHeight: '460px' }}>
          {loading ? (
            <p style={{ color: 'var(--text-muted)' }}>Loading conversation...</p>
          ) : messages.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
              Ask any question about resumes, skill gaps, interviews, or career roadmaps.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              {messages.map((m) => (
                <div
                  key={m.id}
                  style={{
                    alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                    maxWidth: '85%',
                    padding: '0.75rem 1rem',
                    borderRadius: 'var(--radius-md)',
                    background: m.role === 'user' ? 'var(--navy-900)' : '#ffffff',
                    color: m.role === 'user' ? '#ffffff' : 'var(--text-primary)',
                    border: m.role === 'user' ? 'none' : '1px solid var(--border-color)',
                  }}
                >
                  <div style={{ whiteSpace: 'pre-wrap', fontSize: '0.92rem' }}>{m.message}</div>
                  {m.citations?.length > 0 && (
                    <div style={{ marginTop: '0.55rem', display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                      {m.citations.map((c, i) => (
                        <span key={i} className="badge badge-purple" style={{ fontSize: '0.72rem' }}>
                          Source: {c.source_name} ({Math.round(c.similarity * 100)}%)
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(question);
          }}
          style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}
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

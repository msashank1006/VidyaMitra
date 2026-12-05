import { useState } from 'react';
import { Send } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function AiAssistantPage() {
  const [question, setQuestion] = useState('');

  return (
    <div>
      <PageHeader
        title="AI Career Assistant"
        subtitle="Ask career questions grounded in your profile and VidyaMitra's RAG knowledge base."
      />

      <ModuleNotice message="ChromaDB vector retrieval, citations, and GroqCloud chat responses will be connected in Phases 13–14." />

      <div className="card" style={{ display: 'flex', flexDirection: 'column', minHeight: '420px' }}>
        <div style={{ flex: 1, padding: '1rem', background: 'var(--bg-light)', borderRadius: 'var(--radius-md)', marginBottom: '1rem' }}>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            Conversation history is empty. When connected, VidyaMitra will retrieve relevant
            career guidelines and cite verified knowledge-base sources.
          </p>
        </div>

        <form
          onSubmit={(e) => e.preventDefault()}
          style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}
        >
          <input
            type="text"
            className="form-input"
            placeholder="Ask about resume improvements, interview prep, or career paths..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="btn btn-primary" disabled={!question.trim()}>
            <Send size={16} />
            <span>Send</span>
          </button>
        </form>
      </div>
    </div>
  );
}

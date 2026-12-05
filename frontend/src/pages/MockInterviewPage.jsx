import { useState } from 'react';
import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function MockInterviewPage() {
  const [answer, setAnswer] = useState('');

  return (
    <div>
      <PageHeader
        title="Mock Interview Session"
        subtitle="Answer one question at a time and receive rubric-based AI evaluation."
        action={
          <Link to="/interview-trainer" className="btn btn-secondary">
            Back to Interview Setup
          </Link>
        }
      />

      <ModuleNotice message="Live question generation and answer evaluation will be connected in Phase 15." />

      <div className="grid-2">
        <div className="card">
          <span className="badge badge-purple" style={{ marginBottom: '0.75rem' }}>
            Question Prompt
          </span>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.95rem' }}>
            No active question yet. Start a session from the Interview Trainer once the backend
            API is connected to receive your first generated question.
          </p>

          <div className="form-group" style={{ marginTop: '1rem' }}>
            <label className="form-label" htmlFor="mock-answer">Your Answer</label>
            <textarea
              id="mock-answer"
              rows={6}
              className="form-textarea"
              placeholder="Write your structured answer here..."
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </div>

          <button type="button" className="btn btn-primary" disabled={!answer.trim()}>
            Submit Answer for Evaluation (Backend Pending)
          </button>
        </div>

        <div className="card">
          <h2 className="card-title">Evaluation Feedback</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem' }}>
            After submitting an answer, you will see:
          </p>
          <ul style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.85, paddingLeft: '1.2rem' }}>
            <li>Rubric score (correctness, relevance, clarity, completeness)</li>
            <li>What was done well (strengths)</li>
            <li>Specific areas for improvement</li>
            <li>Suggested stronger answer</li>
          </ul>
        </div>
      </div>
    </div>
  );
}

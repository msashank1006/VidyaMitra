import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { CategoryBarChart, CHART_COLORS } from '../components/charts/AnalyticsCharts';
import FormattedContent from '../components/FormattedContent';
import PageHeader from '../components/PageHeader';
import { getInterviewHistory, submitInterviewAnswer } from '../services/api';

export default function MockInterviewPage() {
  const location = useLocation();
  const [session, setSession] = useState(location.state?.session || null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [answer, setAnswer] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!session) {
      getInterviewHistory()
        .then((list) => {
          if (list?.length) setSession(list[0]);
        })
        .catch(() => null);
    }
  }, [session]);

  if (!session) {
    return (
      <div>
        <PageHeader
          title="Mock Interview Session"
          subtitle="Start a session from Interview Trainer to practice."
          action={<Link to="/interview-trainer" className="btn btn-primary">Go to Interview Trainer</Link>}
        />
        <div className="card">No active interview session found.</div>
      </div>
    );
  }

  const questions = session.questions || [];
  const currentQ = questions[activeIdx];

  const handleSubmitAnswer = async (e) => {
    e.preventDefault();
    if (!currentQ || submitting || answer.trim().length < 5) return;
    setError('');
    setSubmitting(true);
    try {
      const updated = await submitInterviewAnswer({
        sessionId: session.id,
        questionNumber: currentQ.question_number,
        userAnswer: answer.trim(),
      });
      setSession(updated);
      setAnswer('');
    } catch (err) {
      setError(err.message || 'Unable to evaluate answer.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <PageHeader
        title={`Mock Interview: ${session.job_role}`}
        subtitle={`${session.interview_type.toUpperCase()} • ${session.difficulty} • Status: ${session.status}${session.overall_score !== null ? ` • Overall: ${session.overall_score}/100` : ''}`}
        action={<Link to="/interview-trainer" className="btn btn-secondary">Back to Setup</Link>}
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
        {questions.map((q, idx) => (
          <button
            key={q.id}
            type="button"
            className={`btn ${idx === activeIdx ? 'btn-primary' : 'btn-secondary'}`}
            style={{ padding: '0.4rem 0.85rem', fontSize: '0.84rem' }}
            onClick={() => {
              setActiveIdx(idx);
              setError('');
            }}
          >
            Q{q.question_number} {q.score !== null ? `(${q.score})` : ''}
          </button>
        ))}
      </div>

      {currentQ && (
        <div className="grid-2">
          <div className="card">
            <span className="badge badge-purple" style={{ marginBottom: '0.75rem' }}>
              Question {currentQ.question_number} of {questions.length}
            </span>
            <div style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--navy-900)', marginBottom: '0.75rem' }}>
              <FormattedContent text={currentQ.question_text} compact />
            </div>

            {currentQ.user_answer ? (
              <div>
                <div className="form-label">Your Submitted Answer</div>
                <p style={{ background: 'var(--bg-light)', padding: '0.85rem', borderRadius: 'var(--radius-sm)', fontSize: '0.9rem' }}>
                  {currentQ.user_answer}
                </p>
                {activeIdx < questions.length - 1 && (
                  <button type="button" className="btn btn-primary" onClick={() => setActiveIdx(activeIdx + 1)}>
                    Next Question
                  </button>
                )}
              </div>
            ) : (
              <form onSubmit={handleSubmitAnswer}>
                <div className="form-group">
                  <label className="form-label" htmlFor="mock-answer">Your Answer</label>
                  <textarea
                    id="mock-answer"
                    rows={6}
                    className="form-textarea"
                    placeholder="Write your structured answer here (min 5 chars)..."
                    value={answer}
                    onChange={(e) => setAnswer(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary" disabled={submitting || answer.trim().length < 5}>
                  {submitting ? 'Evaluating...' : 'Submit Answer'}
                </button>
              </form>
            )}
          </div>

          <div className="card">
            <h2 className="card-title">Evaluation Feedback</h2>
            {!currentQ.evaluation ? (
              <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem' }}>
                Submit your answer to receive rubric scores, strengths, improvements, and a suggested stronger answer.
              </p>
            ) : (
              <div>
                <div style={{ fontSize: '1.35rem', fontWeight: 800, color: 'var(--royal-indigo)', marginBottom: '0.75rem' }}>
                  Score: {currentQ.evaluation.score} / 100
                </div>
                <div style={{ marginBottom: '0.85rem' }}>
                  <CategoryBarChart
                    title="Answer Rubric Breakdown"
                    data={[
                      { label: 'Correctness', value: currentQ.evaluation.rubric.correctness, color: CHART_COLORS.purple },
                      { label: 'Relevance', value: currentQ.evaluation.rubric.relevance, color: CHART_COLORS.indigo },
                      { label: 'Clarity', value: currentQ.evaluation.rubric.clarity, color: CHART_COLORS.emerald },
                      { label: 'Completeness', value: currentQ.evaluation.rubric.completeness, color: CHART_COLORS.navy },
                    ]}
                    layout="vertical"
                    primaryLabel="Score"
                    maxDomain={100}
                    height={180}
                    summaryText={`Correctness ${currentQ.evaluation.rubric.correctness}, Relevance ${currentQ.evaluation.rubric.relevance}, Clarity ${currentQ.evaluation.rubric.clarity}, Completeness ${currentQ.evaluation.rubric.completeness}.`}
                  />
                </div>
                <strong>Strengths:</strong>
                <ul>{currentQ.evaluation.strengths.map((s, i) => <li key={i}><FormattedContent text={s} compact /></li>)}</ul>
                <strong>Improvements:</strong>
                <ul>{currentQ.evaluation.improvements.map((s, i) => <li key={i}><FormattedContent text={s} compact /></li>)}</ul>
                <strong>Suggested Answer:</strong>
                <div style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', marginTop: '0.35rem' }}>
                  <FormattedContent text={currentQ.evaluation.suggested_answer} />
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

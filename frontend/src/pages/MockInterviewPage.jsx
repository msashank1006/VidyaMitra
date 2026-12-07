import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import AuroraPageHeader from '../components/AuroraPageHeader';
import { CategoryBarChart, CHART_COLORS } from '../components/charts/AnalyticsCharts';
import CodeEditor from '../components/CodeEditor';
import FormattedContent from '../components/FormattedContent';
import { getInterviewHistory, submitInterviewAnswer } from '../services/api';

const CODING_FORMATS = new Set([
  'code_or_algorithm',
  'voice_with_code',
  'sql_query_with_explanation',
  'pseudocode_with_explanation',
]);

export default function MockInterviewPage() {
  const location = useLocation();
  const [session, setSession] = useState(location.state?.session || null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [answer, setAnswer] = useState('');
  const [codeValue, setCodeValue] = useState('');
  const [codeLang, setCodeLang] = useState('python');
  const [editorExpanded, setEditorExpanded] = useState(false);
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

  const questions = session?.questions || [];
  const currentQ = questions[activeIdx];
  const currentFormat = currentQ?.answer_format || 'typed_explanation';
  const showCodeEditor = CODING_FORMATS.has(currentFormat);

  useEffect(() => {
    if (!currentQ) return;
    setCodeValue(currentQ.submitted_code || '');
    setAnswer(currentQ.typed_answer || '');
    setCodeLang(
      currentQ.programming_language ||
        (currentFormat === 'sql_query_with_explanation'
          ? 'sql'
          : currentFormat === 'pseudocode_with_explanation'
            ? 'pseudocode'
            : 'python')
    );
  }, [activeIdx, currentQ, currentFormat]);

  if (!session) {
    return (
      <div>
        <AuroraPageHeader
          title="Mock Interview Session"
          subtitle="Start a session from Interview Trainer to practice."
          badge="Interview Arena"
          theme="indigo"
          illustration="interview"
          action={<Link to="/interview-trainer" className="btn btn-primary">Go to Interview Trainer</Link>}
        />
        <div className="card card-pastel-lavender">No active interview session found.</div>
      </div>
    );
  }

  const handleSubmitAnswer = async (e) => {
    e.preventDefault();
    if (!currentQ || submitting) return;
    if (answer.trim().length < 5 && (!showCodeEditor || codeValue.trim().length < 5)) return;
    setError('');
    setSubmitting(true);
    try {
      const updated = await submitInterviewAnswer({
        sessionId: session.id,
        questionNumber: currentQ.question_number,
        userAnswer: answer.trim(),
        answerFormat: currentFormat,
        typedAnswer: answer.trim(),
        submittedCode: showCodeEditor ? codeValue : '',
        programmingLanguage: showCodeEditor ? codeLang : '',
      });
      setSession(updated);
      setAnswer('');
      setCodeValue('');
    } catch (err) {
      setError(err.message || 'Unable to evaluate answer.');
    } finally {
      setSubmitting(false);
    }
  };

  const modeCardTone =
    session.interview_type === 'hr'
      ? 'card-pastel-peach'
      : session.interview_type === 'behavioral'
        ? 'card-pastel-mint'
        : session.interview_type === 'dsa'
          ? 'card-pastel-sky'
          : 'card-pastel-lavender';

  const ev = currentQ?.evaluation;
  const codeEv = currentQ?.code_evaluation || ev?.code_evaluation;

  return (
    <div>
      <AuroraPageHeader
        title={`Mock Interview: ${session.job_role}`}
        subtitle={`${session.interview_type.toUpperCase()} • ${session.difficulty} • Status: ${session.status}${session.overall_score !== null ? ` • Overall: ${session.overall_score}/100` : ''}`}
        badge={`${(session.category_label || session.interview_type).toUpperCase()} Interview`}
        theme="indigo"
        illustration="interview"
        action={<Link to="/interview-trainer" className="btn btn-aurora-outline">Back to Setup</Link>}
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
          <div className={`card ${modeCardTone}`}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.4rem' }}>
              <span className="badge badge-purple">
                Question {currentQ.question_number} of {questions.length}
              </span>
              <span className="badge badge-info">{currentFormat.replaceAll('_', ' ')}</span>
            </div>
            <div style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--navy-900)', marginBottom: '0.75rem' }}>
              <FormattedContent text={currentQ.question_text} compact />
            </div>

            {currentQ.user_answer ? (
              <div>
                {(currentQ.typed_answer || currentQ.user_answer) && (
                  <>
                    <div className="form-label">Your Submitted Answer</div>
                    <p style={{ background: 'var(--bg-light)', padding: '0.85rem', borderRadius: 'var(--radius-sm)', fontSize: '0.9rem' }}>
                      {currentQ.typed_answer || currentQ.user_answer}
                    </p>
                  </>
                )}
                {currentQ.submitted_code && (
                  <div className="report-q-code" style={{ marginBottom: '0.85rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.75rem', marginBottom: '0.35rem', color: 'var(--neon-cyan)' }}>
                      <span>Submitted Code ({currentQ.programming_language || 'code'})</span>
                      <span>Reviewed (Not Executed)</span>
                    </div>
                    <pre style={{ margin: 0, overflowX: 'auto', fontSize: '0.82rem' }}>{currentQ.submitted_code}</pre>
                  </div>
                )}
                {activeIdx < questions.length - 1 && (
                  <button type="button" className="btn btn-primary" onClick={() => setActiveIdx(activeIdx + 1)}>
                    Next Question
                  </button>
                )}
              </div>
            ) : (
              <form onSubmit={handleSubmitAnswer}>
                {showCodeEditor && (
                  <div style={{ marginBottom: '0.85rem' }}>
                    <CodeEditor
                      value={codeValue}
                      onChange={setCodeValue}
                      language={codeLang}
                      onLanguageChange={setCodeLang}
                      expanded={editorExpanded}
                      onToggleExpanded={() => setEditorExpanded((p) => !p)}
                      disabled={submitting}
                    />
                  </div>
                )}

                <div className="form-group">
                  <label className="form-label" htmlFor="mock-answer">
                    {showCodeEditor ? 'Approach & Complexity Explanation' : 'Your Answer'}
                  </label>
                  <textarea
                    id="mock-answer"
                    rows={showCodeEditor ? 3 : 6}
                    className="form-textarea"
                    placeholder={
                      showCodeEditor
                        ? 'Explain your algorithm logic, edge cases, and time/space complexity...'
                        : 'Write your structured answer here (min 5 chars)...'
                    }
                    value={answer}
                    onChange={(e) => setAnswer(e.target.value)}
                    required={!showCodeEditor}
                  />
                </div>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={submitting || (answer.trim().length < 5 && (!showCodeEditor || codeValue.trim().length < 5))}
                >
                  {submitting ? 'Evaluating...' : 'Submit Answer'}
                </button>
              </form>
            )}
          </div>

          <div className="card card-pastel-sky">
            <h2 className="card-title">Evaluation Feedback</h2>
            {!ev ? (
              <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem' }}>
                Submit your answer to receive semantic concept feedback, rubric scores, complexity/code review, and a suggested stronger answer.
              </p>
            ) : (
              <div>
                <div style={{ fontSize: '1.35rem', fontWeight: 800, color: 'var(--royal-indigo)', marginBottom: '0.75rem' }}>
                  Score: {currentQ.score} / 100
                </div>
                <div style={{ marginBottom: '0.85rem' }}>
                  <CategoryBarChart
                    title="Answer Rubric Breakdown"
                    data={[
                      { label: 'Correctness', value: ev.rubric.correctness, color: CHART_COLORS.purple },
                      { label: 'Relevance', value: ev.rubric.relevance, color: CHART_COLORS.indigo },
                      { label: 'Clarity', value: ev.rubric.clarity, color: CHART_COLORS.emerald },
                      { label: 'Completeness', value: ev.rubric.completeness, color: CHART_COLORS.navy },
                    ]}
                    primaryLabel="Rubric Score"
                    maxDomain={100}
                    height={190}
                    summaryText={`Correctness ${ev.rubric.correctness}, Relevance ${ev.rubric.relevance}, Clarity ${ev.rubric.clarity}, Completeness ${ev.rubric.completeness}.`}
                  />
                </div>
                <div className="report-grid-boxes">
                  <div className="report-box report-box-mint">
                    <strong>Strengths &amp; Correct Concepts</strong>
                    <ul style={{ margin: '0.35rem 0 0', paddingLeft: '1.1rem' }}>
                      {(ev.correct_concepts?.length ? ev.correct_concepts : ev.strengths || []).map((s, idx) => (
                        <li key={idx}>{s}</li>
                      ))}
                    </ul>
                  </div>
                  {(ev.partially_correct_concepts?.length > 0 || ev.improvements?.length > 0) && (
                    <div className="report-box report-box-amber">
                      <strong>Improvements &amp; Partial Concepts</strong>
                      <ul style={{ margin: '0.35rem 0 0', paddingLeft: '1.1rem' }}>
                        {[...(ev.partially_correct_concepts || []), ...(ev.improvements || [])].map((imp, idx) => (
                          <li key={idx}>{imp}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(ev.missing_or_incorrect_concepts || []).length > 0 && (
                    <div className="report-box report-box-rose">
                      <strong>Incorrect / Missing Concepts</strong>
                      <ul style={{ margin: '0.35rem 0 0', paddingLeft: '1.1rem' }}>
                        {ev.missing_or_incorrect_concepts.map((m, idx) => (
                          <li key={idx}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {codeEv && (
                    <div className="report-box report-box-lavender">
                      <strong>Code Review ({codeEv.code_review_score}/100 • Reviewed, Not Executed)</strong>
                      <p style={{ margin: '0.35rem 0 0', fontSize: '0.84rem' }}>
                        {codeEv.algorithm_correctness} • Time: {codeEv.time_complexity} • Space: {codeEv.space_complexity}
                      </p>
                    </div>
                  )}
                  <div className="report-box report-box-sky">
                    <strong>Suggested Answer</strong>
                    <div style={{ marginTop: '0.35rem' }}>
                      <FormattedContent text={ev.suggested_answer} compact />
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

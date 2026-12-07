import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import AutocompleteInput from '../components/AutocompleteInput';
import {
  CategoryBarChart,
  CHART_COLORS,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import { SkeletonBlock } from '../components/LoadingSkeleton';
import PageHeader from '../components/PageHeader';
import { TARGET_ROLES } from '../data/profileSuggestions';
import { getInterviewHistory, startInterview } from '../services/api';

export default function InterviewTrainerPage() {
  const navigate = useNavigate();
  const [role, setRole] = useState('Backend Python Developer');
  const [category, setCategory] = useState('technical');
  const [difficulty, setDifficulty] = useState('intermediate');
  const [numQuestions, setNumQuestions] = useState(3);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    getInterviewHistory()
      .then((list) => setHistory(list || []))
      .catch((err) => setError(err.message || 'Unable to load interview history.'))
      .finally(() => setLoading(false));
  }, []);

  const handleStart = async (e) => {
    e.preventDefault();
    if (starting || !role.trim()) return;
    setError('');
    setStarting(true);
    try {
      const session = await startInterview({
        jobRole: role.trim(),
        interviewType: category,
        difficulty,
        numQuestions: Number(numQuestions),
      });
      navigate('/mock-interview', { state: { session } });
    } catch (err) {
      setError(err.message || 'Unable to start interview session.');
    } finally {
      setStarting(false);
    }
  };

  const scoredSessions = [...history]
    .filter((s) => s.overall_score !== null && s.overall_score !== undefined)
    .reverse();

  const sessionHistoryData = scoredSessions.map((s, idx) => ({
    label: `#${idx + 1} ${s.interview_type.toUpperCase()}`,
    score: Number(s.overall_score),
  }));

  const categoryTotals = {};
  scoredSessions.forEach((s) => {
    const key = String(s.interview_type || 'other').toUpperCase();
    if (!categoryTotals[key]) categoryTotals[key] = { sum: 0, count: 0 };
    categoryTotals[key].sum += Number(s.overall_score);
    categoryTotals[key].count += 1;
  });
  const categoryChartData = Object.entries(categoryTotals).map(([label, agg]) => ({
    label,
    value: Math.round(agg.sum / agg.count),
    color: CHART_COLORS.indigo,
  }));

  const rubricSums = { correctness: 0, relevance: 0, clarity: 0, completeness: 0 };
  let rubricCount = 0;
  history.forEach((s) => {
    (s.questions || []).forEach((q) => {
      const rub = q?.evaluation?.rubric;
      if (rub) {
        rubricSums.correctness += Number(rub.correctness || 0);
        rubricSums.relevance += Number(rub.relevance || 0);
        rubricSums.clarity += Number(rub.clarity || 0);
        rubricSums.completeness += Number(rub.completeness || 0);
        rubricCount += 1;
      }
    });
  });
  const rubricAvgData =
    rubricCount > 0
      ? [
          { label: 'Correctness', value: Math.round(rubricSums.correctness / rubricCount), color: CHART_COLORS.purple },
          { label: 'Relevance', value: Math.round(rubricSums.relevance / rubricCount), color: CHART_COLORS.indigo },
          { label: 'Clarity', value: Math.round(rubricSums.clarity / rubricCount), color: CHART_COLORS.emerald },
          { label: 'Completeness', value: Math.round(rubricSums.completeness / rubricCount), color: CHART_COLORS.navy },
        ]
      : [];

  const improvementDelta =
    scoredSessions.length >= 2
      ? Number(scoredSessions[scoredSessions.length - 1].overall_score) -
        Number(scoredSessions[0].overall_score)
      : null;

  return (
    <div>
      <PageHeader
        title="Interview Trainer"
        subtitle="Configure a technical, HR, behavioral, or DSA mock interview session."
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
        <TrendLineChart
          title="Interview Score History"
          subtitle={
            improvementDelta !== null
              ? `Session-wise improvement: ${improvementDelta >= 0 ? `+${improvementDelta}` : improvementDelta} pts from first scored session`
              : 'Chronological scores across completed mock interviews'
          }
          data={sessionHistoryData}
          seriesLabel="Session Score"
          xLabel="Session"
          yLabel="Score"
          emptyMessage="Complete a mock interview session to track score improvements."
          summaryText={
            sessionHistoryData.length > 0
              ? `${sessionHistoryData.length} scored session(s); latest score ${sessionHistoryData[sessionHistoryData.length - 1].score}/100.`
              : 'No scored interview sessions yet.'
          }
        />
        <CategoryBarChart
          title="Category-Wise Performance"
          subtitle="Average score by interview category"
          data={categoryChartData}
          primaryLabel="Average Score"
          maxDomain={100}
          yLabel="Score"
          emptyMessage="Score at least one session to compare categories."
          summaryText={
            categoryChartData.length > 0
              ? categoryChartData.map((c) => `${c.label}: ${c.value}/100`).join(', ')
              : 'No category averages available yet.'
          }
        />
      </div>

      <div style={{ marginBottom: '1.25rem' }}>
        <CategoryBarChart
          title="Strengths & Improvement Dimensions"
          subtitle={`Average rubric scores across ${rubricCount} evaluated answer(s)`}
          data={rubricAvgData}
          layout="vertical"
          primaryLabel="Average Score"
          maxDomain={100}
          height={220}
          emptyMessage="Submit answers in a mock interview to see rubric strengths and weak areas."
          summaryText={
            rubricAvgData.length > 0
              ? rubricAvgData.map((d) => `${d.label} ${d.value}/100`).join(', ')
              : 'No evaluated answers yet.'
          }
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Configure Practice Session</h2>
          <form onSubmit={handleStart}>
            <div className="form-group">
              <label className="form-label" htmlFor="int-role">Target Job Role</label>
              <AutocompleteInput
                id="int-role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                suggestions={TARGET_ROLES}
                required
              />
            </div>

            <div className="grid-3">
              <div className="form-group">
                <label className="form-label" htmlFor="int-cat">Category</label>
                <select id="int-cat" className="form-select" value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="technical">Technical</option>
                  <option value="dsa">DSA</option>
                  <option value="hr">HR</option>
                  <option value="behavioral">Behavioral</option>
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="int-diff">Difficulty</label>
                <select id="int-diff" className="form-select" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="int-count">Questions</label>
                <select id="int-count" className="form-select" value={numQuestions} onChange={(e) => setNumQuestions(Number(e.target.value))}>
                  <option value={3}>3 Questions</option>
                  <option value={5}>5 Questions</option>
                </select>
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={starting}>
              {starting ? 'Generating Questions...' : 'Start Mock Interview'}
            </button>
          </form>
        </div>

        <div className="card">
          <h2 className="card-title">Past Interview Sessions ({history.length})</h2>
          {loading ? (
            <div role="status" aria-label="Loading sessions" aria-busy="true" style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              <SkeletonBlock width="100%" height="50px" />
              <SkeletonBlock width="100%" height="50px" />
            </div>
          ) : history.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
              No interview sessions yet.
            </p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {history.map((s) => (
                <li
                  key={s.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '0.65rem 0.85rem',
                    background: 'var(--bg-light)',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>
                      {s.job_role} ({s.interview_type})
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {s.difficulty} • {s.status} {s.overall_score !== null ? `• Score: ${s.overall_score}/100` : ''}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ padding: '0.35rem 0.7rem', fontSize: '0.8rem' }}
                    onClick={() => navigate('/mock-interview', { state: { session: s } })}
                  >
                    Open
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

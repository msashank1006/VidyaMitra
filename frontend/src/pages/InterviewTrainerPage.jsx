import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileText, Mic, ShieldAlert, Trash2, Video } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import AutocompleteInput from '../components/AutocompleteInput';
import {
  CategoryBarChart,
  CHART_COLORS,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import { TARGET_ROLES } from '../data/profileSuggestions';
import { deleteInterviewSession, getInterviewHistory, startInterview } from '../services/api';

const INTERVIEW_MODES = [
  {
    id: 'text',
    title: 'Text Interview',
    badge: 'Standard',
    cardTone: 'mode-card--lavender',
    iconBg: 'linear-gradient(135deg, #8B5CF6, #312E81)',
    icon: FileText,
    desc: 'Classic typed Q&A mock interview with instant rubric feedback per question.',
    reqs: 'Browser only • No camera or microphone required',
  },
  {
    id: 'voice',
    title: 'AI Voice Interview',
    badge: 'Audio + STT',
    cardTone: 'mode-card--mint',
    iconBg: 'linear-gradient(135deg, #22D3EE, #0F766E)',
    icon: Mic,
    desc: 'Speak your answers naturally with AI question narration, Groq Whisper transcription, and speech analytics.',
    reqs: 'Microphone required • Camera optional/not used',
  },
  {
    id: 'proctored_video',
    title: 'AI Proctored Video Interview',
    badge: 'Full Simulation',
    cardTone: 'mode-card--peach',
    iconBg: 'linear-gradient(135deg, #FB923C, #7C3AED)',
    icon: Video,
    desc: 'Realistic placement simulation with camera positioning, guided room check, fullscreen, and browser monitoring.',
    reqs: 'Camera, Microphone & Fullscreen required',
  },
];

export default function InterviewTrainerPage() {
  const navigate = useNavigate();
  const [interviewMode, setInterviewMode] = useState('text');
  const [role, setRole] = useState('Backend Python Developer');
  const [category, setCategory] = useState('technical');
  const [difficulty, setDifficulty] = useState('intermediate');
  const [numQuestions, setNumQuestions] = useState(3);
  const [durationMinutes, setDurationMinutes] = useState(15);
  const [language, setLanguage] = useState('en');
  const [useResume, setUseResume] = useState(false);
  const [jobDescription, setJobDescription] = useState('');
  const [enableFollowup, setEnableFollowup] = useState(false);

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
        interviewMode,
        durationMinutes: Number(durationMinutes),
        language,
        useResume,
        jobDescription: jobDescription.trim(),
        enableFollowup,
      });
      if (interviewMode === 'text') {
        navigate('/mock-interview', { state: { session } });
      } else {
        navigate('/interview-setup', { state: { session } });
      }
    } catch (err) {
      setError(err.message || 'Unable to start interview session.');
    } finally {
      setStarting(false);
    }
  };

  const handleDeleteSession = async (sessionId) => {
    setError('');
    try {
      await deleteInterviewSession(sessionId);
      setHistory((prev) => prev.filter((s) => s.id !== sessionId));
    } catch (err) {
      setError(err.message || 'Unable to delete interview record.');
    }
  };

  const scoredSessions = [...history]
    .filter((s) => s.overall_score !== null && s.overall_score !== undefined)
    .reverse();

  const sessionHistoryData = scoredSessions.map((s, idx) => ({
    label: `#${idx + 1} ${(s.category_label || s.interview_type).toUpperCase()}`,
    score: Number(s.overall_score),
  }));

  const categoryTotals = {};
  scoredSessions.forEach((s) => {
    const key = String(s.category_label || s.interview_type || 'other').toUpperCase();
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
      <AuroraPageHeader
        title="Interview Trainer"
        subtitle="Practice in Text, AI Voice, or Proctored Video mode with GroqCloud evaluation and speech analytics."
        badge="AI Interview Studio"
        theme="indigo"
        illustration="interview"
        stats={[
          { label: 'Sessions', value: history.length },
          { label: 'Scored', value: scoredSessions.length },
        ]}
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      {/* Mode Selection Cards */}
      <div className="interview-mode-grid" role="radiogroup" aria-label="Interview Mode">
        {INTERVIEW_MODES.map((m) => {
          const Icon = m.icon;
          const isSelected = interviewMode === m.id;
          return (
            <button
              key={m.id}
              type="button"
              role="radio"
              aria-checked={isSelected}
              className={`interview-mode-card card-interactive ${m.cardTone} ${isSelected ? 'selected' : ''}`}
              onClick={() => setInterviewMode(m.id)}
            >
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.65rem' }}>
                  <span className="stat-icon" style={{ background: m.iconBg, color: '#ffffff', border: 'none' }}>
                    <Icon size={20} />
                  </span>
                  <span className={`badge ${isSelected ? 'badge-purple' : 'badge-info'}`}>{m.badge}</span>
                </div>
                <h2 className="card-title" style={{ marginBottom: '0.35rem' }}>{m.title}</h2>
                <p style={{ margin: 0, fontSize: '0.86rem', color: 'var(--text-secondary)' }}>{m.desc}</p>
              </div>
              <div style={{ fontSize: '0.76rem', color: 'var(--royal-indigo)', fontWeight: 600 }}>
                {m.reqs}
              </div>
            </button>
          );
        })}
      </div>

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
        <div className="card card-pastel-lavender">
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
                  <option value="mixed">Mixed</option>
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
                  <option value={8}>8 Questions</option>
                </select>
              </div>
            </div>

            {interviewMode !== 'text' && (
              <>
                <div className="grid-2">
                  <div className="form-group">
                    <label className="form-label" htmlFor="int-duration">Duration</label>
                    <select id="int-duration" className="form-select" value={durationMinutes} onChange={(e) => setDurationMinutes(Number(e.target.value))}>
                      <option value={10}>10 Minutes</option>
                      <option value={15}>15 Minutes</option>
                      <option value={20}>20 Minutes</option>
                      <option value={30}>30 Minutes</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="int-lang">Answer Language</label>
                    <select id="int-lang" className="form-select" value={language} onChange={(e) => setLanguage(e.target.value)}>
                      <option value="en">English (en)</option>
                      <option value="hi">Hindi (hi)</option>
                      <option value="ta">Tamil (ta)</option>
                      <option value="te">Telugu (te)</option>
                      <option value="kn">Kannada (kn)</option>
                    </select>
                  </div>
                </div>

                <div className="form-group">
                  <label className="form-label" htmlFor="int-jd">Optional Job Description Context</label>
                  <textarea
                    id="int-jd"
                    rows={2}
                    className="form-textarea"
                    placeholder="Paste optional role requirements or key skills..."
                    value={jobDescription}
                    onChange={(e) => setJobDescription(e.target.value)}
                  />
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem', marginBottom: '1rem', fontSize: '0.86rem' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', cursor: 'pointer' }}>
                    <input type="checkbox" checked={useResume} onChange={(e) => setUseResume(e.target.checked)} />
                    <span>Include questions tailored to my latest uploaded resume</span>
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', cursor: 'pointer' }}>
                    <input type="checkbox" checked={enableFollowup} onChange={(e) => setEnableFollowup(e.target.checked)} />
                    <span>Allow adaptive follow-up questions based on spoken answers</span>
                  </label>
                </div>
              </>
            )}

            <button type="submit" className="btn btn-primary" disabled={starting}>
              {starting
                ? 'Generating Questions...'
                : interviewMode === 'text'
                  ? 'Start Mock Interview'
                  : 'Continue to Instructions & System Check'}
            </button>

            {interviewMode === 'proctored_video' && (
              <p style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.65rem', marginBottom: 0, display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                <ShieldAlert size={14} />
                <span>Educational simulator only — monitoring observations never affect academic or technical scores.</span>
              </p>
            )}
          </form>
        </div>

        <div className="card card-pastel-sky">
          <h2 className="card-title">Past Interview Sessions ({history.length})</h2>
          {loading ? (
            <p style={{ color: 'var(--text-muted)' }}>Loading sessions...</p>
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
                    gap: '0.6rem',
                    padding: '0.7rem 0.85rem',
                    background: 'var(--ice-white)',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem', display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                      <span>{s.job_role} ({s.category_label || s.interview_type})</span>
                      <span className="badge badge-purple" style={{ fontSize: '0.68rem' }}>
                        {s.interview_mode === 'proctored_video' ? 'Video' : s.interview_mode === 'voice' ? 'Voice' : 'Text'}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {s.difficulty} • {s.lifecycle_status || s.status} {s.overall_score !== null ? `• Score: ${s.overall_score}/100` : ''}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: '0.4rem', flexShrink: 0 }}>
                    {s.interview_mode === 'text' ? (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ padding: '0.35rem 0.7rem', fontSize: '0.8rem' }}
                        onClick={() => navigate('/mock-interview', { state: { session: s } })}
                      >
                        Open
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ padding: '0.35rem 0.7rem', fontSize: '0.8rem' }}
                        onClick={() =>
                          navigate(
                            s.lifecycle_status === 'completed' ? '/interview-report' : '/interview-setup',
                            { state: { session: s } }
                          )
                        }
                      >
                        {s.lifecycle_status === 'completed' ? 'Report' : 'Resume'}
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: '0.35rem 0.55rem', color: 'var(--danger)' }}
                      onClick={() => handleDeleteSession(s.id)}
                      aria-label={`Delete session ${s.id}`}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

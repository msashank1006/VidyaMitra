import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import AutocompleteInput from '../components/AutocompleteInput';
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

  return (
    <div>
      <PageHeader
        title="Interview Trainer"
        subtitle="Configure a technical, HR, behavioral, or DSA mock interview session."
      />

      {error && (
        <div role="alert" className="card" style={{ borderColor: '#fecaca', background: '#fef2f2', color: '#b91c1c', marginBottom: '1rem' }}>
          {error}
        </div>
      )}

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

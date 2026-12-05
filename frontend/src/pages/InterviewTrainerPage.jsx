import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function InterviewTrainerPage() {
  const navigate = useNavigate();
  const [role, setRole] = useState('Python Backend Developer');
  const [category, setCategory] = useState('technical');
  const [difficulty, setDifficulty] = useState('intermediate');

  const handleStart = (e) => {
    e.preventDefault();
    navigate('/mock-interview');
  };

  return (
    <div>
      <PageHeader
        title="Interview Trainer"
        subtitle="Configure a technical or HR mock interview session tailored to your target role."
      />

      <ModuleNotice message="Question generation and answer evaluation via GroqCloud will be connected in Phase 15." />

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Configure Practice Session</h2>
          <form onSubmit={handleStart}>
            <div className="form-group">
              <label className="form-label" htmlFor="int-role">Target Job Role</label>
              <input
                id="int-role"
                className="form-input"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              />
            </div>

            <div className="grid-2">
              <div className="form-group">
                <label className="form-label" htmlFor="int-cat">Interview Type</label>
                <select
                  id="int-cat"
                  className="form-select"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                >
                  <option value="technical">Technical Interview</option>
                  <option value="hr">HR / Behavioral Interview</option>
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="int-diff">Difficulty</label>
                <select
                  id="int-diff"
                  className="form-select"
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value)}
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </div>
            </div>

            <button type="submit" className="btn btn-primary">
              Open Mock Interview Session (Preview)
            </button>
          </form>
        </div>

        <div className="card">
          <h2 className="card-title">Past Interview Sessions</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            No completed sessions yet. Your past scores and feedback history will load from SQLite.
          </p>
        </div>
      </div>
    </div>
  );
}

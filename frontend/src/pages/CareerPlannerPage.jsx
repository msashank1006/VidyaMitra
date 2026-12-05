import { useState } from 'react';
import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function CareerPlannerPage() {
  const [targetRole, setTargetRole] = useState('');
  const [timeframe, setTimeframe] = useState('3-months');

  return (
    <div>
      <PageHeader
        title="Career Planner"
        subtitle="Generate personalized career recommendations and structured preparation roadmaps."
        action={
          <Link to="/learning-roadmap" className="btn btn-secondary">
            View Learning Roadmap
          </Link>
        }
      />

      <ModuleNotice message="Career recommendations and roadmap generation via GroqCloud will be connected in Phase 16." />

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Roadmap Inputs</h2>
          <div className="form-group">
            <label className="form-label" htmlFor="cp-role">Target Career Role</label>
            <input
              id="cp-role"
              className="form-input"
              placeholder="e.g., Generative AI Engineer"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="cp-time">Preparation Timeframe</label>
            <select
              id="cp-time"
              className="form-select"
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
            >
              <option value="1-month">1 Month</option>
              <option value="3-months">3 Months</option>
              <option value="6-months">6 Months</option>
            </select>
          </div>

          <button type="button" className="btn btn-primary" disabled={!targetRole.trim()}>
            Generate Career Roadmap (Backend Pending)
          </button>
        </div>

        <div className="card">
          <h2 className="card-title">Saved Career Plans</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            No career plans generated yet. Saved roadmaps will load from SQLite.
          </p>
        </div>
      </div>
    </div>
  );
}

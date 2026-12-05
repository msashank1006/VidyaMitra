import { useState } from 'react';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function SkillGapAnalyzerPage() {
  const [targetRole, setTargetRole] = useState('');

  return (
    <div>
      <PageHeader
        title="Skill Gap Analyzer"
        subtitle="Compare your demonstrated resume skills against target job role requirements."
      />

      <ModuleNotice message="Skill normalization, job requirement comparison, and learning priority generation will be implemented in Phase 11." />

      <div className="card" style={{ marginBottom: '1.25rem', maxWidth: '640px' }}>
        <div className="form-group">
          <label className="form-label" htmlFor="gap-role">Select Target Job Role</label>
          <select
            id="gap-role"
            className="form-select"
            value={targetRole}
            onChange={(e) => setTargetRole(e.target.value)}
          >
            <option value="">-- Choose a target role --</option>
            <option value="python-backend">Python Backend Developer</option>
            <option value="fullstack">Full Stack Web Developer</option>
            <option value="ai-engineer">Generative AI / ML Engineer</option>
            <option value="data-analyst">Data Analyst</option>
          </select>
        </div>
        <button type="button" className="btn btn-primary" disabled={!targetRole}>
          Compare Skills (Backend Pending)
        </button>
      </div>

      <div className="grid-3">
        <div className="card">
          <h2 className="card-title">Matched Skills</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: 0 }}>
            Skills demonstrated in your resume that match the target role will appear here.
          </p>
        </div>
        <div className="card">
          <h2 className="card-title">Skills Not Demonstrated</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: 0 }}>
            Unmentioned skills requiring evidence or learning will appear here.
          </p>
        </div>
        <div className="card">
          <h2 className="card-title">Suggested Projects &amp; Next Steps</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: 0 }}>
            Prioritized project recommendations will appear after analysis.
          </p>
        </div>
      </div>
    </div>
  );
}

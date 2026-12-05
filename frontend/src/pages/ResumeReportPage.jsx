import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function ResumeReportPage() {
  return (
    <div>
      <PageHeader
        title="Resume Evaluation Report"
        subtitle="Structured breakdown of extracted resume details, rubric scores, and improvement actions."
        action={
          <Link to="/resume-evaluator" className="btn btn-primary">
            Evaluate Another Resume
          </Link>
        }
      />

      <ModuleNotice message="No evaluation report loaded. Real reports from GET /api/resumes/{id}/report will render here in Phase 10." />

      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <div className="card">
          <div className="stat-label">Overall Rubric Score</div>
          <div className="stat-value">— / 100</div>
          <span className="badge badge-purple">Awaiting Evaluation</span>
        </div>
        <div className="card">
          <div className="stat-label">Detected Skills</div>
          <div className="stat-value">—</div>
          <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>Extracted from resume text</span>
        </div>
        <div className="card">
          <div className="stat-label">Target Role Alignment</div>
          <div className="stat-value">—</div>
          <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>Based on role criteria</span>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Strengths &amp; Weaknesses</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            Upload and analyze a resume to view evidence-based strengths, weaknesses, and missing sections.
          </p>
        </div>
        <div className="card">
          <h2 className="card-title">Recommended Actions</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            AI-generated improvement suggestions will appear here separately from extracted resume facts.
          </p>
        </div>
      </div>
    </div>
  );
}

import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { listResumeReports } from '../services/api';

export default function ResumeReportPage() {
  const location = useLocation();
  const [reports, setReports] = useState([]);
  const [selected, setSelected] = useState(location.state?.reportRecord || null);
  const [loading, setLoading] = useState(!location.state?.reportRecord);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    listResumeReports()
      .then((list) => {
        if (!active) return;
        setReports(list || []);
        if (!selected && list?.length) {
          setSelected(list[0]);
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load evaluation reports.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selected]);

  if (loading) {
    return (
      <div>
        <PageHeader title="Resume Evaluation Report" subtitle="Loading evaluation reports..." />
        <div className="card">Loading...</div>
      </div>
    );
  }

  const r = selected?.report;

  return (
    <div>
      <PageHeader
        title="Resume Evaluation Report"
        subtitle="Structured AI evaluation grounded in your uploaded resume text."
        action={
          <Link to="/resume-evaluator" className="btn btn-primary">
            Evaluate Another Resume
          </Link>
        }
      />

      {error && (
        <div role="alert" className="card" style={{ borderColor: '#fecaca', background: '#fef2f2', color: '#b91c1c', marginBottom: '1rem' }}>
          {error}
        </div>
      )}

      {!selected || !r ? (
        <div className="card">
          <h2 className="card-title">No Evaluation Reports Yet</h2>
          <p style={{ color: 'var(--text-muted)', marginBottom: '1rem' }}>
            Upload a PDF or DOCX resume and click <strong>Evaluate</strong> to generate your report.
          </p>
          <Link to="/resume-evaluator" className="btn btn-primary">
            Go to Resume Evaluator
          </Link>
        </div>
      ) : (
        <>
          {reports.length > 1 && (
            <div className="card" style={{ marginBottom: '1.25rem' }}>
              <label className="form-label" htmlFor="report-select">Select Saved Report</label>
              <select
                id="report-select"
                className="form-select"
                value={selected.id}
                onChange={(e) => {
                  const found = reports.find((item) => item.id === Number(e.target.value));
                  if (found) setSelected(found);
                }}
              >
                {reports.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.original_filename} — {item.target_role} ({item.overall_score}/100)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
            <div className="card">
              <div className="stat-label">Overall Rubric Score</div>
              <div className="stat-value">{r.overall_score} / 100</div>
              <span className="badge badge-purple">Model: {selected.model_used}</span>
            </div>
            <div className="card">
              <div className="stat-label">Target Role</div>
              <div className="stat-value" style={{ fontSize: '1.15rem' }}>{selected.target_role}</div>
              <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                {r.target_role_alignment}
              </span>
            </div>
            <div className="card">
              <div className="stat-label">ATS Compatibility Estimate</div>
              <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', margin: '0.4rem 0 0' }}>
                {r.ats_compatibility_estimate}
              </p>
            </div>
          </div>

          <div className="card" style={{ marginBottom: '1.25rem' }}>
            <h2 className="card-title">Rubric Breakdown</h2>
            <div className="grid-4">
              {Object.entries(r.rubric_breakdown || {}).map(([key, val]) => (
                <div key={key} style={{ padding: '0.6rem', background: 'var(--bg-light)', borderRadius: 'var(--radius-sm)' }}>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', textTransform: 'capitalize' }}>
                    {key.replaceAll('_', ' ')}
                  </div>
                  <div style={{ fontWeight: 700, fontSize: '1.1rem' }}>{val}/100</div>
                </div>
              ))}
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <div className="card">
              <h2 className="card-title">Strengths</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.strengths.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
            <div className="card">
              <h2 className="card-title">Weaknesses &amp; Missing Information</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.weaknesses.map((w, i) => <li key={`w-${i}`}>{w}</li>)}
                {r.missing_information.map((m, i) => <li key={`m-${i}`}><em>Missing:</em> {m}</li>)}
              </ul>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <div className="card">
              <h2 className="card-title">Extracted Skills</h2>
              <p style={{ fontSize: '0.88rem' }}><strong>Technical:</strong> {r.technical_skills.join(', ') || 'None detected'}</p>
              <p style={{ fontSize: '0.88rem', marginBottom: 0 }}><strong>Soft:</strong> {r.soft_skills.join(', ') || 'None detected'}</p>
            </div>
            <div className="card">
              <h2 className="card-title">Suggested Resume Summary</h2>
              <p style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', margin: 0 }}>{r.suggested_summary}</p>
            </div>
          </div>

          <div className="card">
            <h2 className="card-title">Improvement Suggestions &amp; Recommended Actions</h2>
            <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
              {r.formatting_recommendations.map((x, i) => <li key={`f-${i}`}>{x}</li>)}
              {r.grammar_and_clarity.map((x, i) => <li key={`g-${i}`}>{x}</li>)}
              {r.improvement_suggestions.map((x, i) => <li key={`s-${i}`}>{x}</li>)}
              {r.recommended_actions.map((x, i) => <li key={`a-${i}`}><strong>Action:</strong> {x}</li>)}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { UploadCloud } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function ResumeEvaluatorPage() {
  const [selectedFile, setSelectedFile] = useState(null);
  const [targetRole, setTargetRole] = useState('');

  return (
    <div>
      <PageHeader
        title="AI Resume Evaluator"
        subtitle="Upload a PDF or DOCX resume for text extraction and structured GroqCloud evaluation."
        action={
          <Link to="/resume-report" className="btn btn-secondary">
            View Report Page
          </Link>
        }
      />

      <ModuleNotice message="File validation, PDF/DOCX extraction, and GroqCloud evaluation will be connected in Phases 9–10." />

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Upload Resume</h2>
          <div
            style={{
              border: '2px dashed var(--border-color)',
              borderRadius: 'var(--radius-md)',
              padding: '2rem 1rem',
              textAlign: 'center',
              marginBottom: '1rem',
              background: 'var(--bg-light)',
            }}
          >
            <UploadCloud size={32} color="var(--purple-600)" style={{ marginBottom: '0.5rem' }} />
            <p style={{ margin: '0 0 0.75rem', fontSize: '0.92rem', color: 'var(--text-secondary)' }}>
              Supported formats: <strong>PDF</strong> and <strong>DOCX</strong>
            </p>
            <input
              type="file"
              accept=".pdf,.docx"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
            />
            {selectedFile && (
              <p style={{ marginTop: '0.75rem', fontSize: '0.86rem', color: 'var(--navy-900)' }}>
                Selected: <strong>{selectedFile.name}</strong>
              </p>
            )}
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="eval-role">Target Job Role (Optional)</label>
            <input
              id="eval-role"
              className="form-input"
              placeholder="e.g., Full Stack Developer"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
            />
          </div>

          <button type="button" className="btn btn-primary" disabled={!selectedFile}>
            Analyze Resume (Backend Pending)
          </button>
        </div>

        <div className="card">
          <h2 className="card-title">Evaluation Dimensions</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Once connected, your resume will be evaluated transparently across:
          </p>
          <ul style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', lineHeight: 1.85, paddingLeft: '1.2rem' }}>
            <li>Resume completeness &amp; structure</li>
            <li>Skills relevance &amp; target-role alignment</li>
            <li>Project &amp; experience descriptions</li>
            <li>Education information &amp; clarity</li>
            <li>Actionable improvement suggestions</li>
          </ul>
        </div>
      </div>
    </div>
  );
}

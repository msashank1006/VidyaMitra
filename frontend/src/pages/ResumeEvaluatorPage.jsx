import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { UploadCloud, FileText, Trash2, Eye, Sparkles, Bot } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import { TrendLineChart } from '../components/charts/AnalyticsCharts';
import { SkeletonBlock } from '../components/LoadingSkeleton';
import {
  analyzeResume,
  deleteResume,
  getResumeDetail,
  indexResumeForAssistant,
  listResumeReports,
  listResumes,
  uploadResume,
} from '../services/api';

const MAX_SIZE_BYTES = 5 * 1024 * 1024;

export default function ResumeEvaluatorPage() {
  const navigate = useNavigate();
  const [selectedFile, setSelectedFile] = useState(null);
  const [targetRole, setTargetRole] = useState('');
  const [analyzingId, setAnalyzingId] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [resumes, setResumes] = useState([]);
  const [reports, setReports] = useState([]);
  const [activePreview, setActivePreview] = useState(null);
  const [loadingList, setLoadingList] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [indexForAssistant, setIndexForAssistant] = useState(true);
  const [indexingId, setIndexingId] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const loadResumes = useCallback(async () => {
    setLoadingList(true);
    try {
      const [data, reportList] = await Promise.all([
        listResumes(),
        listResumeReports().catch(() => []),
      ]);
      setResumes(data || []);
      setReports(Array.isArray(reportList) ? reportList : []);
    } catch (err) {
      setError(err.message || 'Unable to load resume history.');
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadResumes();
  }, [loadResumes]);

  const validateAndSelect = (file) => {
    setError('');
    setSuccess('');
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const lower = file.name.toLowerCase();
    if (!lower.endsWith('.pdf') && !lower.endsWith('.docx')) {
      setError('Only PDF and DOCX files are supported.');
      return;
    }
    if (file.size === 0) {
      setError('Selected file is empty.');
      return;
    }
    if (file.size > MAX_SIZE_BYTES) {
      setError('File size exceeds the 5 MB limit.');
      return;
    }
    setSelectedFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile || uploading) return;
    setError('');
    setSuccess('');
    setUploading(true);
    try {
      const uploaded = await uploadResume(selectedFile, { indexForAssistant });
      setActivePreview(uploaded);
      setSelectedFile(null);
      setSuccess(
        indexForAssistant
          ? `Extracted and indexed "${uploaded.original_filename}" for AI Career Assistant.`
          : `Extracted text from "${uploaded.original_filename}" successfully.`
      );
      await loadResumes();
    } catch (err) {
      setError(err.message || 'Resume upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handlePreview = async (resumeId) => {
    setError('');
    try {
      const detail = await getResumeDetail(resumeId);
      setActivePreview(detail);
    } catch (err) {
      setError(err.message || 'Unable to load resume preview.');
    }
  };

  const handleDelete = async (resumeId) => {
    setError('');
    setSuccess('');
    try {
      await deleteResume(resumeId);
      if (activePreview?.id === resumeId) {
        setActivePreview(null);
      }
      setSuccess('Resume deleted.');
      await loadResumes();
    } catch (err) {
      setError(err.message || 'Unable to delete resume.');
    }
  };

  const handleChatWithResume = async (resumeId) => {
    if (indexingId) return;
    setError('');
    setIndexingId(resumeId);
    try {
      await indexResumeForAssistant(resumeId);
      navigate('/assistant', { state: { mode: 'resume', resumeId } });
    } catch (err) {
      setError(err.message || 'Unable to prepare resume for AI Assistant.');
    } finally {
      setIndexingId(null);
    }
  };

  const handleAnalyze = async (resumeId) => {
    if (analyzingId) return;
    setError('');
    setSuccess('');
    setAnalyzingId(resumeId);
    try {
      const record = await analyzeResume(resumeId, targetRole);
      navigate('/resume-report', { state: { reportRecord: record } });
    } catch (err) {
      setError(err.message || 'AI evaluation failed.');
    } finally {
      setAnalyzingId(null);
    }
  };

  return (
    <div>
      <AuroraPageHeader
        title="Resume Evaluator"
        subtitle="Upload your PDF or DOCX resume (max 5 MB) for structured rubric evaluation and ATS readability feedback."
        badge="AI Resume Scanner"
        theme="purple"
        illustration="resume"
        stats={[
          { label: 'Uploaded Resumes', value: resumes.length },
          { label: 'Evaluations', value: reports.length },
        ]}
      />

      {success && (
        <div role="status" className="alert-banner alert-success">
          {success}
        </div>
      )}

      {error && (
        <div role="alert" className="alert-banner alert-error">
          {error}
        </div>
      )}

      <div className="grid-2" style={{ marginBottom: '1.5rem' }}>
        <div className="card card-pastel-lavender">
          <h2 className="card-title">Upload Resume (PDF / DOCX)</h2>
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              validateAndSelect(e.dataTransfer.files?.[0] || null);
            }}
            style={{
              border: `2px dashed ${dragging ? 'var(--electric-purple)' : 'rgba(139, 92, 246, 0.35)'}`,
              borderRadius: 'var(--radius-md)',
              padding: '2rem 1rem',
              textAlign: 'center',
              marginBottom: '1rem',
              background: dragging ? 'var(--soft-lavender)' : 'var(--ice-white)',
              transition: 'border-color 180ms ease, background 180ms ease',
            }}
          >
            <UploadCloud size={32} color="var(--purple-600)" style={{ marginBottom: '0.5rem' }} />
            <p style={{ margin: '0 0 0.75rem', fontSize: '0.92rem', color: 'var(--text-secondary)' }}>
              Drag &amp; drop or select a <strong>PDF</strong> or <strong>DOCX</strong> (max 5 MB)
            </p>
            <input
              aria-label="Resume file"
              type="file"
              accept=".pdf,.docx"
              onChange={(e) => validateAndSelect(e.target.files?.[0] || null)}
            />
            {selectedFile && (
              <p style={{ marginTop: '0.75rem', fontSize: '0.86rem', color: 'var(--navy-900)' }}>
                Selected: <strong>{selectedFile.name}</strong> ({Math.ceil(selectedFile.size / 1024)} KB)
              </p>
            )}
          </div>

          <label
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '0.5rem',
              fontSize: '0.86rem',
              color: 'var(--text-secondary)',
              marginBottom: '0.85rem',
              cursor: 'pointer',
            }}
          >
            <input
              type="checkbox"
              checked={indexForAssistant}
              onChange={(e) => setIndexForAssistant(e.target.checked)}
            />
            <span>Index in AI Career Assistant for document Q&amp;A</span>
          </label>

          <button
            type="button"
            className="btn btn-primary"
            disabled={!selectedFile || uploading}
            onClick={handleUpload}
          >
            {uploading ? 'Extracting Text...' : 'Upload & Extract Resume'}
          </button>
        </div>

        <div className="card card-pastel-mint">
          <h2 className="card-title">Uploaded Resumes ({resumes.length})</h2>
          <div className="form-group">
            <label className="form-label" htmlFor="eval-target-role">Target Job Role for AI Evaluation</label>
            <input
              id="eval-target-role"
              className="form-input"
              placeholder="e.g., Backend Python Developer"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
            />
          </div>
          {loadingList ? (
            <div role="status" aria-label="Loading resumes" aria-busy="true" style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              <SkeletonBlock width="100%" height="52px" />
              <SkeletonBlock width="100%" height="52px" />
            </div>
          ) : resumes.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem' }}>
              No resumes uploaded yet.
            </p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
              {resumes.map((r) => (
                <li
                  key={r.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '0.75rem',
                    padding: '0.75rem',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border-color)',
                    background: 'var(--bg-light)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                      <FileText size={15} color="var(--purple-600)" />
                      <span>{r.original_filename}</span>
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {r.file_type.toUpperCase()} • {Math.ceil(r.file_size_bytes / 1024)} KB • {r.text_length} chars
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: '0.4rem', flexShrink: 0, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      style={{ padding: '0.4rem 0.65rem', fontSize: '0.8rem' }}
                      disabled={analyzingId !== null}
                      onClick={() => handleAnalyze(r.id)}
                    >
                      <Sparkles size={14} />
                      <span>{analyzingId === r.id ? 'Evaluating...' : 'Evaluate'}</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-aurora-outline"
                      style={{ padding: '0.4rem 0.65rem', fontSize: '0.8rem' }}
                      disabled={indexingId !== null}
                      onClick={() => handleChatWithResume(r.id)}
                      title="Use this resume in AI Career Assistant"
                    >
                      <Bot size={14} />
                      <span>{indexingId === r.id ? 'Syncing...' : 'Ask AI'}</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: '0.4rem 0.65rem' }}
                      onClick={() => handlePreview(r.id)}
                      aria-label={`Preview ${r.original_filename}`}
                    >
                      <Eye size={15} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: '0.4rem 0.65rem', color: '#b91c1c' }}
                      onClick={() => handleDelete(r.id)}
                      aria-label={`Delete ${r.original_filename}`}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {reports.length > 0 && (
        <div style={{ marginTop: '1.25rem' }}>
          <TrendLineChart
            title="Resume Evaluation Score History"
            subtitle="Scores from your previous resume analyses"
            data={[...reports].reverse().map((item, idx) => ({
              label: `#${idx + 1} ${item.target_role || item.original_filename}`.slice(0, 18),
              score: Number(item.overall_score || 0),
            }))}
            seriesLabel="Overall Score"
            xLabel="Evaluation"
            yLabel="Score"
            summaryText={`${reports.length} resume evaluation(s) recorded; latest score ${reports[0].overall_score}/100.`}
          />
        </div>
      )}

      {activePreview && (
        <div className="card card-pastel-sky">
          <h2 className="card-title">Extracted Text Preview: {activePreview.original_filename}</h2>
          <pre
            style={{
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              background: 'var(--bg-light)',
              padding: '1rem',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--border-color)',
              maxHeight: '360px',
              overflowY: 'auto',
              fontSize: '0.86rem',
              margin: 0,
            }}
          >
            {activePreview.extracted_text}
          </pre>
        </div>
      )}
    </div>
  );
}

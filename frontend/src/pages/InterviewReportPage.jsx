import { useCallback, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  AlertTriangle,
  Award,
  ChevronDown,
  ChevronUp,
  Clock,
  Code2,
  FileText,
  Printer,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import {
  CategoryBarChart,
  CHART_COLORS,
  RadarPerformanceChart,
  ScoreGaugeChart,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import FormattedContent from '../components/FormattedContent';
import { CardGridSkeleton } from '../components/LoadingSkeleton';
import StatCard from '../components/StatCard';
import {
  getInterviewHistory,
  getInterviewReport,
  reassessInterviewTranscript,
} from '../services/api';

const FORMAT_LABELS = {
  voice_explanation: 'Voice Explanation',
  typed_explanation: 'Typed Explanation',
  code_or_algorithm: 'Code / Algorithm',
  voice_with_code: 'Voice + Code',
  sql_query_with_explanation: 'SQL Query + Explanation',
  pseudocode_with_explanation: 'Pseudocode + Explanation',
};

export default function InterviewReportPage() {
  const location = useLocation();
  const [session, setSession] = useState(location.state?.session || null);
  const [report, setReport] = useState(location.state?.session?.final_report || null);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(!location.state?.session?.final_report);
  const [editingQ, setEditingQ] = useState(null);
  const [correctedText, setCorrectedText] = useState('');
  const [correctedCode, setCorrectedCode] = useState('');
  const [reassessing, setReassessing] = useState(false);
  const [expandedDetails, setExpandedDetails] = useState({});
  const [expandedCodeReviews, setExpandedCodeReviews] = useState({});
  const [error, setError] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const hist = await getInterviewHistory();
      setHistory(hist || []);
      const targetSession = (hist || []).find((s) => s.interview_mode !== 'text') || hist?.[0];
      if (targetSession) {
        setSession(targetSession);
        const rep = targetSession.final_report || (await getInterviewReport(targetSession.id));
        setReport(rep);
      }
    } catch (err) {
      setError(err.message || 'Unable to load interview report.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!location.state?.session?.final_report) {
      loadData();
    } else {
      getInterviewHistory().then((h) => setHistory(h || [])).catch(() => {});
    }
  }, [loadData, location.state?.session?.final_report]);

  const handleReassess = async (e) => {
    e.preventDefault();
    if (!session?.id || !editingQ || correctedText.trim().length < 3 || reassessing) return;
    setError('');
    setReassessing(true);
    try {
      const updated = await reassessInterviewTranscript(
        session.id,
        editingQ.question_number,
        correctedText.trim(),
        'Post-interview transcription correction requested by student',
        editingQ.submitted_code ? correctedCode : null,
        editingQ.programming_language || null
      );
      setSession(updated);
      setReport(updated.final_report);
      setEditingQ(null);
      setCorrectedText('');
      setCorrectedCode('');
    } catch (err) {
      setError(err.message || 'Unable to reassess transcript.');
    } finally {
      setReassessing(false);
    }
  };

  if (loading) {
    return (
      <div>
        <AuroraPageHeader title="Interview Performance Report" subtitle="Loading report and visual analytics..." badge="Report" theme="purple" illustration="report" />
        <CardGridSkeleton count={3} height="200px" />
      </div>
    );
  }

  if (!session || !report) {
    return (
      <div>
        <AuroraPageHeader
          title="Interview Performance Report"
          subtitle="Complete an interview session to view its detailed performance report."
          badge="Report"
          theme="purple"
          illustration="report"
          action={<Link to="/interview-trainer" className="btn btn-primary">Go to Interview Trainer</Link>}
        />
        {error ? (
          <div role="alert" className="card alert-banner alert-error">
            <p style={{ marginTop: 0 }}>{error}</p>
            <button type="button" className="btn btn-primary" onClick={loadData}>
              <span>Retry</span>
            </button>
          </div>
        ) : (
          <div className="card card-pastel-lavender">No completed interview report selected yet.</div>
        )}
      </div>
    );
  }

  const perf = report.overall_performance || {};
  const reviews = report.question_reviews || [];
  const mon = report.monitoring_summary || {};
  const plan = report.improvement_plan || {};

  const radarData = [
    { label: 'Technical', value: perf.technical_knowledge_score ?? 0 },
    { label: 'Relevance', value: perf.answer_relevance_score ?? 0 },
    { label: 'Completeness', value: perf.answer_completeness_score ?? 0 },
    { label: 'Structure', value: perf.answer_structure_score ?? 0 },
    { label: 'Clarity', value: perf.communication_clarity_score ?? 0 },
  ];

  const questionScoresData = reviews
    .filter((q) => q.score !== null && q.score !== undefined)
    .map((q) => ({
      label: `Q${q.question_number}`,
      value: Number(q.score),
      color: Number(q.score) >= 75 ? CHART_COLORS.emerald : CHART_COLORS.purple,
    }));

  const durationData = reviews
    .filter((q) => (q.speech_metrics?.total_duration_seconds || 0) > 0)
    .map((q) => ({
      label: `Q${q.question_number}`,
      value: Number(q.speech_metrics.total_duration_seconds),
      color: CHART_COLORS.indigo,
    }));

  const wpmData = reviews
    .filter((q) => (q.speech_metrics?.words_per_minute || 0) > 0)
    .map((q) => ({
      label: `Q${q.question_number}`,
      value: Number(q.speech_metrics.words_per_minute),
      color: CHART_COLORS.cyan,
    }));

  const trendData = [...history]
    .filter((s) => s.overall_score !== null && s.overall_score !== undefined)
    .reverse()
    .map((s, idx) => ({
      label: `#${idx + 1} ${s.job_role}`.slice(0, 16),
      score: Number(s.overall_score),
    }));

  return (
    <div>
      <AuroraPageHeader
        title={`Interview Report: ${session.job_role}`}
        subtitle={`${session.interview_mode.toUpperCase()} • ${session.category_label || session.interview_type} • ${session.difficulty}`}
        badge="Interview Analytics"
        theme="purple"
        illustration="report"
        action={
          <div className="no-print" style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="btn btn-aurora-outline" onClick={() => window.print()}>
              <Printer size={15} />
              <span>Print / PDF</span>
            </button>
            <Link to="/interview-trainer" className="btn btn-primary">New Interview</Link>
          </div>
        }
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      {(report.scoring_limitations || []).length > 0 && (
        <div role="status" className="alert-banner alert-info">
          {report.scoring_limitations.join(' ')}
        </div>
      )}

      {/* Overall Performance Cards */}
      <div className="grid-4" style={{ marginBottom: '1.25rem' }}>
        <StatCard
          tone="ice"
          label="Overall Score"
          value={perf.overall_score !== null && perf.overall_score !== undefined ? `${perf.overall_score}/100` : 'N/A'}
          helper={`Rubric ${report.rubric_version || 'v3-semantic-hybrid'}`}
          icon={Award}
        />
        <StatCard
          tone="lavender"
          label="Questions Completed"
          value={`${perf.questions_completed || 0}/${perf.questions_total || 0}`}
          helper={`${perf.questions_attempted || 0} attempted`}
          icon={FileText}
        />
        <StatCard
          tone="mint"
          label="Speaking Pace"
          value={perf.average_wpm ? `${perf.average_wpm} WPM` : 'N/A'}
          helper={`${perf.total_extended_pauses || 0} pauses • ~${perf.total_filler_words_approx || 0} fillers`}
          icon={Clock}
        />
        <StatCard
          tone="peach"
          label="Answer Duration"
          value={`${perf.total_answer_duration_seconds || 0}s`}
          helper="Total recorded response time"
          icon={Clock}
        />
      </div>

      {/* Performance Visualizations */}
      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <ScoreGaugeChart
          title="Overall Interview Score"
          subtitle={report.scoring_formula}
          score={perf.overall_score}
          unit="/100"
          summaryText={
            perf.overall_score !== null && perf.overall_score !== undefined
              ? `Overall interview score is ${perf.overall_score} out of 100.`
              : 'No evaluated answers scored.'
          }
        />
        <RadarPerformanceChart
          title="Category Performance Radar"
          subtitle="Technical, Relevance, Completeness, Structure & Clarity"
          data={radarData}
          summaryText={radarData.map((r) => `${r.label} ${r.value}`).join(', ')}
        />
        <CategoryBarChart
          title="Question-Wise Scores"
          subtitle="Rubric score per question"
          data={questionScoresData}
          primaryLabel="Score"
          maxDomain={100}
          yLabel="Score"
          emptyMessage="No scored questions recorded."
        />
      </div>

      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <CategoryBarChart
          title="Answer Duration (Seconds)"
          subtitle="Recorded speaking duration per question"
          data={durationData}
          primaryLabel="Seconds"
          yLabel="Sec"
          emptyMessage="Available for spoken voice/video answers."
        />
        <CategoryBarChart
          title="Speech Pace (WPM)"
          subtitle="Words per minute per spoken answer"
          data={wpmData}
          primaryLabel="WPM"
          yLabel="WPM"
          emptyMessage="Available for spoken voice/video answers."
        />
        <TrendLineChart
          title="Interview Improvement Trend"
          subtitle="Comparison across your past interview sessions"
          data={trendData}
          seriesLabel="Overall Score"
          xLabel="Session"
          yLabel="Score"
          emptyMessage="Complete additional interviews to compare trends."
        />
      </div>

      {/* Question-by-Question Structured Pastel Report */}
      <div className="card card-pastel-sky" style={{ marginBottom: '1.25rem' }}>
        <h2 className="card-title">Question-by-Question Review</h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          {reviews.map((q) => {
            const ev = q.evaluation || null;
            const codeEv = q.code_evaluation || ev?.code_evaluation || null;
            const qflags = q.transcription_quality_flags || {};
            const isDetailOpen = Boolean(expandedDetails[q.question_number]);
            const isCodeOpen = Boolean(expandedCodeReviews[q.question_number]);
            const hasReassessment = Boolean(q.reassessment_requested);
            const originalText = q.original_transcript || q.transcript || '';

            const strengthsList = ev?.correct_concepts?.length ? ev.correct_concepts : (ev?.strengths || []);
            const improvementsList = [...(ev?.partially_correct_concepts || []), ...(ev?.improvements || [])];
            const gapList = ev?.missing_or_incorrect_concepts?.length
              ? ev.missing_or_incorrect_concepts
              : [...(ev?.incorrect_concepts || []), ...(ev?.missing_concepts || [])];

            return (
              <article key={q.question_number} className="report-q-card">
                {/* Question Header — Soft Lavender #EDE9FE */}
                <header className="report-q-header">
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center', marginBottom: '0.4rem' }}>
                      <span className="badge badge-purple">Question {q.question_number}</span>
                      <span className="badge badge-info">{session.category_label || session.interview_type}</span>
                      <span className="badge badge-peach">{FORMAT_LABELS[q.answer_format] || q.answer_format || 'Voice'}</span>
                      {q.is_skipped && <span className="badge badge-peach">Skipped</span>}
                      {hasReassessment && <span className="badge badge-info">Reassessed Transcript</span>}
                      {qflags.needs_review && (
                        <span className="badge" style={{ background: '#FCE7F3', color: '#9F1239', border: '1px solid #F9A8D4' }}>
                          <AlertTriangle size={12} /> Flagged for Review
                        </span>
                      )}
                    </div>
                    <h3 style={{ margin: 0, fontSize: '1.02rem', color: 'var(--midnight-navy)' }}>
                      {q.question_text}
                    </h3>
                  </div>

                  {q.score !== null && q.score !== undefined && (
                    <div className="report-q-score-pill">
                      <span style={{ fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Score</span>
                      <strong style={{ fontSize: '1.25rem' }}>{q.score}/100</strong>
                    </div>
                  )}
                </header>

                <div className="report-q-body">
                  {/* Contamination / Integrity Notice */}
                  {(qflags.warnings || []).length > 0 && (
                    <div className="report-box report-box-rose" role="status">
                      <strong>Audio / Transcript Quality Notice:</strong>
                      <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                        {qflags.warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Spoken Transcript — Ice White #F0F5FA */}
                  {(originalText || q.transcript || q.typed_answer) && (
                    <div className="report-q-transcript">
                      <div className="report-box-label">
                        <span>{hasReassessment ? 'Original Machine Transcript' : 'Candidate Response / Transcript'}</span>
                      </div>
                      <p style={{ margin: '0.25rem 0 0', fontSize: '0.88rem' }}>
                        {originalText || q.transcript || 'No spoken transcript recorded.'}
                      </p>

                      {hasReassessment && q.transcript && q.transcript !== originalText && (
                        <div style={{ marginTop: '0.6rem', paddingTop: '0.55rem', borderTop: '1px dashed var(--border-color)' }}>
                          <div className="report-box-label" style={{ color: 'var(--royal-indigo)' }}>
                            Student-Corrected Transcript (Used for Reassessment)
                          </div>
                          <p style={{ margin: '0.2rem 0 0', fontSize: '0.88rem' }}>{q.transcript}</p>
                        </div>
                      )}

                      {q.typed_answer && q.typed_answer !== q.transcript && (
                        <div style={{ marginTop: '0.6rem', paddingTop: '0.55rem', borderTop: '1px dashed var(--border-color)' }}>
                          <div className="report-box-label">Typed Notes / Explanation</div>
                          <p style={{ margin: '0.2rem 0 0', fontSize: '0.88rem' }}>{q.typed_answer}</p>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Submitted Code — Midnight Navy #101D35 */}
                  {q.submitted_code && (
                    <div className="report-q-code">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.45rem' }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.78rem', fontWeight: 700, color: 'var(--neon-cyan)' }}>
                          <Code2 size={14} />
                          <span>Submitted Code ({(q.programming_language || 'code').toUpperCase()})</span>
                        </span>
                        <span className="badge" style={{ background: 'rgba(34, 211, 238, 0.16)', color: 'var(--soft-mint)', border: '1px solid rgba(34, 211, 238, 0.35)' }}>
                          Reviewed (Static / AI Code Review — Not Executed)
                        </span>
                      </div>
                      <pre style={{ margin: 0, overflowX: 'auto', fontSize: '0.82rem', lineHeight: 1.5 }}>{q.submitted_code}</pre>
                    </div>
                  )}

                  {/* Speech Analytics — Soft Peach #FFEDD5 */}
                  {q.speech_metrics && Object.keys(q.speech_metrics).length > 0 && (
                    <div className="report-box report-box-peach">
                      <div className="report-box-label">Speech Analytics</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.9rem', fontSize: '0.83rem', marginTop: '0.2rem' }}>
                        <span><strong>Words:</strong> {q.speech_metrics.word_count}</span>
                        <span><strong>Pace:</strong> {q.speech_metrics.words_per_minute} WPM</span>
                        <span><strong>Duration:</strong> {q.speech_metrics.total_duration_seconds}s</span>
                        <span><strong>Pauses:</strong> {q.speech_metrics.extended_pauses_count}</span>
                        <span><strong>Approx Fillers:</strong> {q.speech_metrics.filler_words_count}</span>
                      </div>
                    </div>
                  )}

                  {/* Concept & Rubric Feedback Pastel Grid */}
                  {ev && (
                    <>
                      <div className="report-grid-boxes">
                        {/* Strengths — Soft Mint #CCFBF1 */}
                        <div className="report-box report-box-mint">
                          <div className="report-box-label">Strengths &amp; Correct Concepts</div>
                          {strengthsList.length > 0 ? (
                            <ul style={{ margin: '0.3rem 0 0', paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                              {strengthsList.map((s, idx) => <li key={idx}>{s}</li>)}
                            </ul>
                          ) : (
                            <p style={{ margin: '0.25rem 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)' }}>None highlighted yet.</p>
                          )}
                          {(ev.alternative_valid_approaches || []).length > 0 && (
                            <div style={{ marginTop: '0.45rem', fontSize: '0.8rem' }}>
                              <strong>Alternative Valid Approaches:</strong> {ev.alternative_valid_approaches.join('; ')}
                            </div>
                          )}
                        </div>

                        {/* Missing / Incorrect Concepts — Soft Rose #FCE7F3 */}
                        <div className="report-box report-box-rose">
                          <div className="report-box-label">Missing or Incorrect Concepts</div>
                          {gapList.length > 0 ? (
                            <ul style={{ margin: '0.3rem 0 0', paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                              {gapList.map((m, idx) => <li key={idx}>{m}</li>)}
                            </ul>
                          ) : (
                            <p style={{ margin: '0.25rem 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)' }}>No major conceptual gaps identified.</p>
                          )}
                        </div>

                        {/* Improvement Areas — Soft Amber #FEF3C7 */}
                        <div className="report-box report-box-amber">
                          <div className="report-box-label">Improvements &amp; Partial Understanding</div>
                          {improvementsList.length > 0 ? (
                            <ul style={{ margin: '0.3rem 0 0', paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                              {improvementsList.map((imp, idx) => <li key={idx}>{imp}</li>)}
                            </ul>
                          ) : (
                            <p style={{ margin: '0.25rem 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)' }}>Maintain steady structured depth.</p>
                          )}
                        </div>

                        {/* Communication Feedback — Soft Lavender #EDE9FE */}
                        <div className="report-box report-box-lavender">
                          <div className="report-box-label">Technical &amp; Communication Evaluation</div>
                          <div style={{ fontSize: '0.83rem', marginTop: '0.25rem', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                            <div>
                              <strong>Scores:</strong> Technical {ev.technical_score ?? ev.rubric?.correctness ?? '—'}/100 • Relevance {ev.relevance_score ?? ev.rubric?.relevance ?? '—'}/100 • Clarity {ev.structure_score ?? ev.rubric?.clarity ?? '—'}/100
                            </div>
                            {ev.communication_feedback && <div>{ev.communication_feedback}</div>}
                            {ev.evaluation_limitations && (
                              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                                Note: {ev.evaluation_limitations}
                              </div>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Expandable Code & Algorithm Review */}
                      {codeEv && (
                        <div className="report-box report-box-lavender">
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                            <div>
                              <span className="report-box-label">Code &amp; Algorithm Review</span>
                              <div style={{ fontSize: '0.85rem', marginTop: '0.15rem' }}>
                                <strong>Review Score:</strong> {codeEv.code_review_score}/100 • <strong>Time:</strong> {codeEv.time_complexity} • <strong>Space:</strong> {codeEv.space_complexity}
                              </div>
                            </div>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{ padding: '0.3rem 0.65rem', fontSize: '0.78rem' }}
                              onClick={() => setExpandedCodeReviews((p) => ({ ...p, [q.question_number]: !isCodeOpen }))}
                            >
                              {isCodeOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                              <span>{isCodeOpen ? 'Hide Code Review' : 'Expand Code Review'}</span>
                            </button>
                          </div>

                          {isCodeOpen && (
                            <div style={{ marginTop: '0.65rem', paddingTop: '0.65rem', borderTop: '1px solid rgba(139,92,246,0.22)', fontSize: '0.84rem', display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                              <div><strong>Algorithm Correctness:</strong> {codeEv.algorithm_correctness || '—'}</div>
                              {codeEv.approach_assessment && <div><strong>Approach Trade-Offs:</strong> {codeEv.approach_assessment}</div>}
                              {codeEv.voice_code_consistency && <div><strong>Voice-Code Consistency:</strong> {codeEv.voice_code_consistency}</div>}
                              {(codeEv.bugs_identified || []).length > 0 && (
                                <div><strong>Identified Issues:</strong> {codeEv.bugs_identified.join('; ')}</div>
                              )}
                              {(codeEv.missing_edge_cases || []).length > 0 && (
                                <div><strong>Missing Edge Cases:</strong> {codeEv.missing_edge_cases.join('; ')}</div>
                              )}
                              {(codeEv.improvement_suggestions || []).length > 0 && (
                                <div><strong>Code Suggestions:</strong> {codeEv.improvement_suggestions.join('; ')}</div>
                              )}
                              {codeEv.improved_implementation && (
                                <div className="report-q-code" style={{ marginTop: '0.35rem' }}>
                                  <div style={{ fontSize: '0.74rem', color: 'var(--neon-cyan)', marginBottom: '0.3rem' }}>
                                    Example Improved Implementation (Static Reference)
                                  </div>
                                  <pre style={{ margin: 0, overflowX: 'auto', fontSize: '0.8rem' }}>{codeEv.improved_implementation}</pre>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Suggested Answer — Sky Blue #DBEAFE */}
                      <div className="report-box report-box-sky">
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                          <span className="report-box-label">Suggested Answer</span>
                          {ev.suggested_answer_detailed && (
                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{ padding: '0.28rem 0.6rem', fontSize: '0.76rem' }}
                              onClick={() => setExpandedDetails((p) => ({ ...p, [q.question_number]: !isDetailOpen }))}
                            >
                              {isDetailOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                              <span>{isDetailOpen ? 'Hide Detailed Explanation' : 'Expand Detailed Explanation'}</span>
                            </button>
                          )}
                        </div>
                        <div style={{ marginTop: '0.3rem', fontSize: '0.86rem' }}>
                          <FormattedContent text={ev.suggested_answer} compact />
                        </div>
                        {isDetailOpen && ev.suggested_answer_detailed && (
                          <div style={{ marginTop: '0.6rem', paddingTop: '0.6rem', borderTop: '1px solid rgba(37, 99, 235, 0.2)', fontSize: '0.85rem' }}>
                            <FormattedContent text={ev.suggested_answer_detailed} compact />
                          </div>
                        )}
                      </div>
                    </>
                  )}

                  {/* Transcription Review & Reassessment Action */}
                  {!q.is_skipped && session.interview_mode !== 'text' && (
                    <div className="no-print">
                      {editingQ?.question_number === q.question_number ? (
                        <form onSubmit={handleReassess} style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                          <label className="form-label" htmlFor={`reassess-tr-${q.question_number}`}>
                            Correct Spoken Transcript (original machine transcript remains saved)
                          </label>
                          <textarea
                            id={`reassess-tr-${q.question_number}`}
                            rows={3}
                            className="form-textarea"
                            value={correctedText}
                            onChange={(e) => setCorrectedText(e.target.value)}
                            placeholder="Correct transcription errors for reassessment..."
                            required
                          />
                          {q.submitted_code && (
                            <>
                              <label className="form-label" htmlFor={`reassess-code-${q.question_number}`}>
                                Submitted Code (optional refinement for reassessment)
                              </label>
                              <textarea
                                id={`reassess-code-${q.question_number}`}
                                rows={4}
                                className="form-textarea"
                                value={correctedCode}
                                onChange={(e) => setCorrectedCode(e.target.value)}
                                style={{ fontFamily: 'monospace' }}
                              />
                            </>
                          )}
                          <div style={{ display: 'flex', gap: '0.5rem' }}>
                            <button type="submit" className="btn btn-primary" disabled={reassessing}>
                              <RefreshCw size={14} />
                              <span>{reassessing ? 'Reassessing...' : 'Submit Reassessment'}</span>
                            </button>
                            <button type="button" className="btn btn-secondary" onClick={() => setEditingQ(null)}>Cancel</button>
                          </div>
                        </form>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ padding: '0.35rem 0.7rem', fontSize: '0.78rem' }}
                          onClick={() => {
                            setEditingQ(q);
                            setCorrectedText(q.transcript || '');
                            setCorrectedCode(q.submitted_code || '');
                          }}
                        >
                          Review Transcription &amp; Request Reassessment
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </div>

      {/* Monitoring Observations (Strictly Separate from Performance Score) */}
      <div className="grid-2">
        <div className="card card-pastel-peach">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.45rem' }}>
            <ShieldCheck size={18} color="var(--royal-indigo)" />
            <h2 className="card-title" style={{ margin: 0 }}>Monitoring Summary</h2>
          </div>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 0 }}>
            {mon.label || 'Session Monitoring Observations (Informational Only — Not Misconduct Verdict)'}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.75rem' }}>
            <span className="badge badge-info">Room Check: {(mon.room_check_status || 'not_started').replaceAll('_', ' ')}</span>
            <span className="badge badge-purple">Tab Switches: {mon.counts?.tab_switches || 0}</span>
            <span className="badge badge-purple">Fullscreen Exits: {mon.counts?.fullscreen_exits || 0}</span>
            <span className="badge badge-purple">Focus Losses: {mon.counts?.focus_losses || 0}</span>
            <span className="badge badge-peach">Face Observations: {mon.counts?.face_visibility_observations || 0}</span>
            <span className="badge badge-peach">Multiple Faces: {mon.counts?.multiple_face_observations || 0}</span>
            <span className="badge badge-info">Camera/Mic Interruptions: {(mon.counts?.camera_interruptions || 0) + (mon.counts?.microphone_interruptions || 0)}</span>
          </div>
          {(mon.timeline || []).length === 0 ? (
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', margin: 0 }}>
              No monitoring observations recorded during this session.
            </p>
          ) : (
            <ul style={{ margin: 0, paddingLeft: '1.15rem', fontSize: '0.82rem', maxHeight: '190px', overflowY: 'auto' }}>
              {mon.timeline.map((evt) => (
                <li key={evt.event_uid}>
                  <strong>{evt.event_type.replaceAll('_', ' ')}</strong> (Q{evt.question_number || '—'}) • {new Date(evt.occurred_at).toLocaleTimeString()}
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Personalized Improvement Plan */}
        <div className="card card-pastel-lavender">
          <h2 className="card-title">Personalized Improvement Plan</h2>
          <div style={{ fontSize: '0.86rem', display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
            <div><strong>Top Strengths:</strong> {(plan.top_strengths || []).join('; ') || 'Keep practicing structured examples.'}</div>
            <div><strong>Priority Improvements:</strong> {(plan.top_improvements || []).join('; ') || 'Expand depth on core concepts.'}</div>
            <div><strong>Topics to Revise:</strong> {(plan.technical_topics_to_revise || []).join(', ') || 'Core role fundamentals'}</div>
            <div><strong>Communication Exercises:</strong> {(plan.communication_exercises || []).join(' ')}</div>
            <div><strong>Suggested Next Interview:</strong> {plan.suggested_next_interview}</div>
            {(plan.relevant_roadmap_tasks || []).length > 0 && (
              <div>
                <strong>Related Roadmap Tasks:</strong>{' '}
                {plan.relevant_roadmap_tasks.map((t) => t.title).join(', ')}
              </div>
            )}
          </div>
          <div className="no-print" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '1rem' }}>
            <Link to="/skill-gap" className="btn btn-secondary" style={{ fontSize: '0.8rem', padding: '0.4rem 0.75rem' }}>Skill Gap Analyzer</Link>
            <Link to="/career-planner" className="btn btn-secondary" style={{ fontSize: '0.8rem', padding: '0.4rem 0.75rem' }}>Career Planner</Link>
            <Link to="/progress" className="btn btn-secondary" style={{ fontSize: '0.8rem', padding: '0.4rem 0.75rem' }}>Progress Tracker</Link>
          </div>
        </div>
      </div>
    </div>
  );
}

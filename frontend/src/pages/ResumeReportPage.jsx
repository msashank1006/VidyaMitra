import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import AuroraPageHeader from '../components/AuroraPageHeader';
import {
  CategoryBarChart,
  CHART_COLORS,
  DistributionDonutChart,
  ScoreGaugeChart,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import FormattedContent from '../components/FormattedContent';
import { CardGridSkeleton } from '../components/LoadingSkeleton';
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
        <AuroraPageHeader title="Resume Evaluation Report" subtitle="Loading evaluation reports..." badge="Report" theme="indigo" illustration="report" />
        <CardGridSkeleton count={3} height="190px" />
      </div>
    );
  }

  const r = selected?.report;

  const rubricData = r
    ? Object.entries(r.rubric_breakdown || {}).map(([key, val]) => ({
        label: key.replaceAll('_', ' ').replace(/\b\w/g, (ch) => ch.toUpperCase()),
        value: Number(val || 0),
        color: Number(val || 0) >= 75 ? CHART_COLORS.emerald : Number(val || 0) >= 50 ? CHART_COLORS.purple : CHART_COLORS.amber,
      }))
    : [];

  const atsReadinessScore = r?.rubric_breakdown
    ? Math.round(
        (Number(r.rubric_breakdown.structure_and_organization || 0) +
          Number(r.rubric_breakdown.clarity_and_readability || 0)) /
          2
      )
    : null;

  const resumeHistoryData = [...reports]
    .reverse()
    .map((item, idx) => ({
      label: `#${idx + 1} ${item.target_role || item.original_filename}`.slice(0, 18),
      score: Number(item.overall_score || 0),
    }));

  const feedbackBalanceData = r
    ? [
        { label: 'Strengths', value: r.strengths?.length || 0, color: CHART_COLORS.emerald },
        {
          label: 'Improvement Areas',
          value: (r.weaknesses?.length || 0) + (r.improvement_suggestions?.length || 0),
          color: CHART_COLORS.amber,
        },
        { label: 'Missing Info', value: r.missing_information?.length || 0, color: CHART_COLORS.rose },
      ]
    : [];

  return (
    <div>
      <AuroraPageHeader
        title="Resume Evaluation Report"
        subtitle="Structured AI evaluation grounded in your uploaded resume text."
        badge="Rubric Report"
        theme="indigo"
        illustration="report"
        action={
          <Link to="/resume-evaluator" className="btn btn-primary">
            Evaluate Another Resume
          </Link>
        }
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      {!selected || !r ? (
        <div className="card card-pastel-lavender">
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
            <div className="card card-pastel-ice" style={{ marginBottom: '1.25rem' }}>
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
            <ScoreGaugeChart
              title="Overall Resume Score"
              subtitle={`Model: ${selected.model_used || 'GroqCloud'}`}
              score={r.overall_score}
              unit="/100"
              summaryText={`Overall resume rubric score is ${r.overall_score} out of 100 for ${selected.target_role || 'your target role'}.`}
            />
            <ScoreGaugeChart
              title="ATS Readability Index"
              subtitle="Average of Structure & Clarity rubric scores"
              score={atsReadinessScore}
              unit="%"
              color={CHART_COLORS.indigo}
              summaryText={`ATS structure and readability average is ${atsReadinessScore}%. ${r.ats_compatibility_estimate}`}
            />
            <DistributionDonutChart
              title="Feedback Distribution"
              subtitle={`Target Role: ${selected.target_role || 'General'}`}
              data={feedbackBalanceData}
              summaryText={`${r.strengths?.length || 0} strengths, ${(r.weaknesses?.length || 0) + (r.improvement_suggestions?.length || 0)} improvement areas, and ${r.missing_information?.length || 0} missing info items identified.`}
            />
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <CategoryBarChart
              title="Evaluation Category Scores"
              subtitle="8-dimension resume rubric breakdown (0–100)"
              data={rubricData}
              layout="vertical"
              primaryLabel="Score"
              maxDomain={100}
              height={280}
              summaryText={`Category scores range across ${rubricData.length} rubric dimensions.`}
            />
            <TrendLineChart
              title="Resume Score Improvement History"
              subtitle="Chronological trend across your saved evaluations"
              data={resumeHistoryData}
              seriesLabel="Resume Score"
              xLabel="Evaluation"
              yLabel="Score"
              height={280}
              emptyMessage="Evaluate additional resumes to track score improvement."
              summaryText={`Showing ${resumeHistoryData.length} saved resume evaluation(s).`}
            />
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <div className="card card-pastel-sky">
              <div className="stat-label">Target Role Alignment</div>
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--midnight-navy)', margin: '0.25rem 0' }}>
                {selected.target_role || 'General'}
              </div>
              <div style={{ fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
                <FormattedContent text={r.target_role_alignment} compact />
              </div>
            </div>
            <div className="card card-pastel-lavender">
              <div className="stat-label">ATS Compatibility Notes</div>
              <div style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', margin: '0.4rem 0 0' }}>
                <FormattedContent text={r.ats_compatibility_estimate} compact />
              </div>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <div className="card card-pastel-emerald">
              <h2 className="card-title">Strengths</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.strengths.map((s, i) => <li key={i}><FormattedContent text={s} compact /></li>)}
              </ul>
            </div>
            <div className="card card-pastel-rose">
              <h2 className="card-title">Weaknesses &amp; Missing Information</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.weaknesses.map((w, i) => <li key={`w-${i}`}><FormattedContent text={w} compact /></li>)}
                {r.missing_information.map((m, i) => <li key={`m-${i}`}><em>Missing:</em> <FormattedContent text={m} compact /></li>)}
              </ul>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <div className="card card-pastel-ice">
              <h2 className="card-title">Extracted Skills</h2>
              <p style={{ fontSize: '0.88rem' }}><strong>Technical:</strong> {r.technical_skills.join(', ') || 'None detected'}</p>
              <p style={{ fontSize: '0.88rem', marginBottom: 0 }}><strong>Soft:</strong> {r.soft_skills.join(', ') || 'None detected'}</p>
            </div>
            <div className="card card-pastel-lavender">
              <h2 className="card-title">Suggested Resume Summary</h2>
              <div style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', margin: 0 }}>
                <FormattedContent text={r.suggested_summary} compact />
              </div>
            </div>
          </div>

          <div className="card card-pastel-amber">
            <h2 className="card-title">Improvement Suggestions &amp; Recommended Actions</h2>
            <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
              {r.formatting_recommendations.map((x, i) => <li key={`f-${i}`}><FormattedContent text={x} compact /></li>)}
              {r.grammar_and_clarity.map((x, i) => <li key={`g-${i}`}><FormattedContent text={x} compact /></li>)}
              {r.improvement_suggestions.map((x, i) => <li key={`s-${i}`}><FormattedContent text={x} compact /></li>)}
              {r.recommended_actions.map((x, i) => <li key={`a-${i}`}><strong>Action:</strong> <FormattedContent text={x} compact /></li>)}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}

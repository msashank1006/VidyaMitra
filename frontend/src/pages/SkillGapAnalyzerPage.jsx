import { useCallback, useEffect, useState } from 'react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import AutocompleteInput from '../components/AutocompleteInput';
import {
  CategoryBarChart,
  CHART_COLORS,
  DistributionDonutChart,
  ScoreGaugeChart,
} from '../components/charts/AnalyticsCharts';
import FormattedContent from '../components/FormattedContent';
import { CardGridSkeleton } from '../components/LoadingSkeleton';
import { TARGET_ROLES } from '../data/profileSuggestions';
import { analyzeSkillGap, listSkillGaps } from '../services/api';

export default function SkillGapAnalyzerPage() {
  const [targetRole, setTargetRole] = useState('');
  const [gaps, setGaps] = useState([]);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState('');

  const loadGaps = useCallback(async () => {
    setLoading(true);
    try {
      const list = await listSkillGaps();
      setGaps(list || []);
      if (list?.length) {
        setSelected(list[0]);
      }
    } catch (err) {
      setError(err.message || 'Unable to load skill gap reports.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGaps();
  }, [loadGaps]);

  const handleAnalyze = async (e) => {
    e.preventDefault();
    if (analyzing || !targetRole.trim()) return;
    setError('');
    setAnalyzing(true);
    try {
      const created = await analyzeSkillGap(targetRole.trim());
      setSelected(created);
      setGaps((prev) => [created, ...prev]);
    } catch (err) {
      setError(err.message || 'Skill gap analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const r = selected?.report;

  const matchedNormalized = new Set((r?.matched_skills || []).map((s) => s.trim().toLowerCase()));
  const reqTech = r?.required_technical_skills || [];
  const reqSoft = r?.required_soft_skills || [];
  const matchedTechCount = reqTech.filter((s) => matchedNormalized.has(s.trim().toLowerCase())).length;
  const matchedSoftCount = reqSoft.filter((s) => matchedNormalized.has(s.trim().toLowerCase())).length;

  const currentVsRequiredData = r
    ? [
        { label: 'Technical Skills', current: matchedTechCount, required: reqTech.length },
        { label: 'Soft Skills', current: matchedSoftCount, required: reqSoft.length },
      ]
    : [];

  const skillDonutData = r
    ? [
        { label: 'Matched', value: r.matched_skills?.length || 0, color: CHART_COLORS.emerald },
        { label: 'Not Demonstrated', value: r.missing_skills?.length || 0, color: CHART_COLORS.rose },
        { label: 'Needs Evidence', value: r.uncertain_skills?.length || 0, color: CHART_COLORS.amber },
      ]
    : [];

  const priorityCounts = { high: 0, medium: 0, low: 0 };
  (r?.priority_gaps || []).forEach((g) => {
    const p = String(g.priority || '').toLowerCase();
    if (p in priorityCounts) priorityCounts[p] += 1;
  });
  const priorityData = r?.priority_gaps?.length
    ? [
        { label: 'High Priority', value: priorityCounts.high, color: CHART_COLORS.rose },
        { label: 'Medium Priority', value: priorityCounts.medium, color: CHART_COLORS.amber },
        { label: 'Low Priority', value: priorityCounts.low, color: CHART_COLORS.purple },
      ]
    : [];

  return (
    <div>
      <AuroraPageHeader
        title="Skill Gap Analyzer"
        subtitle="Compare your verified profile and resume skills against target job role requirements."
        badge="Skill Intelligence"
        theme="cyan"
        illustration="skills"
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      <form onSubmit={handleAnalyze} className="card card-pastel-sky" style={{ marginBottom: '1.25rem', maxWidth: '680px' }}>
        <div className="form-group">
          <label className="form-label" htmlFor="gap-role">Target Job Role</label>
          <AutocompleteInput
            id="gap-role"
            placeholder="e.g., Backend Python Developer"
            value={targetRole}
            onChange={(e) => setTargetRole(e.target.value)}
            suggestions={TARGET_ROLES}
            required
          />
        </div>
        <button type="submit" className="btn btn-primary" disabled={analyzing || !targetRole.trim()}>
          {analyzing ? 'Analyzing Skill Gaps...' : 'Analyze Skill Gaps'}
        </button>
      </form>

      {loading ? (
        <CardGridSkeleton count={2} height="190px" />
      ) : !selected || !r ? (
        <div className="card card-pastel-lavender">
          <h2 className="card-title">No Skill Gap Reports Yet</h2>
          <p style={{ color: 'var(--text-muted)', margin: 0 }}>
            Enter a target job role above to compare your verified skills and identify learning priorities.
          </p>
        </div>
      ) : (
        <>
          <div className="card card-pastel-lavender" style={{ marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
              <div>
                <h2 className="card-title" style={{ marginBottom: '0.2rem' }}>
                  {selected.target_role} — Skill Match: {selected.match_percentage}%
                </h2>
                <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  AI-generated role requirements are guidance only, not authoritative industry standards.
                </span>
              </div>
              {gaps.length > 1 && (
                <select
                  aria-label="Select saved gap analysis"
                  className="form-select"
                  style={{ width: '240px' }}
                  value={selected.id}
                  onChange={(e) => {
                    const found = gaps.find((g) => g.id === Number(e.target.value));
                    if (found) setSelected(found);
                  }}
                >
                  {gaps.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.target_role} ({g.match_percentage}%)
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <ScoreGaugeChart
              title="Skill Match Percentage"
              subtitle={`Target role: ${selected.target_role}`}
              score={selected.match_percentage}
              summaryText={`Skill match for ${selected.target_role} is ${selected.match_percentage}%.`}
            />
            <DistributionDonutChart
              title="Existing vs Missing Skills"
              subtitle="Presence breakdown from your verified profile and resume"
              data={skillDonutData}
              summaryText={`${r.matched_skills.length} matched, ${r.missing_skills.length} not demonstrated, and ${r.uncertain_skills.length} uncertain skills.`}
            />
          </div>

          <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
            <CategoryBarChart
              title="Current vs Required Skills (Count)"
              subtitle="Counts based on verified skill presence only (no inferred proficiency %)"
              data={currentVsRequiredData}
              dataKey="current"
              secondaryKey="required"
              primaryLabel="Verified Present"
              secondaryLabel="Role Requirement Count"
              yLabel="Skills"
              summaryText={`Verified ${matchedTechCount}/${reqTech.length} technical skills and ${matchedSoftCount}/${reqSoft.length} soft skills listed for ${selected.target_role}.`}
            />
            <CategoryBarChart
              title="Priority-Based Skill Gaps"
              subtitle="Count of identified gaps grouped by urgency"
              data={priorityData}
              primaryLabel="Gaps"
              yLabel="Count"
              emptyMessage="No priority skill gaps identified for this role."
              summaryText={`Priority gaps: ${priorityCounts.high} high, ${priorityCounts.medium} medium, ${priorityCounts.low} low.`}
            />
          </div>

          <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
            <div className="card card-pastel-emerald">
              <h2 className="card-title">Matched Skills ({r.matched_skills.length})</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.matched_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
            <div className="card card-pastel-rose">
              <h2 className="card-title">Not Demonstrated ({r.missing_skills.length})</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.missing_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
            <div className="card card-pastel-amber">
              <h2 className="card-title">Uncertain / Needs Evidence</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.uncertain_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
          </div>

          <div className="grid-2">
            <div className="card card-pastel-lavender">
              <h2 className="card-title">Priority Gaps &amp; Recommendations</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.priority_gaps.map((p, i) => (
                  <li key={`p-${i}`}>
                    <strong>{p.skill}</strong> ({p.priority}): <FormattedContent text={p.reason} compact />
                  </li>
                ))}
                {r.learning_recommendations.map((rec, i) => (
                  <li key={`r-${i}`}><FormattedContent text={rec} compact /></li>
                ))}
              </ul>
            </div>
            <div className="card card-pastel-mint">
              <h2 className="card-title">Suggested Projects</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.suggested_projects.map((proj, i) => (
                  <li key={i}><FormattedContent text={proj} compact /></li>
                ))}
              </ul>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

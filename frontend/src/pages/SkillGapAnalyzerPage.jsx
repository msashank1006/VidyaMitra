import { useCallback, useEffect, useState } from 'react';
import AutocompleteInput from '../components/AutocompleteInput';
import PageHeader from '../components/PageHeader';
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

  return (
    <div>
      <PageHeader
        title="Skill Gap Analyzer"
        subtitle="Compare your verified profile and resume skills against target job role requirements."
      />

      {error && (
        <div role="alert" className="card" style={{ borderColor: '#fecaca', background: '#fef2f2', color: '#b91c1c', marginBottom: '1rem' }}>
          {error}
        </div>
      )}

      <form onSubmit={handleAnalyze} className="card" style={{ marginBottom: '1.25rem', maxWidth: '680px' }}>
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
        <div className="card">Loading saved skill gap analyses...</div>
      ) : !selected || !r ? (
        <div className="card">
          <h2 className="card-title">No Skill Gap Reports Yet</h2>
          <p style={{ color: 'var(--text-muted)', margin: 0 }}>
            Enter a target job role above to compare your verified skills and identify learning priorities.
          </p>
        </div>
      ) : (
        <>
          <div className="card" style={{ marginBottom: '1.25rem' }}>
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

          <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
            <div className="card">
              <h2 className="card-title">Matched Skills ({r.matched_skills.length})</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.matched_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
            <div className="card">
              <h2 className="card-title">Not Demonstrated ({r.missing_skills.length})</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.missing_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
            <div className="card">
              <h2 className="card-title">Uncertain / Needs Evidence</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.uncertain_skills.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h2 className="card-title">Priority Gaps &amp; Recommendations</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.priority_gaps.map((p, i) => (
                  <li key={`p-${i}`}>
                    <strong>{p.skill}</strong> ({p.priority}): {p.reason}
                  </li>
                ))}
                {r.learning_recommendations.map((rec, i) => <li key={`r-${i}`}>{rec}</li>)}
              </ul>
            </div>
            <div className="card">
              <h2 className="card-title">Suggested Projects</h2>
              <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
                {r.suggested_projects.map((proj, i) => <li key={i}>{proj}</li>)}
              </ul>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import AutocompleteInput from '../components/AutocompleteInput';
import { CategoryBarChart, CHART_COLORS } from '../components/charts/AnalyticsCharts';
import { SkeletonBlock } from '../components/LoadingSkeleton';
import { TARGET_ROLES } from '../data/profileSuggestions';
import { generateCareerRoadmap, listCareerPlans } from '../services/api';

export default function CareerPlannerPage() {
  const navigate = useNavigate();
  const [targetRole, setTargetRole] = useState('');
  const [timeframe, setTimeframe] = useState('3-months');
  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState('');

  const loadPlans = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const list = await listCareerPlans();
      setPlans(list || []);
    } catch (err) {
      setError(err.message || 'Unable to load saved career plans.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlans();
  }, [loadPlans]);

  const handleGenerate = async (e) => {
    e.preventDefault();
    if (generating || !targetRole.trim()) return;
    setError('');
    setGenerating(true);
    try {
      const created = await generateCareerRoadmap({
        targetRole: targetRole.trim(),
        timeframe,
      });
      navigate('/learning-roadmap', { state: { plan: created } });
    } catch (err) {
      setError(err.message || 'Unable to generate career roadmap.');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div>
      <AuroraPageHeader
        title="Career Planner"
        subtitle="Generate a personalized career and placement roadmap from your profile, skills, and goals."
        badge="Career Journey"
        theme="indigo"
        illustration="planner"
        stats={[{ label: 'Saved Plans', value: plans.length }]}
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <span>{error}</span>
          <button type="button" className="btn btn-secondary" onClick={loadPlans}>
            <RefreshCw size={15} />
            <span>Reload Plans</span>
          </button>
        </div>
      )}

      <div className="grid-2">
        <form onSubmit={handleGenerate} className="card card-pastel-lavender">
          <h2 className="card-title">Roadmap Inputs</h2>
          <div className="form-group">
            <label className="form-label" htmlFor="cp-role">Target Career Role</label>
            <AutocompleteInput
              id="cp-role"
              placeholder="e.g., Generative AI Engineer"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              suggestions={TARGET_ROLES}
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="cp-time">Preparation Timeframe</label>
            <select id="cp-time" className="form-select" value={timeframe} onChange={(e) => setTimeframe(e.target.value)}>
              <option value="1-month">1 Month</option>
              <option value="3-months">3 Months</option>
              <option value="6-months">6 Months</option>
            </select>
          </div>

          <button type="submit" className="btn btn-primary" disabled={generating || !targetRole.trim()}>
            {generating ? 'Generating Roadmap...' : 'Generate Career Roadmap'}
          </button>
        </form>

        <div className="card card-pastel-mint">
          <h2 className="card-title">Saved Career Plans ({plans.length})</h2>
          {loading ? (
            <div role="status" aria-label="Loading plans" aria-busy="true" style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              <SkeletonBlock width="100%" height="50px" />
              <SkeletonBlock width="100%" height="50px" />
            </div>
          ) : plans.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
              No career plans generated yet.
            </p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {plans.map((p) => (
                <li
                  key={p.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '0.65rem 0.85rem',
                    background: 'var(--bg-light)',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>{p.recommended_role}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {p.timeframe} • {p.completion_percentage}% tasks completed
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ padding: '0.35rem 0.7rem', fontSize: '0.8rem' }}
                    onClick={() => navigate('/learning-roadmap', { state: { plan: p } })}
                  >
                    Open
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {plans.length > 0 && (
        <div style={{ marginTop: '1.25rem' }}>
          <CategoryBarChart
            title="Career Roadmap Completion Progress"
            subtitle="Task completion percentage across your saved roadmaps"
            data={plans.map((p) => ({
              label: p.recommended_role.slice(0, 22),
              value: Number(p.completion_percentage || 0),
              color: CHART_COLORS.purple,
            }))}
            primaryLabel="Completion %"
            maxDomain={100}
            yLabel="%"
            summaryText={plans.map((p) => `${p.recommended_role}: ${p.completion_percentage}%`).join(', ')}
          />
        </div>
      )}
    </div>
  );
}

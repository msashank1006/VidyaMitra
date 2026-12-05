import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { listCareerPlans, toggleLearningTask } from '../services/api';

export default function LearningRoadmapPage() {
  const location = useLocation();
  const [plan, setPlan] = useState(location.state?.plan || null);
  const [loading, setLoading] = useState(!location.state?.plan);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!plan) {
      listCareerPlans()
        .then((list) => {
          if (list?.length) setPlan(list[0]);
        })
        .catch((err) => setError(err.message || 'Unable to load learning roadmap.'))
        .finally(() => setLoading(false));
    }
  }, [plan]);

  const handleToggle = async (task) => {
    setError('');
    try {
      const updated = await toggleLearningTask(task.id, !task.is_completed);
      setPlan((prev) => {
        if (!prev) return prev;
        const tasks = prev.tasks.map((t) => (t.id === updated.id ? updated : t));
        const completed = tasks.filter((t) => t.is_completed).length;
        const pct = tasks.length ? Math.round((completed / tasks.length) * 100) : 0;
        return { ...prev, tasks, completion_percentage: pct };
      });
    } catch (err) {
      setError(err.message || 'Unable to update task.');
    }
  };

  if (loading) {
    return (
      <div>
        <PageHeader title="Learning Roadmap" subtitle="Loading roadmap..." />
        <div className="card">Loading...</div>
      </div>
    );
  }

  if (!plan) {
    return (
      <div>
        <PageHeader
          title="Learning Roadmap"
          subtitle="Generate a personalized plan in Career Planner to track milestones."
          action={<Link to="/career-planner" className="btn btn-primary">Create Plan</Link>}
        />
        <div className="card">No learning roadmap generated yet.</div>
      </div>
    );
  }

  const rm = plan.roadmap;

  return (
    <div>
      <PageHeader
        title={`Roadmap: ${plan.recommended_role}`}
        subtitle={`${plan.timeframe} • ${plan.completion_percentage}% completed • ${plan.reason}`}
        action={<Link to="/career-planner" className="btn btn-secondary">All Plans</Link>}
      />

      {error && (
        <div role="alert" className="card" style={{ borderColor: '#fecaca', background: '#fef2f2', color: '#b91c1c', marginBottom: '1rem' }}>
          {error}
        </div>
      )}

      <div className="card" style={{ marginBottom: '1.25rem' }}>
        <h2 className="card-title">Interactive Milestones ({plan.completion_percentage}%)</h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
          {plan.tasks.map((t) => (
            <label
              key={t.id}
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: '0.75rem',
                padding: '0.75rem',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border-color)',
                background: t.is_completed ? 'var(--success-bg)' : 'var(--bg-light)',
                cursor: 'pointer',
              }}
            >
              <input
                type="checkbox"
                checked={t.is_completed}
                onChange={() => handleToggle(t)}
                style={{ marginTop: '0.2rem' }}
              />
              <div>
                <div style={{ fontWeight: 600, textDecoration: t.is_completed ? 'line-through' : 'none' }}>
                  {t.milestone_order}. {t.title} <span className="badge badge-purple">{t.milestone_type}</span>
                </div>
                {t.description && (
                  <div style={{ fontSize: '0.86rem', color: 'var(--text-secondary)' }}>{t.description}</div>
                )}
              </div>
            </label>
          ))}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Suggested Projects &amp; DSA Schedule</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {(rm?.suggested_projects || []).map((p, i) => <li key={`p-${i}`}><strong>Project:</strong> {p}</li>)}
            {(rm?.dsa_schedule || []).map((d, i) => <li key={`d-${i}`}>{d}</li>)}
          </ul>
        </div>
        <div className="card">
          <h2 className="card-title">Interview &amp; Placement Prep</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {(rm?.interview_prep || []).map((ip, i) => <li key={`i-${i}`}>{ip}</li>)}
            {(rm?.placement_tasks || []).map((pt, i) => <li key={`pt-${i}`}>{pt}</li>)}
          </ul>
        </div>
      </div>
    </div>
  );
}

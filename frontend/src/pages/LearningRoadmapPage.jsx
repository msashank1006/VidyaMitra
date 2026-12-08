import { useCallback, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import {
  CategoryBarChart,
  CHART_COLORS,
  DistributionDonutChart,
  ScoreGaugeChart,
} from '../components/charts/AnalyticsCharts';
import FormattedContent from '../components/FormattedContent';
import { CardGridSkeleton } from '../components/LoadingSkeleton';
import { listCareerPlans, toggleLearningTask } from '../services/api';

export default function LearningRoadmapPage() {
  const location = useLocation();
  const [plan, setPlan] = useState(location.state?.plan || null);
  const [loading, setLoading] = useState(!location.state?.plan);
  const [error, setError] = useState('');

  const loadPlan = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const list = await listCareerPlans();
      if (list?.length) setPlan(list[0]);
    } catch (err) {
      setError(err.message || 'Unable to load learning roadmap.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!plan) {
      loadPlan();
    }
  }, [plan, loadPlan]);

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
        <AuroraPageHeader title="Learning Roadmap" subtitle="Loading roadmap..." badge="Roadmap" theme="cyan" illustration="roadmap" />
        <CardGridSkeleton count={3} height="180px" />
      </div>
    );
  }

  if (!plan) {
    return (
      <div>
        <AuroraPageHeader
          title="Learning Roadmap"
          subtitle="Generate a personalized plan in Career Planner to track milestones."
          badge="Roadmap"
          theme="cyan"
          illustration="roadmap"
          action={<Link to="/career-planner" className="btn btn-primary">Create Plan</Link>}
        />
        {error ? (
          <div role="alert" className="card alert-banner alert-error">
            <p style={{ marginTop: 0 }}>{error}</p>
            <button type="button" className="btn btn-primary" onClick={loadPlan}>
              <RefreshCw size={16} />
              <span>Retry</span>
            </button>
          </div>
        ) : (
          <div className="card card-pastel-sky">No learning roadmap generated yet.</div>
        )}
      </div>
    );
  }

  const rm = plan.roadmap;
  const tasks = plan.tasks || [];
  const completedCount = tasks.filter((t) => t.is_completed).length;
  const uncompletedCount = Math.max(tasks.length - completedCount, 0);
  const inProgressCount = uncompletedCount > 0 ? 1 : 0;
  const pendingCount = Math.max(uncompletedCount - inProgressCount, 0);

  const taskDistData =
    tasks.length > 0
      ? [
          { label: 'Completed', value: completedCount, color: CHART_COLORS.emerald },
          { label: 'In-Progress (Next Focus)', value: inProgressCount, color: CHART_COLORS.purple },
          { label: 'Pending', value: pendingCount, color: CHART_COLORS.track },
        ]
      : [];

  const byMilestoneType = {};
  tasks.forEach((t) => {
    const typeKey = String(t.milestone_type || 'weekly').replace(/\b\w/g, (c) => c.toUpperCase());
    if (!byMilestoneType[typeKey]) byMilestoneType[typeKey] = { done: 0, total: 0 };
    byMilestoneType[typeKey].total += 1;
    if (t.is_completed) byMilestoneType[typeKey].done += 1;
  });
  const milestoneProgressData = Object.entries(byMilestoneType).map(([label, agg]) => ({
    label,
    value: Math.round((agg.done / agg.total) * 100),
    color: CHART_COLORS.indigo,
  }));

  const weeklyMilestones = Array.isArray(rm?.weekly_milestones) ? rm.weekly_milestones : [];

  return (
    <div>
      <AuroraPageHeader
        title={`Roadmap: ${plan.recommended_role}`}
        subtitle={`${plan.timeframe} • ${plan.completion_percentage}% completed • ${plan.reason}`}
        badge="Learning Milestones"
        theme="cyan"
        illustration="roadmap"
        action={<Link to="/career-planner" className="btn btn-aurora-outline">All Plans</Link>}
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <ScoreGaugeChart
          title="Overall Roadmap Completion"
          subtitle={`${completedCount} of ${tasks.length} tasks completed`}
          score={plan.completion_percentage}
          summaryText={`Roadmap completion is ${plan.completion_percentage}% (${completedCount} of ${tasks.length} tasks done).`}
        />
        <DistributionDonutChart
          title="Task Status Distribution"
          subtitle="Completed, next-focus in-progress, and upcoming tasks"
          data={taskDistData}
          emptyMessage="No roadmap tasks recorded yet."
          summaryText={`${completedCount} completed, ${inProgressCount} in-progress focus, ${pendingCount} pending.`}
        />
        <CategoryBarChart
          title="Milestone Progress (%)"
          subtitle="Completion rate by milestone category"
          data={milestoneProgressData}
          primaryLabel="Completed %"
          maxDomain={100}
          yLabel="%"
          emptyMessage="No milestone categories available."
          summaryText={milestoneProgressData.map((m) => `${m.label}: ${m.value}%`).join(', ')}
        />
      </div>

      {weeklyMilestones.length > 0 && (
        <div className="card card-pastel-sky" style={{ marginBottom: '1.25rem' }}>
          <h2 className="card-title">Visual Learning Roadmap Timeline</h2>
          <div className="roadmap-timeline">
            {weeklyMilestones.map((ms, idx) => {
              const linkedTask = tasks.find((t) => t.milestone_order === idx + 1);
              const isDone = Boolean(linkedTask?.is_completed);
              return (
                <div key={`ms-${idx}`} className="roadmap-timeline-item">
                  <span
                    className="roadmap-timeline-dot"
                    style={{ background: isDone ? CHART_COLORS.emerald : CHART_COLORS.purple }}
                    aria-hidden="true"
                  />
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.25rem' }}>
                    <strong style={{ color: 'var(--navy-900)', fontSize: '0.92rem' }}>
                      Week {ms.week || idx + 1}: {ms.title}
                    </strong>
                    <span className="badge badge-purple">
                      {ms.milestone_type || 'weekly'} • {ms.estimated_hours || 0}h {isDone ? '• Done' : ''}
                    </span>
                  </div>
                  {ms.description && (
                    <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                      <FormattedContent text={ms.description} compact />
                    </div>
                  )}
                  {Array.isArray(ms.resources) && ms.resources.length > 0 && (
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.3rem' }}>
                      Resources: {ms.resources.join(', ')}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="card card-pastel-lavender" style={{ marginBottom: '1.25rem' }}>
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
                  <div style={{ fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
                    <FormattedContent text={t.description} compact />
                  </div>
                )}
              </div>
            </label>
          ))}
        </div>
      </div>

      <div className="grid-2">
        <div className="card card-pastel-mint">
          <h2 className="card-title">Suggested Projects &amp; DSA Schedule</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {(rm?.suggested_projects || []).map((p, i) => (
              <li key={`p-${i}`}><strong>Project:</strong> <FormattedContent text={p} compact /></li>
            ))}
            {(rm?.dsa_schedule || []).map((d, i) => (
              <li key={`d-${i}`}><FormattedContent text={d} compact /></li>
            ))}
          </ul>
        </div>
        <div className="card card-pastel-amber">
          <h2 className="card-title">Interview &amp; Placement Prep</h2>
          <ul style={{ margin: 0, paddingLeft: '1.2rem' }}>
            {(rm?.interview_prep || []).map((ip, i) => (
              <li key={`i-${i}`}><FormattedContent text={ip} compact /></li>
            ))}
            {(rm?.placement_tasks || []).map((pt, i) => (
              <li key={`pt-${i}`}><FormattedContent text={pt} compact /></li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

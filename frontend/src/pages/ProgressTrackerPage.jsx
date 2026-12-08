import { useCallback, useEffect, useState } from 'react';
import { Award, CheckCircle2, Clock, RefreshCw, Target } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import {
  CategoryBarChart,
  CHART_COLORS,
  DistributionDonutChart,
  ScoreGaugeChart,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import { CardGridSkeleton } from '../components/LoadingSkeleton';
import StatCard from '../components/StatCard';
import { getProgress } from '../services/api';

function ProgressBar({ label, value }) {
  return (
    <div style={{ marginBottom: '0.85rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: '0.35rem' }}>
        <span style={{ fontWeight: 600 }}>{label}</span>
        <span style={{ fontWeight: 700, color: 'var(--royal-indigo)' }}>{value}%</span>
      </div>
      <div className="progress-track" style={{ height: '9px' }}>
        <div className="progress-fill" style={{ width: `${Math.min(Math.max(value, 0), 100)}%` }} />
      </div>
    </div>
  );
}

export default function ProgressTrackerPage() {
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadProgress = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getProgress();
      setProgress(data);
    } catch (err) {
      setError(err.message || 'Unable to load progress metrics.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProgress();
  }, [loadProgress]);

  if (loading) {
    return (
      <div>
        <AuroraPageHeader title="Progress Tracker" subtitle="Loading real preparation metrics..." badge="Growth Analytics" theme="emerald" illustration="progress" />
        <CardGridSkeleton count={3} height="180px" />
      </div>
    );
  }

  if (error || !progress) {
    return (
      <div>
        <AuroraPageHeader title="Progress Tracker" subtitle="Unable to load progress data." badge="Growth Analytics" theme="emerald" illustration="progress" />
        <div role="alert" className="card alert-banner alert-error">
          <p style={{ marginTop: 0 }}>{error || 'No progress data available.'}</p>
          <button type="button" className="btn btn-primary" onClick={loadProgress}>
            <RefreshCw size={16} />
            <span>Retry</span>
          </button>
        </div>
      </div>
    );
  }

  const moduleBreakdownData = [
    { label: 'Profile (20%)', value: progress.profile_completion_percentage, color: CHART_COLORS.purple },
    { label: 'Resume (25%)', value: progress.latest_resume_score, color: CHART_COLORS.indigo },
    { label: 'Skill Match (20%)', value: progress.latest_skill_match_percentage, color: CHART_COLORS.emerald },
    { label: 'Interview (15%)', value: Math.round(progress.average_interview_score), color: CHART_COLORS.amber },
    { label: 'Tasks (20%)', value: progress.task_completion_percentage, color: CHART_COLORS.navy },
  ];

  const taskDonutData =
    progress.total_tasks > 0
      ? [
          { label: 'Completed', value: progress.completed_tasks, color: CHART_COLORS.emerald },
          {
            label: 'Remaining',
            value: Math.max(progress.total_tasks - progress.completed_tasks, 0),
            color: CHART_COLORS.track,
          },
        ]
      : [];

  const resumeTrend = (progress.resume_score_history || []).map((item, idx) => ({
    label: `#${idx + 1} ${item.label}`.slice(0, 16),
    score: item.score,
  }));
  const interviewTrend = (progress.interview_score_history || []).map((item, idx) => ({
    label: `#${idx + 1} ${item.label}`.slice(0, 16),
    score: item.score,
  }));
  const skillTrend = (progress.skill_gap_history || []).map((item, idx) => ({
    label: `#${idx + 1} ${item.label}`.slice(0, 16),
    score: item.score,
  }));

  const weightedContributions = [
    { name: 'Student Profile', weight: '20%', raw: progress.profile_completion_percentage, pts: (0.2 * progress.profile_completion_percentage).toFixed(1) },
    { name: 'Latest Resume Score', weight: '25%', raw: progress.latest_resume_score, pts: (0.25 * progress.latest_resume_score).toFixed(1) },
    { name: 'Latest Skill Match', weight: '20%', raw: progress.latest_skill_match_percentage, pts: (0.2 * progress.latest_skill_match_percentage).toFixed(1) },
    { name: 'Interview Average', weight: '15%', raw: progress.average_interview_score, pts: (0.15 * progress.average_interview_score).toFixed(1) },
    { name: 'Learning Tasks', weight: '20%', raw: progress.task_completion_percentage, pts: (0.2 * progress.task_completion_percentage).toFixed(1) },
  ];

  return (
    <div>
      <AuroraPageHeader
        title="Progress Tracker"
        subtitle={`Overall Career Preparation: ${progress.overall_preparation_percentage}% (${progress.calculation_formula})`}
        badge="Career Readiness Analytics"
        theme="emerald"
        illustration="progress"
      />

      <div className="grid-4" style={{ marginBottom: '1.25rem' }}>
        <StatCard tone="ice" label="Overall Progress" value={`${progress.overall_preparation_percentage}%`} helper="Weighted readiness" icon={Award} />
        <StatCard tone="mint" label="Completed Tasks" value={`${progress.completed_tasks}/${progress.total_tasks}`} helper={`${progress.task_completion_percentage}% roadmap tasks`} icon={CheckCircle2} />
        <StatCard tone="lavender" label="Interview Avg" value={`${progress.average_interview_score}`} helper={`${progress.interview_score_history.length} scored sessions`} icon={Clock} />
        <StatCard tone="peach" label="Saved Skills" value={`${progress.skills_count}`} helper={`${progress.latest_skill_match_percentage}% latest role match`} icon={Target} />
      </div>

      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <ScoreGaugeChart
          title="Overall Career Preparation"
          subtitle={progress.calculation_formula}
          score={progress.overall_preparation_percentage}
          summaryText={`Overall preparation score is ${progress.overall_preparation_percentage}%.`}
        />
        <DistributionDonutChart
          title="Learning Completion"
          subtitle={`${progress.completed_tasks} of ${progress.total_tasks} roadmap tasks done`}
          data={taskDonutData}
          emptyMessage="Create a career roadmap to track learning completion."
          summaryText={
            progress.total_tasks > 0
              ? `${progress.completed_tasks} completed and ${Math.max(progress.total_tasks - progress.completed_tasks, 0)} remaining tasks.`
              : 'No learning tasks yet.'
          }
        />
        <div className="card card-pastel-sky">
          <h2 className="card-title">Documented Calculation</h2>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: 0 }}>
            {progress.calculation_formula}
          </p>
          <div className="md-table-wrap" style={{ margin: 0 }}>
            <table className="md-table">
              <thead>
                <tr>
                  <th>Module</th>
                  <th>Weight</th>
                  <th>Score</th>
                  <th>Contribution</th>
                </tr>
              </thead>
              <tbody>
                {weightedContributions.map((row) => (
                  <tr key={row.name}>
                    <td>{row.name}</td>
                    <td>{row.weight}</td>
                    <td>{row.raw}%</td>
                    <td><strong>{row.pts} pts</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
        <CategoryBarChart
          title="Module Readiness Comparison"
          subtitle="Current percentage score in each weighted preparation dimension"
          data={moduleBreakdownData}
          primaryLabel="Score (%)"
          maxDomain={100}
          yLabel="%"
          summaryText={moduleBreakdownData.map((m) => `${m.label}: ${m.value}%`).join(', ')}
        />
        <TrendLineChart
          title="Resume Score Trends"
          subtitle="Overall resume rubric scores over time"
          data={resumeTrend}
          seriesLabel="Resume Score"
          xLabel="Evaluation"
          yLabel="Score"
          emptyMessage="Evaluate a resume to track score trends."
          summaryText={`${resumeTrend.length} resume score point(s) recorded.`}
        />
      </div>

      <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
        <TrendLineChart
          title="Interview Performance Trends"
          subtitle="Scored mock interview sessions over time"
          data={interviewTrend}
          seriesLabel="Interview Score"
          xLabel="Session"
          yLabel="Score"
          emptyMessage="Complete a mock interview to track performance trends."
          summaryText={`${interviewTrend.length} scored interview session(s) recorded.`}
        />
        <TrendLineChart
          title="Skill Match Development History"
          subtitle={`Role match % across analyses (${progress.skills_count} skills saved)`}
          data={skillTrend}
          seriesLabel="Skill Match %"
          xLabel="Analysis"
          yLabel="Match %"
          emptyMessage="Run Skill Gap Analyzer to track role skill match history."
          summaryText={`${skillTrend.length} skill gap analysis point(s) recorded.`}
        />
      </div>

      <div className="card card-pastel-lavender">
        <h2 className="card-title">Module Progress Bars</h2>
        <ProgressBar label="Student Profile" value={progress.profile_completion_percentage} />
        <ProgressBar label="Latest Resume Score" value={progress.latest_resume_score} />
        <ProgressBar label="Latest Skill Match" value={progress.latest_skill_match_percentage} />
        <ProgressBar label="Interview Average" value={Math.round(progress.average_interview_score)} />
        <ProgressBar label="Learning Tasks" value={progress.task_completion_percentage} />
      </div>
    </div>
  );
}

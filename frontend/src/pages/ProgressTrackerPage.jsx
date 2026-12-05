import { useEffect, useState } from 'react';
import { Award, CheckCircle2, Clock, Target } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import { getProgress } from '../services/api';

function ProgressBar({ label, value }) {
  return (
    <div style={{ marginBottom: '0.85rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: '0.3rem' }}>
        <span style={{ fontWeight: 600 }}>{label}</span>
        <span>{value}%</span>
      </div>
      <div style={{ width: '100%', height: '8px', background: 'var(--border-color)', borderRadius: '999px', overflow: 'hidden' }}>
        <div style={{ width: `${Math.min(Math.max(value, 0), 100)}%`, height: '100%', background: 'linear-gradient(90deg, var(--purple-600), #4f46e5)' }} />
      </div>
    </div>
  );
}

export default function ProgressTrackerPage() {
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    getProgress()
      .then((data) => setProgress(data))
      .catch((err) => setError(err.message || 'Unable to load progress metrics.'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div>
        <PageHeader title="Progress Tracker" subtitle="Loading real preparation metrics..." />
        <div className="card">Loading...</div>
      </div>
    );
  }

  if (error || !progress) {
    return (
      <div>
        <PageHeader title="Progress Tracker" subtitle="Unable to load progress data." />
        <div role="alert" className="card" style={{ borderColor: '#fecaca', background: '#fef2f2', color: '#b91c1c' }}>
          {error || 'No progress data available.'}
        </div>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Progress Tracker"
        subtitle={`Overall Career Preparation: ${progress.overall_preparation_percentage}% (${progress.calculation_formula})`}
      />

      <div className="grid-4" style={{ marginBottom: '1.25rem' }}>
        <StatCard label="Overall Progress" value={`${progress.overall_preparation_percentage}%`} helper="Weighted readiness" icon={Award} />
        <StatCard label="Completed Tasks" value={`${progress.completed_tasks}/${progress.total_tasks}`} helper={`${progress.task_completion_percentage}% roadmap tasks`} icon={CheckCircle2} />
        <StatCard label="Interview Avg" value={`${progress.average_interview_score}`} helper={`${progress.interview_score_history.length} scored sessions`} icon={Clock} />
        <StatCard label="Saved Skills" value={`${progress.skills_count}`} helper={`${progress.latest_skill_match_percentage}% latest role match`} icon={Target} />
      </div>

      <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
        <div className="card">
          <h2 className="card-title">Module Breakdown</h2>
          <ProgressBar label="Student Profile" value={progress.profile_completion_percentage} />
          <ProgressBar label="Latest Resume Score" value={progress.latest_resume_score} />
          <ProgressBar label="Latest Skill Match" value={progress.latest_skill_match_percentage} />
          <ProgressBar label="Interview Average" value={Math.round(progress.average_interview_score)} />
          <ProgressBar label="Learning Tasks" value={progress.task_completion_percentage} />
        </div>

        <div className="card">
          <h2 className="card-title">Score History</h2>
          {progress.resume_score_history.length === 0 && progress.interview_score_history.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', margin: 0 }}>
              No completed resume evaluations or interviews yet.
            </p>
          ) : (
            <ul style={{ margin: 0, paddingLeft: '1.2rem', fontSize: '0.9rem' }}>
              {progress.resume_score_history.map((item, i) => (
                <li key={`r-${i}`}>Resume ({item.label}): <strong>{item.score}/100</strong></li>
              ))}
              {progress.interview_score_history.map((item, i) => (
                <li key={`i-${i}`}>Interview ({item.label}): <strong>{item.score}/100</strong></li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

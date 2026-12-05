import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  FileCheck2,
  Target,
  Mic,
  Map,
  Compass,
  Bot,
  TrendingUp,
  User,
  ArrowRight,
  RefreshCw,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import { getDashboard } from '../services/api';

const quickAccessModules = [
  { to: '/resume-evaluator', label: 'Resume Evaluator', desc: 'Upload PDF/DOCX for AI feedback', icon: FileCheck2 },
  { to: '/skill-gap', label: 'Skill Gap Analyzer', desc: 'Compare skills to target roles', icon: Target },
  { to: '/interview-trainer', label: 'Interview Trainer', desc: 'Technical & HR mock practice', icon: Mic },
  { to: '/career-planner', label: 'Career Planner', desc: 'Build personalized roadmaps', icon: Compass },
  { to: '/assistant', label: 'AI Career Assistant', desc: 'RAG-powered career guidance', icon: Bot },
  { to: '/progress', label: 'Progress Tracker', desc: 'Monitor learning milestones', icon: TrendingUp },
  { to: '/profile', label: 'Student Profile', desc: 'Update academics & skills', icon: User },
];

export default function DashboardPage() {
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getDashboard();
      setDashboard(data);
    } catch (err) {
      setError(err.message || 'Unable to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  if (loading) {
    return (
      <div>
        <PageHeader title="Student Dashboard" subtitle="Loading your personalized career workspace..." />
        <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
          {[1, 2, 3, 4].map((idx) => (
            <div key={idx} className="card" style={{ minHeight: '110px', opacity: 0.65 }}>
              <div className="stat-label">Loading...</div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div>
        <PageHeader title="Student Dashboard" subtitle="Unable to fetch your workspace summary." />
        <div className="card" role="alert" style={{ borderColor: '#fecaca', background: '#fef2f2' }}>
          <p style={{ color: '#b91c1c', marginTop: 0 }}>{error}</p>
          <button type="button" className="btn btn-primary" onClick={loadDashboard}>
            <RefreshCw size={16} />
            <span>Retry</span>
          </button>
        </div>
      </div>
    );
  }

  const completion = dashboard?.profile_completion || {
    percentage: 0,
    completed_fields: 0,
    total_fields: 12,
    missing_suggestions: [],
  };

  const recentActivity = Array.isArray(dashboard?.recent_activity)
    ? dashboard.recent_activity
    : [];

  return (
    <div>
      <PageHeader
        title={`Welcome, ${dashboard?.welcome_name || 'Student'}`}
        subtitle={
          dashboard.target_role
            ? `Target Role: ${dashboard.target_role}`
            : 'Complete your Student Profile to personalize your career roadmap.'
        }
        action={
          <Link to="/profile" className="btn btn-primary">
            Edit Profile
          </Link>
        }
      />

      {/* Profile Completion Bar */}
      <div className="card" style={{ marginBottom: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap', marginBottom: '0.6rem' }}>
          <div>
            <h2 className="card-title" style={{ marginBottom: '0.15rem' }}>
              Profile Completion: {completion.percentage}%
            </h2>
            <span style={{ fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
              {completion.completed_fields} of {completion.total_fields} profile sections completed
            </span>
          </div>
          <Link to="/profile" className="btn btn-secondary">
            {completion.percentage === 100 ? 'Review Profile' : 'Complete Profile'}
          </Link>
        </div>
        <div
          role="progressbar"
          aria-valuenow={completion.percentage}
          aria-valuemin={0}
          aria-valuemax={100}
          style={{
            width: '100%',
            height: '10px',
            background: 'var(--border-color)',
            borderRadius: '999px',
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              width: `${completion.percentage}%`,
              height: '100%',
              background: 'linear-gradient(90deg, var(--purple-600), #4f46e5)',
              transition: 'width 0.3s ease',
            }}
          />
        </div>
        {completion.missing_suggestions.length > 0 && (
          <p style={{ margin: '0.7rem 0 0', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            Next suggested: {completion.missing_suggestions.slice(0, 3).join(' • ')}
          </p>
        )}
      </div>

      {/* Real Database Statistics */}
      <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
        <StatCard
          label="Resume Evaluations"
          value={
            dashboard.latest_resume_score !== null
              ? `${dashboard.latest_resume_score}/100`
              : `${dashboard.analyses_count}`
          }
          helper={
            dashboard.analyses_count > 0
              ? `${dashboard.analyses_count} completed analysis`
              : `${dashboard.resumes_count} uploaded • Evaluation in Phase 9–10`
          }
          icon={FileCheck2}
        />
        <StatCard
          label="Saved Skills"
          value={`${dashboard.skills_count}`}
          helper={`${dashboard.technical_skills_count} technical • ${dashboard.soft_skills_count} soft • ${dashboard.skill_gaps_count} gap analyses`}
          icon={Target}
        />
        <StatCard
          label="Interview Practice"
          value={`${dashboard.completed_interviews_count}`}
          helper={
            dashboard.average_interview_score !== null
              ? `Avg score: ${dashboard.average_interview_score}/100`
              : `${dashboard.interview_sessions_count} total sessions`
          }
          icon={Mic}
        />
        <StatCard
          label="Learning Tasks"
          value={`${dashboard.completed_learning_tasks}/${dashboard.total_learning_tasks}`}
          helper={`${dashboard.career_plans_count} active career plan(s)`}
          icon={Map}
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Quick Access Modules</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem', marginTop: '0.85rem' }}>
            {quickAccessModules.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className="btn btn-secondary"
                  style={{ justifyContent: 'space-between', padding: '0.7rem 1rem' }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.65rem', textAlign: 'left' }}>
                    <Icon size={17} color="var(--purple-600)" />
                    <span>
                      <strong>{item.label}</strong>
                      <span style={{ display: 'block', fontSize: '0.78rem', fontWeight: 400, color: 'var(--text-muted)' }}>
                        {item.desc}
                      </span>
                    </span>
                  </span>
                  <ArrowRight size={16} />
                </Link>
              );
            })}
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">Recent Activity</h2>
          {recentActivity.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', marginTop: '0.75rem' }}>
              No recorded activity yet. Update your Student Profile or add skills to see your
              activity history here.
            </p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, margin: '0.75rem 0 0', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {recentActivity.map((act, idx) => (
                <li
                  key={`${act.type}-${idx}`}
                  style={{
                    padding: '0.7rem 0.9rem',
                    borderRadius: 'var(--radius-sm)',
                    background: 'var(--bg-light)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--navy-900)' }}>
                    {act.description}
                  </div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                    {new Date(act.timestamp).toLocaleString()}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

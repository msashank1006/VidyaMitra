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
  Sparkles,
} from 'lucide-react';
import {
  CategoryBarChart,
  CHART_COLORS,
  DistributionDonutChart,
  ScoreGaugeChart,
  TrendLineChart,
} from '../components/charts/AnalyticsCharts';
import { DashboardSkeleton } from '../components/LoadingSkeleton';
import { AuroraWaveBackdrop, CareerJourneyBannerIllustration } from '../components/MidnightAuroraAssets';
import PageHeader from '../components/PageHeader';
import { ProfileAvatar } from '../components/ProfileAvatar';
import StatCard from '../components/StatCard';
import { useAuth } from '../context/AuthContext';
import { getDashboard, getProgress } from '../services/api';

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
  const { user } = useAuth();
  const [dashboard, setDashboard] = useState(null);
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [dashData, progData] = await Promise.all([
        getDashboard(),
        getProgress().catch(() => null),
      ]);
      setDashboard(dashData);
      setProgress(
        progData && typeof progData.overall_preparation_percentage === 'number'
          ? progData
          : null
      );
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
        <DashboardSkeleton />
      </div>
    );
  }

  if (error) {
    return (
      <div>
        <PageHeader title="Student Dashboard" subtitle="Unable to fetch your workspace summary." />
        <div className="card alert-banner alert-error" role="alert">
          <p style={{ marginTop: 0 }}>{error}</p>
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

  const otherSkillsCount = Math.max(
    (dashboard?.skills_count || 0) -
      (dashboard?.technical_skills_count || 0) -
      (dashboard?.soft_skills_count || 0),
    0
  );
  const skillStatsData =
    (dashboard?.skills_count || 0) > 0
      ? [
          { label: 'Technical', value: dashboard.technical_skills_count || 0, color: CHART_COLORS.purple },
          { label: 'Soft', value: dashboard.soft_skills_count || 0, color: CHART_COLORS.indigo },
          { label: 'Domain / Other', value: otherSkillsCount, color: CHART_COLORS.cyan },
        ]
      : [];

  const totalTasks = dashboard?.total_learning_tasks || 0;
  const completedTasks = dashboard?.completed_learning_tasks || 0;
  const remainingTasks = Math.max(totalTasks - completedTasks, 0);
  const taskDonutData =
    totalTasks > 0
      ? [
          { label: 'Completed', value: completedTasks, color: CHART_COLORS.emerald },
          { label: 'Remaining', value: remainingTasks, color: CHART_COLORS.track },
        ]
      : [];

  const interviewTrendData = (progress?.interview_score_history || []).map((item, idx) => ({
    label: `S${idx + 1}`,
    score: item.score,
    session: item.label,
  }));

  const readinessScore =
    progress?.overall_preparation_percentage ?? completion.percentage;
  const readinessSubtitle = progress?.calculation_formula
    ? `Weighted score (${progress.calculation_formula})`
    : 'Based on profile completion until module scores are recorded';
  const taskPct = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;

  return (
    <div>
      {/* Midnight Aurora Welcome Banner */}
      <section className="dashboard-welcome-banner" aria-label="Career Workspace Overview">
        <AuroraWaveBackdrop variant="banner" />
        <div className="welcome-banner-content">
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', marginBottom: '0.55rem', flexWrap: 'wrap' }}>
            <ProfileAvatar
              name={dashboard?.welcome_name || user?.full_name || 'Student'}
              avatarUrl={dashboard?.avatar_url || user?.avatar_url || ''}
              size={62}
            />
            <div>
              <div className="welcome-kicker" style={{ marginBottom: '0.35rem' }}>
                <Sparkles size={13} />
                <span>Midnight Aurora Workspace</span>
              </div>
              <h1 className="welcome-banner-title" style={{ marginBottom: 0 }}>
                Welcome, {dashboard?.welcome_name || 'Student'}
              </h1>
            </div>
          </div>
          <p className="welcome-banner-subtitle">
            {dashboard.target_role
              ? `Target Role: ${dashboard.target_role} • Readiness: ${readinessScore}%`
              : 'Complete your Student Profile to personalize your AI career roadmap.'}
          </p>
          <div className="welcome-banner-actions">
            <Link to="/profile" className="btn btn-primary">
              Edit Profile
            </Link>
            <Link to="/assistant" className="btn btn-aurora-outline">
              Ask AI Assistant
            </Link>
          </div>
        </div>
        <CareerJourneyBannerIllustration />
      </section>

      {/* Profile Completion Bar */}
      <div className="card card-glass" style={{ marginBottom: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap', marginBottom: '0.65rem' }}>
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
          className="progress-track"
        >
          <div
            className="progress-fill"
            style={{ width: `${completion.percentage}%` }}
          />
        </div>
        {completion.missing_suggestions.length > 0 && (
          <p style={{ margin: '0.7rem 0 0', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            Next suggested: {completion.missing_suggestions.slice(0, 3).join(' • ')}
          </p>
        )}
      </div>

      {/* Real Database Pastel Summary Cards */}
      <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
        <StatCard
          tone="ice"
          label="Resume Evaluations"
          value={
            dashboard.latest_resume_score !== null
              ? `${dashboard.latest_resume_score}/100`
              : `${dashboard.analyses_count}`
          }
          helper={
            dashboard.analyses_count > 0
              ? `${dashboard.analyses_count} completed analysis`
              : `${dashboard.resumes_count} uploaded • Ready to evaluate`
          }
          icon={FileCheck2}
        />
        <StatCard
          tone="lavender"
          label="Saved Skills"
          value={`${dashboard.skills_count}`}
          helper={`${dashboard.technical_skills_count} technical • ${dashboard.soft_skills_count} soft • ${dashboard.skill_gaps_count} gap analyses`}
          icon={Target}
        />
        <StatCard
          tone="mint"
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
          tone="peach"
          label="Learning Tasks"
          value={`${dashboard.completed_learning_tasks}/${dashboard.total_learning_tasks}`}
          helper={`${dashboard.career_plans_count} active career plan(s)`}
          icon={Map}
        />
      </div>

      {/* Visual Analytics Overview */}
      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <ScoreGaugeChart
          title="Career Readiness"
          subtitle={readinessSubtitle}
          score={readinessScore}
          summaryText={`Overall career readiness is ${readinessScore}%.`}
        />
        <ScoreGaugeChart
          title="Latest Resume Score"
          subtitle={dashboard.latest_resume_role ? `Role: ${dashboard.latest_resume_role}` : 'Evaluated via GroqCloud rubric'}
          score={dashboard.latest_resume_score}
          unit="/100"
          color={CHART_COLORS.indigo}
          emptyMessage="Upload and evaluate a resume to see your score."
          summaryText={
            dashboard.latest_resume_score !== null
              ? `Latest resume evaluation score is ${dashboard.latest_resume_score} out of 100.`
              : 'No resume evaluations recorded yet.'
          }
        />
        <DistributionDonutChart
          title="Learning Task Completion"
          subtitle={`${dashboard.career_plans_count} career plan(s) • ${taskPct}% roadmap tasks done`}
          data={taskDonutData}
          emptyMessage="Generate a career roadmap to track learning tasks."
          summaryText={
            totalTasks > 0
              ? `${completedTasks} of ${totalTasks} roadmap tasks completed (${taskPct}%).`
              : 'No roadmap tasks created yet.'
          }
        />
      </div>

      <div className="grid-2" style={{ marginBottom: '1.5rem' }}>
        <CategoryBarChart
          title="Skill Development Breakdown"
          subtitle="Verified profile & resume skills by category"
          data={skillStatsData}
          primaryLabel="Skills"
          yLabel="Count"
          emptyMessage="Add skills in Student Profile or analyze a resume."
          summaryText={
            skillStatsData.length > 0
              ? `${dashboard.skills_count} saved skills (${dashboard.technical_skills_count} technical, ${dashboard.soft_skills_count} soft, ${otherSkillsCount} domain/other).`
              : 'No skills saved yet.'
          }
        />
        <TrendLineChart
          title="Interview Performance Trend"
          subtitle="Completed mock interview session scores"
          data={interviewTrendData}
          seriesLabel="Interview Score"
          xLabel="Session"
          yLabel="Score"
          emptyMessage="Complete a mock interview session to track score trends."
          summaryText={
            interviewTrendData.length > 0
              ? `${interviewTrendData.length} completed interview session(s) tracked; latest score ${interviewTrendData[interviewTrendData.length - 1].score}/100.`
              : 'No completed interview sessions yet.'
          }
        />
      </div>

      <div className="grid-2">
        <div className="card card-pastel-sky">
          <h2 className="card-title">Quick Access Modules</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem', marginTop: '0.85rem' }}>
            {quickAccessModules.map((item) => {
              const Icon = item.icon;
              return (
                <Link key={item.to} to={item.to} className="module-tile">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.7rem', textAlign: 'left' }}>
                    <span className="stat-icon" style={{ width: '36px', height: '36px', borderRadius: '10px' }}>
                      <Icon size={17} />
                    </span>
                    <span>
                      <strong style={{ display: 'block', fontSize: '0.92rem' }}>{item.label}</strong>
                      <span style={{ display: 'block', fontSize: '0.78rem', fontWeight: 400, color: 'var(--text-muted)' }}>
                        {item.desc}
                      </span>
                    </span>
                  </span>
                  <ArrowRight size={16} className="module-tile-arrow" />
                </Link>
              );
            })}
          </div>
        </div>

        <div className="card card-pastel-lavender">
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
                    padding: '0.75rem 0.95rem',
                    borderRadius: 'var(--radius-sm)',
                    background: 'var(--ice-white)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--midnight-navy)' }}>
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

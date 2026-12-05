import { Link } from 'react-router-dom';
import { FileCheck2, Target, Mic, Map, ArrowRight } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import ModuleNotice from '../components/ModuleNotice';

export default function DashboardPage() {
  return (
    <div>
      <PageHeader
        title="Student Dashboard"
        subtitle="Your career readiness overview, resume evaluations, skill gaps, and roadmap progress."
        action={
          <Link to="/resume-evaluator" className="btn btn-primary">
            Upload Resume
          </Link>
        }
      />

      <ModuleNotice message="Dashboard metrics will populate dynamically from your authenticated SQLite records once backend integration is complete." />

      <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
        <StatCard label="Resume Evaluations" value="—" helper="No evaluations yet" icon={FileCheck2} />
        <StatCard label="Detected Skills" value="—" helper="Upload a resume to extract" icon={Target} />
        <StatCard label="Mock Interviews" value="—" helper="0 sessions completed" icon={Mic} />
        <StatCard label="Roadmap Milestones" value="—" helper="No active plan" icon={Map} />
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Quick Actions</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Start with any VidyaMitra module below:
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', marginTop: '1rem' }}>
            <Link to="/resume-evaluator" className="btn btn-secondary" style={{ justifyContent: 'space-between' }}>
              <span>1. Evaluate Your Resume</span>
              <ArrowRight size={16} />
            </Link>
            <Link to="/skill-gap" className="btn btn-secondary" style={{ justifyContent: 'space-between' }}>
              <span>2. Analyze Skill Gaps</span>
              <ArrowRight size={16} />
            </Link>
            <Link to="/interview-trainer" className="btn btn-secondary" style={{ justifyContent: 'space-between' }}>
              <span>3. Practice Mock Interviews</span>
              <ArrowRight size={16} />
            </Link>
            <Link to="/career-planner" className="btn btn-secondary" style={{ justifyContent: 'space-between' }}>
              <span>4. Generate Career Roadmap</span>
              <ArrowRight size={16} />
            </Link>
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">Recent Activity</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem' }}>
            No recorded activity yet. Your resume uploads, skill analyses, interview sessions,
            and completed learning tasks will appear here.
          </p>
        </div>
      </div>
    </div>
  );
}

import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import ModuleNotice from '../components/ModuleNotice';
import { CheckCircle2, Clock, Award } from 'lucide-react';

export default function ProgressTrackerPage() {
  return (
    <div>
      <PageHeader
        title="Progress Tracker"
        subtitle="Monitor completed roadmap tasks, interview practice consistency, and resume iterations."
      />

      <ModuleNotice message="Progress metrics and completion timelines will sync with SQLite in Phase 17." />

      <div className="grid-3" style={{ marginBottom: '1.25rem' }}>
        <StatCard label="Completed Tasks" value="0 / 0" helper="No active roadmap" icon={CheckCircle2} />
        <StatCard label="Interview Practice" value="0" helper="Sessions completed" icon={Clock} />
        <StatCard label="Resume Versions" value="0" helper="Uploaded resumes" icon={Award} />
      </div>

      <div className="card">
        <h2 className="card-title">Milestone Timeline</h2>
        <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
          Your chronological learning and placement preparation progress will appear here once
          you start completing tasks.
        </p>
      </div>
    </div>
  );
}

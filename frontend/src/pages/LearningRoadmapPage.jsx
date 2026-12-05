import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function LearningRoadmapPage() {
  return (
    <div>
      <PageHeader
        title="Learning Roadmap"
        subtitle="Track weekly milestones, monthly goals, suggested projects, and placement prep tasks."
        action={
          <Link to="/career-planner" className="btn btn-primary">
            Create New Plan
          </Link>
        }
      />

      <ModuleNotice message="Interactive milestone checkboxes and task persistence (PUT /api/career/tasks/{id}) will be wired in Phase 16." />

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Weekly Milestones</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            Generate a roadmap from the Career Planner to view your structured weekly tasks.
          </p>
        </div>

        <div className="card">
          <h2 className="card-title">Monthly Milestones &amp; Projects</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.92rem', margin: 0 }}>
            Suggested hands-on projects and placement preparation activities will appear here.
          </p>
        </div>
      </div>
    </div>
  );
}

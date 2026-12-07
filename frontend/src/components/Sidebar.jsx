import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  User,
  FileUp,
  FileCheck2,
  Target,
  MessageSquareCode,
  Mic,
  Compass,
  Map,
  Bot,
  TrendingUp,
  Settings,
} from 'lucide-react';

const navGroups = [
  {
    label: 'Overview',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/profile', label: 'Student Profile', icon: User },
      { to: '/progress', label: 'Progress Tracker', icon: TrendingUp },
    ],
  },
  {
    label: 'Resume & Skills',
    items: [
      { to: '/resume-evaluator', label: 'Resume Evaluator', icon: FileUp },
      { to: '/resume-report', label: 'Resume Report', icon: FileCheck2 },
      { to: '/skill-gap', label: 'Skill Gap Analyzer', icon: Target },
    ],
  },
  {
    label: 'Interview & Career',
    items: [
      { to: '/interview-trainer', label: 'Interview Trainer', icon: MessageSquareCode },
      { to: '/mock-interview', label: 'Mock Interview', icon: Mic },
      { to: '/career-planner', label: 'Career Planner', icon: Compass },
      { to: '/learning-roadmap', label: 'Learning Roadmap', icon: Map },
    ],
  },
  {
    label: 'AI Mentor & Account',
    items: [
      { to: '/assistant', label: 'AI Career Assistant', icon: Bot },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
];

export default function Sidebar({ isOpen, onClose }) {
  return (
    <>
      <div
        className={`sidebar-backdrop ${isOpen ? 'open' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className={`sidebar ${isOpen ? 'open' : ''}`} aria-label="Workspace navigation">
        {navGroups.map((group) => (
          <div key={group.label}>
            <div className="sidebar-section-label">{group.label}</div>
            {group.items.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={onClose}
                  className={({ isActive }) =>
                    `sidebar-link ${isActive ? 'active' : ''}`
                  }
                >
                  <Icon size={18} className="sidebar-link-icon" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </div>
        ))}
      </aside>
    </>
  );
}

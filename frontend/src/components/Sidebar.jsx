import { NavLink } from 'react-router-dom';
import {
  Bot,
  ChevronLeft,
  ChevronRight,
  Compass,
  EyeOff,
  FileCheck2,
  FileUp,
  LayoutDashboard,
  Map,
  MessageSquareCode,
  Mic,
  Settings,
  Target,
  TrendingUp,
  User,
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

export default function Sidebar({
  isOpen,
  mode = 'expanded',
  onChangeMode,
  onClose,
}) {
  const isCollapsed = mode === 'collapsed';
  const isHidden = mode === 'hidden';

  return (
    <>
      <div
        className={`sidebar-backdrop ${isOpen ? 'open' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className={`sidebar ${isOpen ? 'open' : ''}`}
        data-sidebar-mode={mode}
        aria-label="Workspace navigation"
        aria-hidden={isHidden && !isOpen ? 'true' : undefined}
      >
        <div className="sidebar-controls-row">
          <button
            type="button"
            className="sidebar-mini-btn"
            onClick={() => onChangeMode?.(isCollapsed ? 'expanded' : 'collapsed')}
            aria-expanded={!isCollapsed}
            aria-label={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={isCollapsed ? 'Expand sidebar' : 'Collapse to icon rail'}
          >
            {isCollapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
            {!isCollapsed && <span>Collapse</span>}
          </button>

          {!isCollapsed && (
            <button
              type="button"
              className="sidebar-mini-btn"
              onClick={() => onChangeMode?.('hidden')}
              aria-label="Hide sidebar"
              title="Hide sidebar"
            >
              <EyeOff size={14} />
              <span>Hide</span>
            </button>
          )}
        </div>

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
                  title={isCollapsed ? item.label : undefined}
                  aria-label={item.label}
                  className={({ isActive }) =>
                    `sidebar-link ${isActive ? 'active' : ''}`
                  }
                >
                  <Icon size={18} className="sidebar-link-icon" />
                  <span className="sidebar-link-label">{item.label}</span>
                </NavLink>
              );
            })}
          </div>
        ))}
      </aside>
    </>
  );
}

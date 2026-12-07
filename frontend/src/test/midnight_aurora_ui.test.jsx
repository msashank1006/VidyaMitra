import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import App from '../App';
import { AvatarUploadModal, ProfileAvatar } from '../components/ProfileAvatar';

function mockAuthenticatedFetch(extraRoutes = {}) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    const method = (options.method || 'GET').toUpperCase();
    const key = `${method} ${path}`;
    if (extraRoutes[key]) {
      const res = typeof extraRoutes[key] === 'function' ? await extraRoutes[key](url, options) : extraRoutes[key];
      return { ok: res.ok ?? true, status: res.status ?? 200, json: async () => res.body ?? {} };
    }
    if (path === '/api/auth/csrf') return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
    if (path === '/api/auth/me') {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          id: 1,
          full_name: 'Asha Student',
          email: 'asha@example.com',
          mobile_masked: '+91******3210',
          is_mobile_verified: true,
          account_status: 'active',
          avatar_url: '',
        }),
      };
    }
    if (path === '/api/dashboard') {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          welcome_name: 'Asha Student',
          target_role: 'Backend Developer',
          avatar_url: '',
          profile_completion: { percentage: 75, completed_fields: 9, total_fields: 12, missing_suggestions: [] },
          resumes_count: 1,
          analyses_count: 1,
          latest_resume_score: 80,
          latest_resume_role: 'Backend Developer',
          skills_count: 4,
          technical_skills_count: 3,
          soft_skills_count: 1,
          skill_gaps_count: 1,
          interview_sessions_count: 1,
          completed_interviews_count: 1,
          average_interview_score: 82,
          career_plans_count: 1,
          total_learning_tasks: 4,
          completed_learning_tasks: 2,
          recent_activity: [],
        }),
      };
    }
    if (path === '/api/progress') {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          overall_preparation_percentage: 76,
          calculation_formula: '20% Profile + 25% Resume + 20% Skill Match + 15% Interview + 20% Roadmap Tasks',
          interview_score_history: [],
          resume_score_history: [],
          skill_gap_history: [],
        }),
      };
    }
    if (path === '/api/profile') {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          full_name: 'Asha Student',
          email: 'asha@example.com',
          mobile_masked: '+91******3210',
          is_mobile_verified: true,
          location: 'Bengaluru',
          bio: '',
          college: '',
          education: '',
          branch: '',
          current_year: '',
          graduation_year: null,
          academic_score: null,
          score_scale: 'cgpa_10',
          target_role: 'Backend Developer',
          preferred_industry: '',
          career_interests: '',
          experience_level: '',
          preferred_work_location: '',
          available_hours_per_week: 10,
          github_url: '',
          linkedin_url: '',
          portfolio_url: '',
          avatar_url: '',
          skills: [],
          completion: { percentage: 75, completed_fields: 9, total_fields: 12, missing_suggestions: [] },
          updated_at: '2026-12-07T10:00:00Z',
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }) };
  });
}

describe('Complete Midnight Aurora UI: Collapsible Sidebar, Avatar & Account Dropdown', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('supports expanded, collapsed, hidden sidebar states, persists preference, and highlights active link', async () => {
    mockAuthenticatedFetch();
    const user = userEvent.setup();

    const { unmount } = render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );

    const aside = await screen.findByRole('complementary', { name: /workspace navigation/i });
    expect(aside).toHaveAttribute('data-sidebar-mode', 'expanded');
    expect(within(aside).getByRole('link', { name: 'Dashboard' })).toHaveClass('active');

    // Collapse sidebar via desktop navbar toggle -> compact icon rail
    await user.click(screen.getAllByRole('button', { name: /collapse sidebar/i })[0]);
    expect(aside).toHaveAttribute('data-sidebar-mode', 'collapsed');
    expect(localStorage.getItem('vidyamitra_sidebar_mode')).toBe('collapsed');

    // Cycle via navbar toggle to hidden -> completely hides sidebar
    await user.click(screen.getAllByRole('button', { name: /hide sidebar/i })[0]);
    expect(aside).toHaveAttribute('data-sidebar-mode', 'hidden');
    expect(localStorage.getItem('vidyamitra_sidebar_mode')).toBe('hidden');

    // Restore from navbar toggle after refresh
    unmount();
    const { container } = render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(container.querySelector('aside[data-sidebar-mode="hidden"]')).not.toBeNull();
    });
    const restoredAside = container.querySelector('aside[aria-label="Workspace navigation"]');
    expect(restoredAside).toHaveAttribute('data-sidebar-mode', 'hidden');

    await user.click(screen.getByRole('button', { name: /show sidebar/i }));
    expect(restoredAside).toHaveAttribute('data-sidebar-mode', 'expanded');
    localStorage.clear();
  });

  it('renders mobile drawer toggle, account dropdown actions, and default initials avatar', async () => {
    mockAuthenticatedFetch();
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );

    await screen.findByRole('heading', { name: /welcome, asha student/i });
    // Initials "AS" shown when avatar_url is empty (multiple instances: navbar + banner)
    expect(screen.getAllByText('AS').length).toBeGreaterThanOrEqual(2);

    // Open AccountDropdown
    await user.click(screen.getByRole('button', { name: /account menu/i }));
    expect(screen.getByRole('menuitem', { name: /view profile/i })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /edit profile/i })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /settings/i })).toBeInTheDocument();

    // Navigate via dropdown to Settings
    await user.click(screen.getByRole('menuitem', { name: /settings/i }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /account & security settings/i })).toBeInTheDocument();
    });

    // Mobile drawer toggle opens sidebar
    await user.click(screen.getByRole('button', { name: /open navigation menu/i }));
    expect(screen.getByRole('complementary', { name: /workspace navigation/i })).toHaveClass('open');
  });

  it('synchronizes uploaded profile picture across ProfileAvatar and Navbar without logout', async () => {
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:mock-avatar-preview');
    globalThis.URL.revokeObjectURL = vi.fn();

    mockAuthenticatedFetch({
      'POST /api/profile/avatar': {
        ok: true,
        status: 200,
        body: {
          full_name: 'Asha Student',
          email: 'asha@example.com',
          mobile_masked: '+91******3210',
          is_mobile_verified: true,
          location: '',
          bio: '',
          college: '',
          education: '',
          branch: '',
          current_year: '',
          graduation_year: null,
          academic_score: null,
          score_scale: 'cgpa_10',
          target_role: '',
          preferred_industry: '',
          career_interests: '',
          experience_level: '',
          preferred_work_location: '',
          available_hours_per_week: 0,
          github_url: '',
          linkedin_url: '',
          portfolio_url: '',
          avatar_url: '/api/profile/avatar?v=999',
          skills: [],
          completion: { percentage: 75, completed_fields: 9, total_fields: 12, missing_suggestions: [] },
          updated_at: '2026-12-07T10:05:00Z',
        },
      },
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/profile']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );

    await screen.findByRole('button', { name: /change photo/i });
    await user.click(screen.getByRole('button', { name: /change photo/i }));

    // Invalid SVG rejected on client
    const fileInput = screen.getByLabelText(/upload profile photo/i);
    const svgFile = new File(['<svg></svg>'], 'evil.svg', { type: 'image/svg+xml' });
    await user.upload(fileInput, svgFile);
    // Note: accept attribute filters in userEvent unless applyAccept: false; test direct modal validation below too.

    const pngFile = new File(['png-data'], 'portrait.png', { type: 'image/png' });
    await user.upload(fileInput, pngFile);
    await user.click(screen.getByRole('button', { name: /save photo/i }));

    await waitFor(() => {
      const imgs = screen.getAllByAltText(/asha student's avatar/i);
      expect(imgs.length).toBeGreaterThanOrEqual(2); // Navbar + Profile banner updated immediately
      expect(imgs[0].getAttribute('src')).toContain('/api/profile/avatar?v=999');
    });
  });

  it('validates invalid and oversized image files in AvatarUploadModal and hides sidebar on fullscreen /live-interview', async () => {
    const onAvatarUpdated = vi.fn();
    render(
      <AvatarUploadModal
        isOpen
        onClose={() => {}}
        currentAvatarUrl=""
        name="Asha Student"
        onAvatarUpdated={onAvatarUpdated}
      />
    );

    const user = userEvent.setup({ applyAccept: false });
    const fileInput = screen.getByLabelText(/upload profile photo/i);

    await user.upload(fileInput, new File(['<svg/>'], 'bad.svg', { type: 'image/svg+xml' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/jpeg, png, or webp/i);

    // Oversized > 5 MB
    const big = new File([new Uint8Array(5 * 1024 * 1024 + 100)], 'huge.png', { type: 'image/png' });
    await user.upload(fileInput, big);
    expect(screen.getByRole('alert')).toHaveTextContent(/exceeds the 5 mb limit/i);

    // Default initials fallback check
    render(<ProfileAvatar name="Ravi Kumar" avatarUrl="" size={48} />);
    expect(screen.getByText('RK')).toBeInTheDocument();
  });

  it('hides regular sidebar on /live-interview route', async () => {
    mockAuthenticatedFetch();
    render(
      <MemoryRouter initialEntries={['/live-interview']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/no active live interview/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole('complementary', { name: /workspace navigation/i })).toBeNull();
  });

  it('portals AvatarUploadModal into document.body, locks/restores scroll & focus, supports Escape, and keeps profile name inside banner', async () => {
    const scrollToSpy = vi.fn();
    globalThis.scrollTo = scrollToSpy;
    Object.defineProperty(window, 'scrollY', { value: 420, writable: true, configurable: true });

    mockAuthenticatedFetch({
      'GET /api/profile': {
        ok: true,
        status: 200,
        body: {
          full_name: 'Asha Subramanian Venkatraman',
          email: 'asha@example.com',
          mobile_masked: '+91******3210',
          is_mobile_verified: true,
          location: 'Bengaluru',
          bio: '',
          college: '',
          education: '',
          branch: '',
          current_year: '',
          graduation_year: null,
          academic_score: null,
          score_scale: 'cgpa_10',
          target_role: 'Full Stack Engineer',
          preferred_industry: '',
          career_interests: '',
          experience_level: '',
          preferred_work_location: '',
          available_hours_per_week: 10,
          github_url: '',
          linkedin_url: '',
          portfolio_url: '',
          avatar_url: '',
          skills: [],
          completion: { percentage: 75, completed_fields: 9, total_fields: 12, missing_suggestions: [] },
          updated_at: '2026-12-07T10:00:00Z',
        },
      },
    });

    const user = userEvent.setup();
    const { container } = render(
      <MemoryRouter initialEntries={['/profile']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    );

    const profileHeading = await screen.findByRole('heading', { name: /asha subramanian venkatraman/i });
    const bannerEl = container.querySelector('.profile-cover-banner');
    expect(bannerEl).not.toBeNull();
    expect(bannerEl).toContainElement(profileHeading);

    const openBtn = screen.getByRole('button', { name: /change photo/i });
    openBtn.focus();
    await user.click(openBtn);

    const dialog = await screen.findByRole('dialog');
    expect(dialog.parentElement).toBe(document.body);
    expect(container.contains(dialog)).toBe(false);
    expect(document.body.style.overflow).toBe('hidden');
    expect(document.documentElement.style.overflow).toBe('hidden');

    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).toBeNull();
    });
    expect(document.body.style.overflow).toBe('');
    expect(document.documentElement.style.overflow).toBe('');
    expect(document.activeElement).toBe(openBtn);
  });
});

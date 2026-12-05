import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import App from '../App';

function mockFetchByPath(routeMap) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    const method = (options.method || 'GET').toUpperCase();
    const key = `${method} ${path}`;
    const handler = routeMap[key] || routeMap[path] || { ok: true, status: 200, body: {} };
    const result = typeof handler === 'function' ? await handler(url, options) : handler;
    return {
      ok: result.ok ?? true,
      status: result.status ?? (result.ok === false ? 400 : 200),
      json: async () => result.body ?? {},
    };
  });
}

function renderWithAuth(initialEntries) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>
  );
}

const SAMPLE_USER = {
  id: 1,
  full_name: 'Asha Rao',
  email: 'asha@example.com',
  mobile_masked: '+91******3210',
  is_mobile_verified: true,
  account_status: 'active',
};

describe('Phase 8 Dashboard and Student Profile', () => {
  it('renders personalized dashboard with real SQLite metrics and empty activity', async () => {
    mockFetchByPath({
      'GET /api/auth/csrf': { body: { csrf_token: 'csrf123' } },
      'GET /api/auth/me': { body: SAMPLE_USER },
      'GET /api/health': { body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      'GET /api/dashboard': {
        body: {
          welcome_name: 'Asha Rao',
          target_role: 'Backend Developer',
          profile_completion: {
            percentage: 50,
            completed_fields: 6,
            total_fields: 12,
            missing_suggestions: ['Add your CGPA or percentage'],
          },
          resumes_count: 0,
          analyses_count: 0,
          latest_resume_score: null,
          latest_resume_role: '',
          skills_count: 2,
          technical_skills_count: 2,
          soft_skills_count: 0,
          skill_gaps_count: 0,
          interview_sessions_count: 0,
          completed_interviews_count: 0,
          average_interview_score: null,
          career_plans_count: 0,
          total_learning_tasks: 0,
          completed_learning_tasks: 0,
          recent_activity: [],
        },
      },
    });

    renderWithAuth(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /welcome, asha rao/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/profile completion: 50%/i)).toBeInTheDocument();
    expect(screen.getByText(/no recorded activity yet/i)).toBeInTheDocument();
  });

  it('shows error state and retry button when dashboard fails to load', async () => {
    mockFetchByPath({
      'GET /api/auth/csrf': { body: { csrf_token: 'csrf123' } },
      'GET /api/auth/me': { body: SAMPLE_USER },
      'GET /api/health': { body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      'GET /api/dashboard': { ok: false, status: 500, body: { detail: 'Failed to load dashboard.' } },
    });

    renderWithAuth(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/failed to load dashboard/i);
    });
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('loads profile, edits fields, shows unsaved notice, and saves changes', async () => {
    const user = userEvent.setup();
    const initialProfile = {
      full_name: 'Asha Rao',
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
      skills: [],
      completion: { percentage: 8, completed_fields: 1, total_fields: 12, missing_suggestions: [] },
      updated_at: '2026-12-05T10:00:00+00:00',
    };

    mockFetchByPath({
      'GET /api/auth/csrf': { body: { csrf_token: 'csrf123' } },
      'GET /api/auth/me': { body: SAMPLE_USER },
      'GET /api/health': { body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      'GET /api/profile': { body: initialProfile },
      'PATCH /api/profile': {
        body: {
          ...initialProfile,
          location: 'Bengaluru',
          completion: { percentage: 17, completed_fields: 2, total_fields: 12, missing_suggestions: [] },
        },
      },
    });

    renderWithAuth(['/profile']);

    await waitFor(() => {
      expect(screen.getByLabelText(/registered email/i)).toHaveValue('asha@example.com');
    });

    await user.type(screen.getByLabelText(/^location$/i), 'Bengaluru');
    expect(screen.getByText(/you have unsaved profile changes/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /save profile/i }));

    await waitFor(() => {
      expect(screen.getByText(/profile saved successfully/i)).toBeInTheDocument();
    });
  });

  it('shows prefix-matched autocomplete suggestions (max 6), supports keyboard selection, and allows custom values', async () => {
    const user = userEvent.setup();
    const initialProfile = {
      full_name: 'Asha Rao',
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
      skills: [],
      completion: { percentage: 8, completed_fields: 1, total_fields: 12, missing_suggestions: [] },
      updated_at: '2026-12-05T10:00:00+00:00',
    };

    mockFetchByPath({
      'GET /api/auth/csrf': { body: { csrf_token: 'csrf123' } },
      'GET /api/auth/me': { body: SAMPLE_USER },
      'GET /api/health': { body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      'GET /api/profile': { body: initialProfile },
    });

    renderWithAuth(['/profile']);

    const locInput = await screen.findByLabelText(/^location$/i);
    await user.type(locInput, 'vij');

    expect(screen.getByRole('option', { name: 'Vijayawada, Andhra Pradesh' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Vijayapura, Karnataka' })).toBeInTheDocument();

    // Keyboard selection
    await user.keyboard('{ArrowDown}{Enter}');
    expect(locInput).toHaveValue('Vijayawada, Andhra Pradesh');

    // Skill prefix match ("py") & custom value support
    const skillInput = screen.getByLabelText(/new skill name/i);
    await user.type(skillInput, 'py');
    const listbox = screen.getByRole('listbox');
    const options = within(listbox).getAllByRole('option');
    expect(options.length).toBeLessThanOrEqual(6);
    expect(screen.getByRole('option', { name: 'Python' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'PyTorch' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Pytest' })).toBeInTheDocument();

    // Custom unmatched value stays intact
    await user.clear(skillInput);
    await user.type(skillInput, 'CustomToolXYZ');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(skillInput).toHaveValue('CustomToolXYZ');
  });
});

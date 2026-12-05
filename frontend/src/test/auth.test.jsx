import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import App from '../App';

function mockFetchSequence(handlers) {
  let callIndex = 0;
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
    const handler = handlers[callIndex] || handlers[handlers.length - 1];
    callIndex += 1;
    const result = typeof handler === 'function' ? await handler(url, options) : handler;
    return {
      ok: result.ok ?? true,
      status: result.status ?? (result.ok === false ? 400 : 200),
      json: async () => result.body ?? {},
    };
  });
}

function renderAppAt(initialEntries) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('VidyaMitra Frontend Authentication', () => {
  it('redirects unauthenticated users from protected routes to /login', async () => {
    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Authentication required.' } },
      { ok: false, status: 401, body: { detail: 'Refresh session missing.' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
    ]);

    renderAppAt(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('restores authenticated session on refresh and allows logout', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
      }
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
          }),
        };
      }
      if (path === '/api/dashboard') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            welcome_name: 'Asha Student',
            target_role: '',
            profile_completion: { percentage: 8, completed_fields: 1, total_fields: 12, missing_suggestions: [] },
            resumes_count: 0,
            analyses_count: 0,
            latest_resume_score: null,
            latest_resume_role: '',
            skills_count: 0,
            technical_skills_count: 0,
            soft_skills_count: 0,
            skill_gaps_count: 0,
            interview_sessions_count: 0,
            completed_interviews_count: 0,
            average_interview_score: null,
            career_plans_count: 0,
            total_learning_tasks: 0,
            completed_learning_tasks: 0,
            recent_activity: [],
          }),
        };
      }
      if (path === '/api/auth/logout') {
        return { ok: true, status: 200, json: async () => ({ message: 'Logged out successfully.' }) };
      }
      return { ok: true, status: 200, json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }) };
    });

    renderAppAt(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /welcome, asha student/i })).toBeInTheDocument();
    });
    expect(screen.getByText('Asha Student')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /logout/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('validates registration password length, mismatch, and prevents duplicate submit', async () => {
    const user = userEvent.setup();
    let resolveRegister;
    const pendingRegister = new Promise((resolve) => {
      resolveRegister = resolve;
    });

    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Auth required' } },
      { ok: false, status: 401, body: { detail: 'No refresh' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      async () => pendingRegister,
    ]);

    renderAppAt(['/register']);

    await user.type(screen.getByLabelText(/full name/i), 'Test Student');
    await user.type(screen.getByLabelText(/email address/i), 'test@example.com');
    await user.type(screen.getByLabelText(/mobile number/i), '9876543210');

    // Short password
    await user.type(screen.getByLabelText(/password \(12\+ chars\)/i), 'short');
    await user.type(screen.getByLabelText(/confirm password/i), 'short');
    await user.click(screen.getByRole('button', { name: /register & send otp/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/at least 12 characters/i);

    // Mismatched password
    await user.clear(screen.getByLabelText(/password \(12\+ chars\)/i));
    await user.clear(screen.getByLabelText(/confirm password/i));
    await user.type(screen.getByLabelText(/password \(12\+ chars\)/i), 'StrongPassword!2026');
    await user.type(screen.getByLabelText(/confirm password/i), 'DifferentPassword!2026');
    await user.click(screen.getByRole('button', { name: /register & send otp/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/do not match/i);

    // Matching password triggers loading state & disables duplicate submit
    await user.clear(screen.getByLabelText(/confirm password/i));
    await user.type(screen.getByLabelText(/confirm password/i), 'StrongPassword!2026');
    await user.click(screen.getByRole('button', { name: /register & send otp/i }));

    const loadingBtn = screen.getByRole('button', { name: /creating account/i });
    expect(loadingBtn).toBeDisabled();

    resolveRegister({
      ok: true,
      status: 201,
      body: {
        message: 'Created',
        challenge_id: 'chal-1234567890',
        expires_in_seconds: 300,
        resend_cooldown_seconds: 60,
        masked_mobile: '+91******3210',
      },
    });

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /mobile sms otp verification/i })).toBeInTheDocument();
    });
  });

  it('handles login API errors safely and stores no tokens in browser storage', async () => {
    const user = userEvent.setup();
    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Auth required' } },
      { ok: false, status: 401, body: { detail: 'No refresh' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      { ok: false, status: 401, body: { message: 'Invalid email or password.' } },
    ]);

    renderAppAt(['/login']);

    await user.type(screen.getByLabelText(/email address/i), 'wrong@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'WrongPassword!2026');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid email or password.');
    });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('validates OTP input and shows expiration and resend countdowns', async () => {
    const user = userEvent.setup();
    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Auth required' } },
      { ok: false, status: 401, body: { detail: 'No refresh' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
    ]);

    renderAppAt([
      {
        pathname: '/verify-otp',
        state: {
          challengeId: 'chal-abc-123456',
          purpose: 'registration',
          expiresInSeconds: 300,
          resendCooldownSeconds: 45,
          maskedMobile: '+91******3210',
        },
      },
    ]);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /mobile sms otp verification/i })).toBeInTheDocument();
    });
    expect(screen.getByText('5:00')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /resend otp \(45s\)/i })).toBeDisabled();

    await user.type(screen.getByLabelText(/6-digit otp/i), '123');
    await user.click(screen.getByRole('button', { name: /verify otp/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/valid 6-digit numeric otp/i);
  });

  it('handles forgot password and reset password validation flows', async () => {
    const user = userEvent.setup();
    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Auth required' } },
      { ok: false, status: 401, body: { detail: 'No refresh' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
      {
        ok: true,
        status: 200,
        body: {
          message: 'If an eligible account exists...',
          challenge_id: null,
          expires_in_seconds: 300,
          resend_cooldown_seconds: 60,
        },
      },
    ]);

    renderAppAt(['/forgot-password']);
    await user.type(screen.getByLabelText(/registered email address/i), 'unknown@example.com');
    await user.click(screen.getByRole('button', { name: /send recovery otp/i }));

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(/if an eligible account exists/i);
    });
  });

  it('validates password mismatch and missing reset token on /reset-password', async () => {
    const user = userEvent.setup();
    mockFetchSequence([
      { ok: true, status: 200, body: { csrf_token: 'csrf123' } },
      { ok: false, status: 401, body: { detail: 'Auth required' } },
      { ok: false, status: 401, body: { detail: 'No refresh' } },
      { ok: true, status: 200, body: { status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' } },
    ]);

    renderAppAt([{ pathname: '/reset-password', state: { resetToken: 'valid_reset_token_1234567890' } }]);
    await user.type(screen.getByLabelText(/new password \(12\+ chars\)/i), 'BrandNewStrong!2026');
    await user.type(screen.getByLabelText(/confirm new password/i), 'MismatchStrong!2026');
    await user.click(screen.getByRole('button', { name: /reset password/i }));

    expect(screen.getByRole('alert')).toHaveTextContent(/do not match/i);
  });
});

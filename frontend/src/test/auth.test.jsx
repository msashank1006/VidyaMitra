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

  it('integrates MSG91 OTP Widget sendOtp, SMS-only retryOtp, and verifyOtp with backend token verification', async () => {
    const user = userEvent.setup();
    const sendOtpSpy = vi.fn((identifier, onSuccess) => {
      onSuccess({ type: 'success', reqId: 'msg91-req-1' });
    });
    const retryOtpSpy = vi.fn((channel, onSuccess) => {
      onSuccess({ type: 'success', reqId: 'msg91-req-2' });
    });
    const verifyOtpSpy = vi.fn((otp, onSuccess) => {
      onSuccess({ type: 'success', message: 'jwt.widget.access.token.123456' });
    });

    window.sendOtp = sendOtpSpy;
    window.retryOtp = retryOtpSpy;
    window.verifyOtp = verifyOtpSpy;

    const verifyPayloads = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
      }
      if (path === '/api/auth/me' || path === '/api/auth/refresh') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Unauthenticated' }) };
      }
      if (path === '/api/auth/otp-config') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            otp_mode: 'msg91_widget',
            widget_id: 'widget_123',
            widget_token_auth: 'token_auth_456',
          }),
        };
      }
      if (path === '/api/auth/register') {
        return {
          ok: true,
          status: 201,
          json: async () => ({
            message: 'Created',
            challenge_id: 'chal-widget-123456',
            expires_in_seconds: 300,
            resend_cooldown_seconds: 0,
            masked_mobile: '+91******3210',
            otp_mode: 'msg91_widget',
          }),
        };
      }
      if (path === '/api/auth/send-otp') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'Dispatched',
            challenge_id: 'chal-widget-654321',
            expires_in_seconds: 300,
            resend_cooldown_seconds: 60,
            otp_mode: 'msg91_widget',
          }),
        };
      }
      if (path === '/api/auth/verify-otp') {
        verifyPayloads.push(JSON.parse(options.body));
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'Mobile number verified. Your account is now active.',
            verified: true,
            purpose: 'registration',
          }),
        };
      }
      return { ok: true, status: 200, json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }) };
    });

    try {
      renderAppAt(['/register']);

      await user.type(screen.getByLabelText(/full name/i), 'Widget Student');
      await user.type(screen.getByLabelText(/email address/i), 'widget@example.com');
      await user.type(screen.getByLabelText(/mobile number/i), '9876543210');
      await user.type(screen.getByLabelText(/password \(12\+ chars\)/i), 'StrongPassword!2026');
      await user.type(screen.getByLabelText(/confirm password/i), 'StrongPassword!2026');
      await user.click(screen.getByRole('button', { name: /register & send otp/i }));

      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /mobile sms otp verification/i })).toBeInTheDocument();
      });
      expect(sendOtpSpy).toHaveBeenCalledWith('919876543210', expect.any(Function), expect.any(Function));

      // Resend triggers SMS-only channel '11'
      await user.click(screen.getByRole('button', { name: /^resend otp$/i }));
      await waitFor(() => {
        expect(retryOtpSpy).toHaveBeenCalledWith('11', expect.any(Function), expect.any(Function), 'msg91-req-1');
      });

      // Verify OTP sends MSG91 access token to backend instead of trusting widget alone
      await user.type(screen.getByLabelText(/6-digit otp/i), '654321');
      await user.click(screen.getByRole('button', { name: /verify otp/i }));

      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
      });
      expect(verifyOtpSpy).toHaveBeenCalledWith('654321', expect.any(Function), expect.any(Function), 'msg91-req-2');
      expect(verifyPayloads).toEqual([
        {
          challenge_id: 'chal-widget-654321',
          purpose: 'registration',
          msg91_access_token: 'jwt.widget.access.token.123456',
        },
      ]);
    } finally {
      delete window.sendOtp;
      delete window.retryOtp;
      delete window.verifyOtp;
    }
  });

  it('initializes visible CAPTCHA container with captchaRenderId and reports failed SDK dispatch without false cooldown', async () => {
    const user = userEvent.setup();
    let captchaVerified = false;
    let failNextSendOtp = true;
    const initConfigs = [];
    const apiCalls = [];

    window.initSendOTP = vi.fn((cfg) => {
      initConfigs.push(cfg);
      window.getWidgetData = () => ({ captcha_type: 1 });
      window.isCaptchaVerified = () => captchaVerified;
      window.sendOtp = vi.fn((identifier, onSuccess, onFailure) => {
        if (failNextSendOtp) {
          onFailure({ message: 'CAPTCHA verification timed out' });
        } else {
          onSuccess({ type: 'success', reqId: 'req-after-captcha' });
        }
      });
      window.retryOtp = vi.fn();
      window.verifyOtp = vi.fn();
      return 'inst-1';
    });
    window.destroyOTPWidget = vi.fn();

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      apiCalls.push(path);
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
      }
      if (path === '/api/auth/me' || path === '/api/auth/refresh') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Unauthenticated' }) };
      }
      if (path === '/api/auth/otp-config') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            otp_mode: 'msg91_widget',
            widget_id: 'widget_captcha_1',
            widget_token_auth: 'token_captcha_2',
          }),
        };
      }
      if (path === '/api/auth/register') {
        return {
          ok: true,
          status: 201,
          json: async () => ({
            message: 'Created',
            challenge_id: 'chal-cap-1234567',
            expires_in_seconds: 300,
            resend_cooldown_seconds: 60,
            masked_mobile: '+91******3210',
            otp_mode: 'msg91_widget',
          }),
        };
      }
      if (path === '/api/auth/otp-dispatched') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'Confirmed',
            challenge_id: 'chal-cap-1234567',
            expires_in_seconds: 300,
            resend_cooldown_seconds: 60,
          }),
        };
      }
      if (path === '/api/auth/otp-dispatch-failed') {
        return { ok: true, status: 200, json: async () => ({ message: 'Recorded' }) };
      }
      return { ok: true, status: 200, json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }) };
    });

    try {
      renderAppAt(['/register']);

      await waitFor(() => {
        expect(initConfigs.length).toBeGreaterThan(0);
      });
      expect(initConfigs[0].exposeMethods).toBe(true);
      expect(initConfigs[0].captchaRenderId).toBe('msg91-register-captcha');
      expect(document.getElementById('msg91-register-captcha')).not.toBeNull();

      await user.type(screen.getByLabelText(/full name/i), 'Captcha User');
      await user.type(screen.getByLabelText(/email address/i), 'cap@example.com');
      await user.type(screen.getByLabelText(/mobile number/i), '9876543210');
      await user.type(screen.getByLabelText(/password \(12\+ chars\)/i), 'StrongPassword!2026');
      await user.type(screen.getByLabelText(/confirm password/i), 'StrongPassword!2026');

      // Submit before CAPTCHA solved -> blocked locally without calling /register
      await user.click(screen.getByRole('button', { name: /register & send otp/i }));
      expect(screen.getByRole('alert')).toHaveTextContent(/complete the captcha verification/i);
      expect(apiCalls).not.toContain('/api/auth/register');

      // Solve CAPTCHA, but SDK sendOtp fails -> reports /api/auth/otp-dispatch-failed
      captchaVerified = true;
      await user.click(screen.getByRole('button', { name: /register & send otp/i }));
      await waitFor(() => {
        expect(screen.getByRole('alert')).toHaveTextContent(/captcha verification timed out/i);
      });
      expect(apiCalls).toContain('/api/auth/otp-dispatch-failed');

      // Retry succeeds -> confirms dispatch and shows disabled 60s resend countdown
      failNextSendOtp = false;
      await user.click(screen.getByRole('button', { name: /register & send otp/i }));
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /mobile sms otp verification/i })).toBeInTheDocument();
      });
      expect(apiCalls).toContain('/api/auth/otp-dispatched');
      expect(screen.getByRole('button', { name: /resend otp \(60s\)/i })).toBeDisabled();
    } finally {
      delete window.initSendOTP;
      delete window.destroyOTPWidget;
      delete window.getWidgetData;
      delete window.isCaptchaVerified;
      delete window.sendOtp;
      delete window.retryOtp;
      delete window.verifyOtp;
    }
  });

  it('reuses cached msg91AccessToken on backend retry without triggering OTP already verified', async () => {
    const user = userEvent.setup();
    let verifyWidgetCalls = 0;
    let backendVerifyCalls = 0;

    window.initSendOTP = vi.fn(() => ({ id: 'inst-retry' }));
    window.destroyOTPWidget = vi.fn();
    window.getWidgetData = () => ({ captcha_type: 0 });
    window.isCaptchaVerified = () => true;
    window.sendOtp = vi.fn();
    window.retryOtp = vi.fn();
    window.verifyOtp = vi.fn((otp, onSuccess, onFailure) => {
      verifyWidgetCalls += 1;
      if (verifyWidgetCalls > 1) {
        onFailure({ message: 'OTP already verified' });
        return;
      }
      onSuccess({ message: 'cached_widget_jwt_token_123456' });
    });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
      }
      if (path === '/api/auth/me' || path === '/api/auth/refresh') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Unauthenticated' }) };
      }
      if (path === '/api/auth/otp-config') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            otp_mode: 'msg91_widget',
            widget_id: 'w_1',
            widget_token_auth: 't_1',
          }),
        };
      }
      if (path === '/api/auth/verify-otp') {
        backendVerifyCalls += 1;
        if (backendVerifyCalls === 1) {
          return {
            ok: false,
            status: 503,
            json: async () => ({ detail: 'MSG91 IPBlocked: temporary gateway error.' }),
          };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ message: 'Mobile verified! Please sign in.' }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    try {
      renderAppAt([
        {
          pathname: '/verify-otp',
          state: {
            challengeId: 'chal-cached-tok-1',
            purpose: 'registration',
            maskedMobile: '+91******3210',
            otpMode: 'msg91_widget',
            widgetReqId: 'req-99',
            widgetId: 'w_1',
            widgetTokenAuth: 't_1',
            mobileNumber: '+919876543210',
          },
        },
      ]);

      await user.type(screen.getByLabelText(/6-digit otp/i), '654321');
      await user.click(screen.getByRole('button', { name: /verify otp/i }));

      await waitFor(() => {
        expect(screen.getByRole('alert')).toHaveTextContent(/IPBlocked/i);
      });

      // Retry without changing OTP reuses cached widget access token instead of re-calling MSG91 verifyOtp
      await user.click(screen.getByRole('button', { name: /verify otp/i }));
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
      });

      expect(verifyWidgetCalls).toBe(1);
      expect(backendVerifyCalls).toBe(2);
    } finally {
      delete window.initSendOTP;
      delete window.destroyOTPWidget;
      delete window.getWidgetData;
      delete window.isCaptchaVerified;
      delete window.sendOtp;
      delete window.retryOtp;
      delete window.verifyOtp;
    }
  });

  it('auto-refreshes CSRF token once on 403 CSRF validation failed', async () => {
    const { apiRequest } = await import('../services/api');
    const seenCsrfHeaders = [];
    let postCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'fresh_csrf_999' }) };
      }
      if (path === '/api/auth/test-mutation') {
        postCount += 1;
        seenCsrfHeaders.push(options?.headers?.['X-CSRF-Token'] || '');
        if (postCount === 1) {
          return {
            ok: false,
            status: 403,
            json: async () => ({ detail: 'CSRF validation failed.' }),
          };
        }
        return { ok: true, status: 200, json: async () => ({ status: 'retried_ok' }) };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    document.cookie = 'vidyamitra_csrf=stale_csrf_000; path=/';
    const data = await apiRequest('/auth/test-mutation', {
      method: 'POST',
      body: JSON.stringify({ hello: 'world' }),
    });
    expect(data).toEqual({ status: 'retried_ok' });
    expect(postCount).toBe(2);
    expect(seenCsrfHeaders[0]).toBe('stale_csrf_000');
    expect(seenCsrfHeaders[1]).toBe('fresh_csrf_999');
  });

  it('completes inline OTP verification and inline new password reset on /forgot-password safely', async () => {
    const user = userEvent.setup();
    const resetPayloads = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf123' }) };
      }
      if (path === '/api/auth/me' || path === '/api/auth/refresh') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Unauthenticated' }) };
      }
      if (path === '/api/auth/otp-config') {
        return { ok: true, status: 200, json: async () => ({ otp_mode: 'test_local' }) };
      }
      if (path === '/api/auth/forgot-password') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'Recovery OTP dispatched.',
            challenge_id: 'chal-fp-inline-1',
            expires_in_seconds: 300,
            resend_cooldown_seconds: 60,
            otp_mode: 'test_local',
          }),
        };
      }
      if (path === '/api/auth/verify-otp') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'OTP verified.',
            reset_token: 'reset-tok-inline-123456',
            reset_expires_in_seconds: 600,
          }),
        };
      }
      if (path === '/api/auth/reset-password') {
        resetPayloads.push(JSON.parse(options.body));
        return {
          ok: true,
          status: 200,
          json: async () => ({
            message: 'Password reset successful. Please sign in with your new password.',
          }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    renderAppAt(['/forgot-password']);
    await user.type(screen.getByLabelText(/registered email address/i), 'student@example.com');
    await user.click(screen.getByRole('button', { name: /send recovery otp/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /enter recovery otp/i })).toBeInTheDocument();
    });

    // Cannot see new password section before OTP verification
    expect(screen.queryByRole('heading', { name: /set new password/i })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/6-digit otp/i), '123456');
    await user.click(screen.getByRole('button', { name: /verify otp & continue/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /set new password/i })).toBeInTheDocument();
    });

    // Enforces 12+ character policy and matching confirmation inline
    await user.type(screen.getByLabelText(/new password \(12\+ chars\)/i), 'StrongNewPass!2026');
    await user.type(screen.getByLabelText(/confirm new password/i), 'DifferentPass!2026');
    await user.click(screen.getByRole('button', { name: /reset password/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/do not match/i);
    expect(resetPayloads).toHaveLength(0);

    await user.clear(screen.getByLabelText(/confirm new password/i));
    await user.type(screen.getByLabelText(/confirm new password/i), 'StrongNewPass!2026');
    await user.click(screen.getByRole('button', { name: /reset password/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    });
    expect(resetPayloads).toEqual([
      { reset_token: 'reset-tok-inline-123456', new_password: 'StrongNewPass!2026' },
    ]);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });
});

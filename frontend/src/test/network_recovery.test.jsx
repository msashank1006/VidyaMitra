import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import ApiStatusBanner from '../components/ApiStatusBanner';
import Footer from '../components/Footer';
import { AuthProvider, useAuth } from '../context/AuthContext';
import {
  __resetApiClientStateForTests,
  __setApiRetryScheduleForTests,
  apiRequest,
  clearApiCache,
  loginUser,
  refreshBackendHealth,
  setApiCacheScope,
} from '../services/api';

function SessionProbe() {
  const { user, isAuthenticated, sessionNotice, restoreSession } = useAuth();
  return (
    <div>
      <span data-testid="auth-state">{isAuthenticated ? `logged:${user.full_name}` : 'guest'}</span>
      {sessionNotice && <span role="status">{sessionNotice}</span>}
      <button type="button" onClick={() => restoreSession()}>
        Recheck Session
      </button>
    </div>
  );
}

describe('VidyaMitra API Cold-Start Recovery & Network Resilience', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.cookie = 'vidyamitra_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
    __resetApiClientStateForTests();
    __setApiRetryScheduleForTests([5, 5]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    __resetApiClientStateForTests();
  });

  it('maps HTTP errors (400/401/403/404/413/422/429/500/502/503/504), invalid JSON, timeouts, and network errors cleanly', async () => {
    __setApiRetryScheduleForTests([]);

    const cases = [
      { status: 400, json: async () => ({}), expected: /invalid request/i },
      { status: 401, json: async () => ({}), expected: /authentication required/i },
      { status: 403, json: async () => ({}), expected: /permission denied/i },
      { status: 404, json: async () => ({}), expected: /not found/i },
      { status: 413, json: async () => ({}), expected: /maximum allowed size/i },
      {
        status: 422,
        json: async () => ({ error: 'validation_error', details: [{ msg: 'Invalid target_role field' }] }),
        expected: /Invalid target_role field/,
      },
      {
        status: 429,
        headers: { get: (k) => (k.toLowerCase() === 'retry-after' ? '12' : null) },
        json: async () => ({}),
        expected: /wait 12s/i,
      },
      { status: 500, json: async () => ({}), expected: /unexpected server error/i },
      {
        status: 502,
        json: async () => {
          throw new SyntaxError('Unexpected token < in HTML');
        },
        expected: /server is starting/i,
      },
      { status: 503, json: async () => ({}), expected: /temporarily unavailable/i },
      { status: 504, json: async () => ({}), expected: /taking longer than expected/i },
      {
        status: 200,
        ok: true,
        json: async () => {
          throw new SyntaxError('Invalid JSON payload');
        },
        expected: /invalid response from the server/i,
      },
    ];

    for (const c of cases) {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
        ok: Boolean(c.ok),
        status: c.status,
        headers: c.headers,
        json: c.json,
      });
      await expect(
        apiRequest('/probe', { method: 'GET', skipRefresh: true, disableRetry: true })
      ).rejects.toThrow(c.expected);
    }

    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(
      apiRequest('/probe', { method: 'GET', skipRefresh: true, disableRetry: true })
    ).rejects.toThrow(/unable to reach the server/i);

    const abortErr = new Error('Aborted');
    abortErr.name = 'AbortError';
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(abortErr);
    await expect(
      apiRequest('/probe', { method: 'GET', skipRefresh: true, disableRetry: true })
    ).rejects.toThrow(/server is starting or taking too long/i);
  });

  it('retries safe GET requests across transient 502/503 responses but never retries non-idempotent POSTs', async () => {
    let getAttempts = 0;
    let postAttempts = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/progress' && options.method === 'GET') {
        getAttempts += 1;
        if (getAttempts === 1) {
          return {
            ok: false,
            status: 502,
            json: async () => {
              throw new SyntaxError('Bad Gateway HTML');
            },
          };
        }
        if (getAttempts === 2) {
          return {
            ok: false,
            status: 503,
            headers: { get: (k) => (k.toLowerCase() === 'retry-after' ? '0' : null) },
            json: async () => ({ detail: 'Server warming up' }),
          };
        }
        return { ok: true, status: 200, json: async () => ({ overall_preparation_percentage: 72 }) };
      }

      if (path === '/api/auth/login' && options.method === 'POST') {
        postAttempts += 1;
        return {
          ok: false,
          status: 502,
          json: async () => ({}),
        };
      }

      return { ok: true, status: 200, json: async () => ({}) };
    });

    const data = await apiRequest('/progress', { method: 'GET' });
    expect(data.overall_preparation_percentage).toBe(72);
    expect(getAttempts).toBe(3);

    document.cookie = 'vidyamitra_csrf=tok123; path=/';
    await expect(
      loginUser({ email: 'student@example.com', password: 'StrongPassword!2026' })
    ).rejects.toThrow(/server is starting/i);
    expect(postAttempts).toBe(1);
  });

  it('distinguishes server starting/degraded states from connected and recovers automatically', async () => {
    const user = userEvent.setup();
    let serverPhase = 'starting';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (serverPhase === 'starting') {
        return { ok: false, status: 502, json: async () => ({}) };
      }
      if (serverPhase === 'dropped' && path === '/api/health') {
        return { ok: false, status: 503, json: async () => ({}) };
      }
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf-ok' }) };
      }
      if (path === '/api/auth/me') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Authentication required.' }) };
      }
      if (path === '/api/health') {
        if (serverPhase === 'degraded') {
          return {
            ok: true,
            status: 200,
            json: async () => ({ status: 'degraded', app_name: 'VidyaMitra', version: '0.1.0' }),
          };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <ApiStatusBanner />
          <Footer />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId('api-status-indicator')).toHaveTextContent(/server is starting/i);
    });
    expect(screen.getByRole('status')).toHaveTextContent(/server is starting/i);
    expect(screen.getByTestId('api-status-indicator')).not.toHaveTextContent(/API Connected/i);

    // Degraded response never falsely displays API Connected
    serverPhase = 'degraded';
    await user.click(screen.getByRole('button', { name: /check now/i }));
    await waitFor(() => {
      expect(screen.getByTestId('api-status-indicator')).toHaveTextContent(/degraded/i);
    });
    expect(screen.getByTestId('api-status-indicator')).not.toHaveTextContent(/API Connected/i);

    // Subsequent check succeeds -> recovers to API Connected and clears warning banner
    serverPhase = 'healthy';
    await user.click(screen.getByRole('button', { name: /check now/i }));
    await waitFor(() => {
      expect(screen.getByTestId('api-status-indicator')).toHaveTextContent(
        'API Connected (VidyaMitra v0.1.0)'
      );
    });
    expect(screen.queryByRole('button', { name: /check now/i })).not.toBeInTheDocument();

    // After having connected, a transient 503 shows Reconnecting and recovers cleanly
    serverPhase = 'dropped';
    await act(async () => {
      await expect(refreshBackendHealth()).rejects.toThrow();
    });
    await waitFor(() => {
      expect(screen.getByTestId('api-status-indicator')).toHaveTextContent(/reconnecting/i);
    });
    serverPhase = 'healthy';
    await act(async () => {
      await refreshBackendHealth();
    });
    await waitFor(() => {
      expect(screen.getByTestId('api-status-indicator')).toHaveTextContent(
        'API Connected (VidyaMitra v0.1.0)'
      );
    });
  });

  it('preserves authenticated session across transient 502/504 errors and recovers on health restore', async () => {
    const user = userEvent.setup();
    __setApiRetryScheduleForTests([]);
    let meCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf-ok' }) };
      }
      if (path === '/api/auth/me') {
        meCalls += 1;
        if (meCalls === 2) {
          return { ok: false, status: 504, json: async () => ({}) };
        }
        if (meCalls >= 4) {
          return { ok: false, status: 401, json: async () => ({ detail: 'Session expired' }) };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ id: 1, full_name: 'Asha Student', email: 'asha@example.com' }),
        };
      }
      if (path === '/api/auth/refresh') {
        return { ok: false, status: 401, json: async () => ({ detail: 'Expired' }) };
      }
      if (path === '/api/health') {
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: 'healthy', app_name: 'VidyaMitra', version: '0.1.0' }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <SessionProbe />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('logged:Asha Student');
    });

    // Transient 504 does NOT log out user
    await user.click(screen.getByRole('button', { name: /recheck session/i }));
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(/taking longer than expected/i);
    });
    expect(screen.getByTestId('auth-state')).toHaveTextContent('logged:Asha Student');

    // When backend health returns healthy, pending restore triggers automatically and clears notice
    await act(async () => {
      await refreshBackendHealth();
    });
    await waitFor(() => {
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('auth-state')).toHaveTextContent('logged:Asha Student');

    // Genuine 401 expired session DOES log out
    await user.click(screen.getByRole('button', { name: /recheck session/i }));
    await waitFor(() => {
      expect(screen.getByTestId('auth-state')).toHaveTextContent('guest');
    });
  });

  it('deduplicates concurrent GET requests and isolates cached responses strictly per authenticated user', async () => {
    let dashboardCalls = 0;
    let activeUser = 'user-1';
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/dashboard' && (options.method || 'GET') === 'GET') {
        dashboardCalls += 1;
        return {
          ok: true,
          status: 200,
          json: async () => ({ owner: activeUser, call: dashboardCalls }),
        };
      }
      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf-tok' }) };
      }
      return { ok: true, status: 200, json: async () => ({ updated: true }) };
    });

    setApiCacheScope(1);
    const [a, b] = await Promise.all([apiRequest('/dashboard'), apiRequest('/dashboard')]);
    expect(dashboardCalls).toBe(1);
    expect(a.owner).toBe('user-1');
    expect(b.owner).toBe('user-1');

    // Within TTL for the same user, returns cached value cleanly
    const cached = await apiRequest('/dashboard');
    expect(dashboardCalls).toBe(1);
    expect(cached.owner).toBe('user-1');

    // Switching authenticated user MUST invalidate cache so private student data never leaks across users
    activeUser = 'user-2';
    setApiCacheScope(2);
    const user2Dash = await apiRequest('/dashboard');
    expect(dashboardCalls).toBe(2);
    expect(user2Dash.owner).toBe('user-2');

    // Any mutation clears cached GET entries so post-edit reads reflect fresh state
    await apiRequest('/profile', { method: 'PATCH', body: JSON.stringify({ bio: 'Updated' }) });
    const afterMutation = await apiRequest('/dashboard');
    expect(dashboardCalls).toBe(3);
    expect(afterMutation.call).toBe(3);
    expect(fetchSpy).toHaveBeenCalled();
  });

  it('prevents stale in-flight GETs from poisoning cache across logout, same-account re-login, account switch, mutation, and clearApiCache', async () => {
    const deferred = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation((url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      if (path === '/api/auth/csrf') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ csrf_token: 'csrf-tok' }) });
      }
      if (path === '/api/profile' && (options.method || 'GET') === 'PATCH') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ saved: true }) });
      }
      if (path === '/api/auth/logout') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ message: 'Logged out' }) });
      }
      if (path === '/api/dashboard' && (options.method || 'GET') === 'GET') {
        return new Promise((resolve) => {
          deferred.push(resolve);
        });
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({}) });
    });

    const resolveCall = async (idx, body) => {
      deferred[idx]({ ok: true, status: 200, json: async () => body });
      await Promise.resolve();
      await Promise.resolve();
    };

    // 1. Logout while GET #0 is pending -> immediate same-account re-login MUST NOT read stale #0 response
    setApiCacheScope(1);
    const staleBeforeLogout = apiRequest('/dashboard');
    expect(deferred).toHaveLength(1);
    setApiCacheScope(''); // logout
    setApiCacheScope(1); // immediate same-account re-login before #0 completes
    await resolveCall(0, { version: 'stale-before-logout' });
    await staleBeforeLogout;

    const freshAfterRelogin = apiRequest('/dashboard');
    expect(deferred).toHaveLength(2);
    await resolveCall(1, { version: 'fresh-after-relogin' });
    expect((await freshAfterRelogin).version).toBe('fresh-after-relogin');

    // 2. Account switching while GET #2 is pending for user 1 -> user 2 gets fresh #3; switching back to user 1 still skips #2
    clearApiCache();
    const user1Pending = apiRequest('/dashboard');
    expect(deferred).toHaveLength(3);
    setApiCacheScope(2); // account switch while user 1 request is still in-flight
    const user2Req = apiRequest('/dashboard');
    expect(deferred).toHaveLength(4);
    await resolveCall(2, { owner: 'user-1-stale' });
    await user1Pending;
    await resolveCall(3, { owner: 'user-2-fresh' });
    expect((await user2Req).owner).toBe('user-2-fresh');
    setApiCacheScope(1);
    const user1AfterSwitchBack = apiRequest('/dashboard');
    expect(deferred).toHaveLength(5);
    await resolveCall(4, { owner: 'user-1-fresh' });
    expect((await user1AfterSwitchBack).owner).toBe('user-1-fresh');

    // 3. Mutation while GET #5 is pending -> newer GET #6 shares in-flight dedup cleanly and #5 does not delete #6 or poison cache
    clearApiCache();
    const preMutationPending = apiRequest('/dashboard');
    expect(deferred).toHaveLength(6);
    await apiRequest('/profile', { method: 'PATCH', body: JSON.stringify({ bio: 'New' }) });
    const postMutationA = apiRequest('/dashboard');
    const postMutationB = apiRequest('/dashboard');
    expect(deferred).toHaveLength(7); // A & B deduped onto deferred[6]

    // Old pre-mutation request settles first -> must NOT remove postMutationA/B from inFlightGetRequests or cache stale data
    await resolveCall(5, { state: 'pre-mutation-stale' });
    await preMutationPending;
    const postMutationC = apiRequest('/dashboard');
    expect(deferred).toHaveLength(7); // Still deduped onto deferred[6]!

    await resolveCall(6, { state: 'post-mutation-fresh' });
    expect((await postMutationA).state).toBe('post-mutation-fresh');
    expect((await postMutationB).state).toBe('post-mutation-fresh');
    expect((await postMutationC).state).toBe('post-mutation-fresh');
    expect((await apiRequest('/dashboard')).state).toBe('post-mutation-fresh');
    expect(deferred).toHaveLength(7); // Fresh post-mutation response is cached

    // 4. Old request completing after explicit clearApiCache() invalidation never populates cache
    clearApiCache();
    const beforeClear = apiRequest('/dashboard');
    expect(deferred).toHaveLength(8);
    clearApiCache();
    await resolveCall(7, { state: 'before-clear-stale' });
    await beforeClear;
    const afterClear = apiRequest('/dashboard');
    expect(deferred).toHaveLength(9);
    await resolveCall(8, { state: 'after-clear-fresh' });
    expect((await afterClear).state).toBe('after-clear-fresh');
  });
});

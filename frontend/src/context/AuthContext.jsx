import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import {
  clearApiCache,
  ensureCsrfToken,
  fetchCurrentUser,
  loginUser,
  logoutUser,
  setApiCacheScope,
  subscribeApiStatus,
} from '../services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [sessionNotice, setSessionNotice] = useState('');
  const pendingRestoreRef = useRef(false);
  const loginInFlightRef = useRef(null);

  const restoreSession = useCallback(async () => {
    setLoading(true);
    try {
      await ensureCsrfToken().catch(() => null);
      const current = await fetchCurrentUser();
      pendingRestoreRef.current = false;
      setSessionNotice('');
      setApiCacheScope(current?.id ?? '');
      setUser(current);
    } catch (err) {
      if (err?.isTransient) {
        // Preserve any already-authenticated user during transient 502/503/504/network issues
        pendingRestoreRef.current = true;
        setSessionNotice(err.message || 'Server is starting. Please wait a moment.');
      } else {
        pendingRestoreRef.current = false;
        setSessionNotice('');
        setApiCacheScope('');
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    restoreSession();
    return () => {
      setApiCacheScope('');
      clearApiCache();
    };
  }, [restoreSession]);

  useEffect(() => {
    return subscribeApiStatus((statusSnapshot) => {
      if (statusSnapshot?.state === 'connected' && pendingRestoreRef.current) {
        pendingRestoreRef.current = false;
        restoreSession();
      }
    });
  }, [restoreSession]);

  const login = useCallback(async ({ email, password }) => {
    if (loginInFlightRef.current) {
      return loginInFlightRef.current;
    }
    const request = (async () => {
      clearApiCache();
      const data = await loginUser({ email, password });
      pendingRestoreRef.current = false;
      setSessionNotice('');
      setApiCacheScope(data?.user?.id ?? '');
      setUser(data.user);
      return data;
    })();
    loginInFlightRef.current = request;
    try {
      return await request;
    } finally {
      loginInFlightRef.current = null;
    }
  }, []);

  const logout = useCallback(async () => {
    pendingRestoreRef.current = false;
    setSessionNotice('');
    setApiCacheScope('');
    clearApiCache();
    try {
      await logoutUser();
    } finally {
      setUser(null);
    }
  }, []);

  const updateUserAvatar = useCallback((avatarUrl) => {
    setUser((prev) => (prev ? { ...prev, avatar_url: avatarUrl || '' } : prev));
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionNotice,
        isAuthenticated: Boolean(user),
        login,
        logout,
        restoreSession,
        updateUserAvatar,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}

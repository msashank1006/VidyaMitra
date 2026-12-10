/**
 * Centralized API service for communicating with the FastAPI backend.
 * Uses HttpOnly cookies (credentials: 'include') and double-submit CSRF headers.
 */
const DEFAULT_API_BASE_URL =
  import.meta.env.PROD && import.meta.env.MODE !== 'test'
    ? '/api'
    : 'http://localhost:8000/api';
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/+$/, '');
const DEFAULT_TIMEOUT_MS = 55000;
const TRANSIENT_STATUS_CODES = new Set([408, 502, 503, 504]);
const STARTUP_RECOVERY_WINDOW_MS = 75000;

let cachedCsrfToken = '';
let retryBackoffScheduleMs = [1200, 2500];
const USER_GET_CACHE_TTL_MS = 15000;
let userCacheScope = '';
let cacheGeneration = 0;
const userGetCache = new Map();
const inFlightGetRequests = new Map();
let apiStatusState = {
  state: 'checking',
  label: 'Checking API...',
  hasConnectedOnce: false,
  startedAt: Date.now(),
  appInfo: null,
};
let inFlightHealthCheck = null;
const apiStatusListeners = new Set();

function emitApiStatus(nextPartial) {
  apiStatusState = { ...apiStatusState, ...nextPartial };
  for (const listener of apiStatusListeners) {
    try {
      listener(apiStatusState);
    } catch {
      // Ignore subscriber errors
    }
  }
}

export function getApiStatusSnapshot() {
  return apiStatusState;
}

export function subscribeApiStatus(listener) {
  apiStatusListeners.add(listener);
  try {
    listener(apiStatusState);
  } catch {
    // Ignore initial notification errors
  }
  return () => {
    apiStatusListeners.delete(listener);
  };
}

export function __setApiRetryScheduleForTests(delays) {
  retryBackoffScheduleMs = Array.isArray(delays) ? delays : [1200, 2500];
}

export function clearApiCache() {
  cacheGeneration += 1;
  userGetCache.clear();
  inFlightGetRequests.clear();
}

export function setApiCacheScope(userId) {
  const nextScope = userId !== null && userId !== undefined && userId !== '' ? String(userId) : '';
  if (nextScope !== userCacheScope) {
    userCacheScope = nextScope;
    clearApiCache();
  } else if (!nextScope) {
    clearApiCache();
  }
}

export function __resetApiClientStateForTests() {
  cachedCsrfToken = '';
  inFlightHealthCheck = null;
  userCacheScope = '';
  clearApiCache();
  cacheGeneration = 0;
  retryBackoffScheduleMs = [1200, 2500];
  apiStatusState = {
    state: 'checking',
    label: 'Checking API...',
    hasConnectedOnce: false,
    startedAt: Date.now(),
    appInfo: null,
  };
}

function getCookie(name) {
  const match = document.cookie
    .split('; ')
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split('=')[1]) : '';
}

function parseRetryAfterMs(response) {
  const raw = response?.headers?.get?.('Retry-After');
  if (!raw) return 0;
  const trimmed = String(raw).trim();
  if (/^\d+$/.test(trimmed)) {
    return Math.min(Number(trimmed) * 1000, 15000);
  }
  const parsedDate = Date.parse(trimmed);
  if (!Number.isNaN(parsedDate)) {
    return Math.min(Math.max(parsedDate - Date.now(), 0), 15000);
  }
  return 0;
}

function getFriendlyStatusMessage(statusCode, rawServerMessage, retryAfterMs = 0) {
  const serverMsg = typeof rawServerMessage === 'string' ? rawServerMessage.trim() : '';
  const retrySec = retryAfterMs > 0 ? Math.ceil(retryAfterMs / 1000) : 0;

  if (statusCode === 502) {
    return 'Server is starting. Please wait a moment.';
  }
  if (statusCode === 503) {
    if (serverMsg) return serverMsg;
    return 'Server is temporarily unavailable or starting up. Please try again in a moment.';
  }
  if (statusCode === 504) {
    return 'Server is taking longer than expected to wake up. Please wait a moment and try again.';
  }
  if (statusCode === 413) {
    return serverMsg || 'Uploaded file or request exceeds the maximum allowed size.';
  }
  if (statusCode === 429) {
    if (serverMsg) return serverMsg;
    return retrySec
      ? `Too many requests. Please wait ${retrySec}s and try again.`
      : 'Too many requests. Please wait a moment and try again.';
  }
  if (serverMsg) return serverMsg;

  switch (statusCode) {
    case 400:
      return 'Invalid request. Please check your input and try again.';
    case 401:
      return 'Authentication required. Please sign in again.';
    case 403:
      return 'Permission denied or security check failed. Please refresh and try again.';
    case 404:
      return 'Requested resource was not found.';
    case 422:
      return 'Please check the submitted fields and fix any validation errors.';
    case 500:
      return 'An unexpected server error occurred. Please try again shortly.';
    default:
      return `API request failed with status ${statusCode}`;
  }
}

function buildApiError({
  message,
  status = 0,
  isTransient = false,
  isNetworkError = false,
  isTimeout = false,
  retryAfterMs = 0,
}) {
  const error = new Error(message);
  error.status = status;
  error.isTransient = isTransient;
  error.isNetworkError = isNetworkError;
  error.isTimeout = isTimeout;
  error.retryAfterMs = retryAfterMs;
  return error;
}

function sleepMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function markTransientFailure() {
  const elapsed = Date.now() - apiStatusState.startedAt;
  if (!apiStatusState.hasConnectedOnce && elapsed < STARTUP_RECOVERY_WINDOW_MS) {
    emitApiStatus({
      state: 'starting',
      label: 'Server is starting. Please wait a moment.',
    });
  } else if (apiStatusState.hasConnectedOnce) {
    emitApiStatus({
      state: 'reconnecting',
      label: 'Reconnecting to server...',
    });
  } else {
    emitApiStatus({
      state: 'offline',
      label: 'API Offline — retrying automatically',
    });
  }
}

function markConnected(healthInfo = null) {
  const info = healthInfo || apiStatusState.appInfo || { app_name: 'VidyaMitra', version: '0.1.0' };
  emitApiStatus({
    state: 'connected',
    hasConnectedOnce: true,
    appInfo: info,
    label: `API Connected (${info.app_name || 'VidyaMitra'} v${info.version || '0.1.0'})`,
  });
}

async function fetchFreshCsrfToken() {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 45000);
  try {
    const res = await fetch(`${API_BASE_URL}/auth/csrf`, {
      credentials: 'include',
      signal: controller.signal,
    });
    if (res.ok) {
      const csrfData = await res.json().catch(() => null);
      const token = csrfData?.csrf_token || getCookie('vidyamitra_csrf') || '';
      if (token) {
        cachedCsrfToken = token;
      }
      return token;
    }
  } catch {
    // Let subsequent mutation error handling surface network/server state cleanly
  } finally {
    clearTimeout(timeoutId);
  }
  return getCookie('vidyamitra_csrf') || cachedCsrfToken || '';
}

export async function ensureCsrfToken(forceRefresh = false) {
  if (!forceRefresh) {
    const existing = getCookie('vidyamitra_csrf');
    if (existing) {
      cachedCsrfToken = existing;
      return existing;
    }
  }
  const data = await apiRequest('/auth/csrf', { method: 'GET', skipRefresh: true });
  const token = data?.csrf_token || getCookie('vidyamitra_csrf') || '';
  if (token) {
    cachedCsrfToken = token;
  }
  return token;
}

export async function apiRequest(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const method = (options.method || 'GET').toUpperCase();
  const isSafeRead = method === 'GET' || method === 'HEAD';
  const isMutation = ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method);
  const canRetryTransient = isSafeRead && !options.disableRetry;
  const maxRetries = canRetryTransient ? retryBackoffScheduleMs.length : 0;

  if (isMutation) {
    clearApiCache();
  }

  const isCacheableGet =
    method === 'GET' &&
    !endpoint.startsWith('/auth/') &&
    !endpoint.startsWith('/health') &&
    !options.disableCache;
  const requestScope = userCacheScope;
  const requestGeneration = cacheGeneration;
  const cacheKey = isCacheableGet ? `${requestScope || 'anon'}::${endpoint}` : '';

  if (isCacheableGet && !options.bypassCache) {
    if (requestScope) {
      const cached = userGetCache.get(cacheKey);
      if (cached && cached.expiresAt > Date.now()) {
        return cached.value;
      }
      if (cached) {
        userGetCache.delete(cacheKey);
      }
    }
    const existingInFlight = inFlightGetRequests.get(cacheKey);
    if (existingInFlight) {
      return existingInFlight;
    }
  }

  const isFormData = options.body instanceof FormData;
  const baseHeaders = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(options.headers || {}),
  };

  if (isMutation) {
    let csrf = options._retryCsrfToken || getCookie('vidyamitra_csrf') || cachedCsrfToken;
    if (!csrf && endpoint !== '/auth/csrf') {
      csrf = await fetchFreshCsrfToken();
    }
    if (csrf) {
      cachedCsrfToken = csrf;
      baseHeaders['X-CSRF-Token'] = csrf;
    }
  }

  const executeAttemptLoop = async () => {
    for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), options.timeoutMs || DEFAULT_TIMEOUT_MS);

    try {
      const response = await fetch(url, {
        ...options,
        method,
        credentials: 'include',
        signal: controller.signal,
        headers: baseHeaders,
      });

      if (
        response.status === 401 &&
        !options.skipRefresh &&
        !endpoint.startsWith('/auth/login') &&
        !endpoint.startsWith('/auth/refresh')
      ) {
        const refreshCsrf =
          getCookie('vidyamitra_csrf') || cachedCsrfToken || (await fetchFreshCsrfToken());
        const refreshRes = await fetch(`${API_BASE_URL}/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
            ...(refreshCsrf ? { 'X-CSRF-Token': refreshCsrf } : {}),
          },
        }).catch(() => null);
        if (refreshRes?.ok && requestScope === userCacheScope && requestGeneration === cacheGeneration) {
          return apiRequest(endpoint, { ...options, skipRefresh: true });
        }
      }

      let data = null;
      let jsonParseFailed = false;
      if (response.status !== 204) {
        try {
          data = await response.json();
        } catch {
          jsonParseFailed = true;
          data = null;
        }
      }

      if (!response.ok) {
        const retryAfterMs = parseRetryAfterMs(response);
        const validationDetail =
          response.status === 422 && Array.isArray(data?.details) && data.details[0]?.msg
            ? String(data.details[0].msg)
            : '';
        const rawServerMessage = validationDetail || data?.detail || data?.message || '';
        const message = getFriendlyStatusMessage(
          response.status,
          rawServerMessage,
          retryAfterMs
        );

        if (
          response.status === 403 &&
          isMutation &&
          !options.skipCsrfRetry &&
          String(message).toLowerCase().includes('csrf')
        ) {
          cachedCsrfToken = '';
          const freshCsrf = await fetchFreshCsrfToken();
          return apiRequest(endpoint, {
            ...options,
            skipCsrfRetry: true,
            _retryCsrfToken: freshCsrf,
          });
        }

        const isTransient = TRANSIENT_STATUS_CODES.has(response.status);
        if (isTransient) {
          markTransientFailure();
          if (canRetryTransient && attempt < maxRetries) {
            const backoff = retryBackoffScheduleMs[attempt] || 1500;
            const waitMs = retryAfterMs > 0 ? Math.max(retryAfterMs, backoff) : backoff;
            await sleepMs(waitMs);
            continue;
          }
        }

        throw buildApiError({
          message,
          status: response.status,
          isTransient,
          retryAfterMs,
        });
      }

      if (jsonParseFailed) {
        throw buildApiError({
          message: 'Received an invalid response from the server. Please try again.',
          status: response.status,
          isTransient: false,
        });
      }

      if (endpoint.startsWith('/health')) {
        if (data?.status === 'healthy' || data?.status === 'alive') {
          markConnected(data);
        } else if (data?.status === 'degraded') {
          emitApiStatus({
            state: 'degraded',
            hasConnectedOnce: true,
            appInfo: data,
            label: 'API Degraded (Database unavailable)',
          });
        }
      } else if (
        endpoint !== '/auth/csrf' &&
        apiStatusState.state !== 'connected' &&
        apiStatusState.state !== 'degraded'
      ) {
        markConnected();
      }

      if (isMutation) {
        clearApiCache();
      } else if (
        isCacheableGet &&
        !options.bypassCache &&
        requestScope &&
        requestScope === userCacheScope &&
        requestGeneration === cacheGeneration
      ) {
        userGetCache.set(cacheKey, {
          value: data,
          expiresAt: Date.now() + USER_GET_CACHE_TTL_MS,
        });
      }

      return data;
    } catch (err) {
      if (err?.status) {
        if (err.status === 401 || err.status === 403) {
          clearApiCache();
        }
        throw err;
      }

      const isTimeout = err?.name === 'AbortError';
      const isNetworkError = !isTimeout;
      markTransientFailure();

      if (canRetryTransient && attempt < maxRetries) {
        const waitMs = retryBackoffScheduleMs[attempt] || 1500;
        await sleepMs(waitMs);
        continue;
      }

      if (isTimeout) {
        throw buildApiError({
          message: 'Server is starting or taking too long to respond. Please wait a moment and try again.',
          status: 408,
          isTransient: true,
          isTimeout: true,
        });
      }

      throw buildApiError({
        message: 'Unable to reach the server. Please check your connection or wait while the server starts.',
        status: 0,
        isTransient: true,
        isNetworkError,
      });
    } finally {
      clearTimeout(timeoutId);
    }
  }
  };

  if (isCacheableGet && !options.bypassCache) {
    const promise = executeAttemptLoop().finally(() => {
      if (inFlightGetRequests.get(cacheKey) === promise) {
        inFlightGetRequests.delete(cacheKey);
      }
    });
    inFlightGetRequests.set(cacheKey, promise);
    return promise;
  }

  return executeAttemptLoop();
}

export async function refreshBackendHealth({ timeoutMs = 12000 } = {}) {
  if (inFlightHealthCheck) {
    return inFlightHealthCheck;
  }
  inFlightHealthCheck = (async () => {
    try {
      const data = await apiRequest('/health', {
        method: 'GET',
        skipRefresh: true,
        disableRetry: true,
        timeoutMs,
      });
      if (data?.status === 'healthy' || data?.status === 'alive') {
        markConnected(data);
      } else if (data?.status === 'degraded') {
        emitApiStatus({
          state: 'degraded',
          hasConnectedOnce: true,
          appInfo: data,
          label: 'API Degraded (Database unavailable)',
        });
      }
      return data;
    } catch (err) {
      markTransientFailure();
      throw err;
    } finally {
      inFlightHealthCheck = null;
    }
  })();
  return inFlightHealthCheck;
}

export async function getOtpConfig() {
  return apiRequest('/auth/otp-config', { method: 'GET', skipRefresh: true });
}

export async function confirmOtpDispatched({ challengeId, purpose, widgetReqId }) {
  return apiRequest('/auth/otp-dispatched', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({
      challenge_id: challengeId,
      purpose,
      widget_req_id: widgetReqId || null,
    }),
  });
}

export async function reportOtpDispatchFailed({ challengeId, purpose }) {
  return apiRequest('/auth/otp-dispatch-failed', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({
      challenge_id: challengeId,
      purpose,
    }),
  });
}

export async function getHealthStatus() {
  return apiRequest('/health', { skipRefresh: true, disableRetry: true });
}

export async function getLiveHealthStatus() {
  return apiRequest('/health/live', { skipRefresh: true, disableRetry: true });
}

export async function registerUser({ fullName, email, mobileNumber, password }) {
  return apiRequest('/auth/register', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({
      full_name: fullName,
      email,
      mobile_number: mobileNumber,
      password,
    }),
  });
}

export async function sendOtp({ challengeId, email, purpose }) {
  return apiRequest('/auth/send-otp', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({
      challenge_id: challengeId || null,
      email: email || null,
      purpose,
    }),
  });
}

export async function verifyOtp({ challengeId, otp, msg91AccessToken, purpose }) {
  const payload = {
    challenge_id: challengeId,
    purpose,
  };
  if (otp) {
    payload.otp = otp;
  }
  if (msg91AccessToken) {
    payload.msg91_access_token = msg91AccessToken;
  }
  return apiRequest('/auth/verify-otp', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify(payload),
  });
}

export async function loginUser({ email, password }) {
  return apiRequest('/auth/login', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({ email, password }),
  });
}

export async function logoutUser() {
  return apiRequest('/auth/logout', {
    method: 'POST',
    skipRefresh: true,
  });
}

export async function forgotPassword({ email, mobileNumber }) {
  const payload = { email };
  if (mobileNumber) {
    payload.mobile_number = mobileNumber;
  }
  return apiRequest('/auth/forgot-password', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify(payload),
  });
}

export async function resetPassword({ resetToken, newPassword }) {
  return apiRequest('/auth/reset-password', {
    method: 'POST',
    skipRefresh: true,
    body: JSON.stringify({
      reset_token: resetToken,
      new_password: newPassword,
    }),
  });
}

export async function fetchCurrentUser() {
  return apiRequest('/auth/me', { method: 'GET' });
}

export { API_BASE_URL };

export async function getProfile() {
  return apiRequest('/profile', { method: 'GET' });
}

export async function updateProfile(payload) {
  return apiRequest('/profile', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function addSkill({ skillName, category = 'technical' }) {
  return apiRequest('/profile/skills', {
    method: 'POST',
    body: JSON.stringify({ skill_name: skillName, category }),
  });
}

export async function deleteSkill(skillId) {
  return apiRequest(`/profile/skills/${skillId}`, {
    method: 'DELETE',
  });
}

export function resolveAvatarSrc(avatarUrl) {
  if (!avatarUrl) return '';
  if (avatarUrl.startsWith('http://') || avatarUrl.startsWith('https://') || avatarUrl.startsWith('blob:')) {
    return avatarUrl;
  }
  if (avatarUrl.startsWith('/api/')) {
    return `${API_BASE_URL}${avatarUrl.slice(4)}`;
  }
  return avatarUrl;
}

export async function uploadProfileAvatar({ file, offsetX = 0, offsetY = 0, zoom = 1 }) {
  const formData = new FormData();
  formData.append('avatar', file);
  formData.append('offset_x', String(offsetX));
  formData.append('offset_y', String(offsetY));
  formData.append('zoom', String(zoom));
  return apiRequest('/profile/avatar', {
    method: 'POST',
    body: formData,
    timeoutMs: 55000,
  });
}

export async function deleteProfileAvatar() {
  return apiRequest('/profile/avatar', { method: 'DELETE' });
}

export async function getDashboard() {
  return apiRequest('/dashboard', { method: 'GET' });
}

export async function uploadResume(file, { indexForAssistant = false } = {}) {
  const formData = new FormData();
  formData.append('file', file);
  const query = indexForAssistant ? '?index_for_assistant=true' : '';
  return apiRequest(`/resumes/upload${query}`, {
    method: 'POST',
    body: formData,
    timeoutMs: 55000,
  });
}

export async function listResumes() {
  return apiRequest('/resumes', { method: 'GET' });
}

export async function getResumeDetail(resumeId) {
  return apiRequest(`/resumes/${resumeId}`, { method: 'GET' });
}

export async function deleteResume(resumeId) {
  return apiRequest(`/resumes/${resumeId}`, { method: 'DELETE' });
}

export async function analyzeResume(resumeId, targetRole = '') {
  return apiRequest(`/resumes/${resumeId}/analyze`, {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify({ target_role: targetRole }),
  });
}

export async function getResumeReport(resumeId) {
  return apiRequest(`/resumes/${resumeId}/report`, { method: 'GET' });
}

export async function listResumeReports() {
  return apiRequest('/resumes/reports/all', { method: 'GET' });
}

export async function analyzeSkillGap(targetRole, resumeId = null) {
  return apiRequest('/skills/analyze', {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify({ target_role: targetRole, resume_id: resumeId }),
  });
}

export async function listSkillGaps() {
  return apiRequest('/skills/gaps', { method: 'GET' });
}

export async function chatWithAssistant(payloadOrMessage, signal = undefined) {
  const bodyPayload =
    typeof payloadOrMessage === 'string'
      ? { message: payloadOrMessage }
      : {
          message: payloadOrMessage.message,
          mode: payloadOrMessage.mode || 'general',
          conversation_id: payloadOrMessage.conversationId ?? payloadOrMessage.conversation_id ?? null,
          resume_id: payloadOrMessage.resumeId ?? payloadOrMessage.resume_id ?? null,
          document_ids: payloadOrMessage.documentIds ?? payloadOrMessage.document_ids ?? [],
          job_description: payloadOrMessage.jobDescription ?? payloadOrMessage.job_description ?? '',
          top_k: payloadOrMessage.topK ?? payloadOrMessage.top_k ?? null,
        };
  return apiRequest('/assistant/chat', {
    method: 'POST',
    timeoutMs: 65000,
    signal,
    body: JSON.stringify(bodyPayload),
  });
}

export async function getChatHistory(conversationId = null) {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : '';
  return apiRequest(`/assistant/history${query}`, { method: 'GET' });
}

export async function clearChatHistory(conversationId = null) {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : '';
  return apiRequest(`/assistant/history${query}`, { method: 'DELETE' });
}

export async function uploadAssistantDocument({ file, sourceType = 'document' }) {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('source_type', sourceType);
  return apiRequest('/assistant/documents/upload', {
    method: 'POST',
    body: formData,
    timeoutMs: 65000,
  });
}

export async function listAssistantDocuments() {
  return apiRequest('/assistant/documents', { method: 'GET' });
}

export async function getAssistantDocumentStatus(docId) {
  return apiRequest(`/assistant/documents/${docId}/status`, { method: 'GET', bypassCache: true });
}

export async function retryAssistantDocument(docId) {
  return apiRequest(`/assistant/documents/${docId}/retry`, { method: 'POST', timeoutMs: 65000 });
}

export async function deleteAssistantDocument(docId) {
  return apiRequest(`/assistant/documents/${docId}`, { method: 'DELETE' });
}

export async function getAuthorizedSourceChunk(docId, chunkUid) {
  return apiRequest(`/assistant/documents/${docId}/chunks/${encodeURIComponent(chunkUid)}`, { method: 'GET' });
}

export async function indexResumeForAssistant(resumeId, force = false) {
  const query = force ? '?force=true' : '';
  return apiRequest(`/assistant/resumes/${resumeId}/index${query}`, { method: 'POST', timeoutMs: 65000 });
}

export async function listAssistantConversations() {
  return apiRequest('/assistant/conversations', { method: 'GET' });
}

export async function createAssistantConversation(payload = {}) {
  return apiRequest('/assistant/conversations', {
    method: 'POST',
    body: JSON.stringify({
      title: payload.title || 'New Career Chat',
      mode: payload.mode || 'general',
      selected_resume_id: payload.selectedResumeId ?? null,
      selected_document_ids: payload.selectedDocumentIds ?? [],
    }),
  });
}

export async function updateAssistantConversation(convId, payload = {}) {
  return apiRequest(`/assistant/conversations/${convId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function deleteAssistantConversation(convId) {
  return apiRequest(`/assistant/conversations/${convId}`, { method: 'DELETE' });
}

export async function getConversationMessages(convId) {
  return apiRequest(`/assistant/conversations/${convId}/messages`, { method: 'GET' });
}

export async function compareResumeWithJd({ resumeId, jobDescription = '', jdDocumentId = null }) {
  return apiRequest('/assistant/compare-jd', {
    method: 'POST',
    timeoutMs: 65000,
    body: JSON.stringify({
      resume_id: resumeId,
      job_description: jobDescription,
      jd_document_id: jdDocumentId,
    }),
  });
}

export async function getLatestRagEvaluation() {
  return apiRequest('/assistant/evaluation/latest', { method: 'GET', disableCache: true });
}

export async function runRagEvaluation({ runLiveLlm = false, topK = 6, chunkSize = 650, chunkOverlap = 100 } = {}) {
  return apiRequest('/assistant/evaluation/run', {
    method: 'POST',
    timeoutMs: 90000,
    body: JSON.stringify({
      run_live_llm: runLiveLlm,
      top_k: topK,
      chunk_size: chunkSize,
      chunk_overlap: chunkOverlap,
    }),
  });
}

export function getRagEvaluationExportUrl(format = 'json') {
  return `${API_BASE_URL}/assistant/evaluation/export?format=${encodeURIComponent(format)}`;
}

export async function getInterviewCapabilities() {
  return apiRequest('/interview/capabilities', { method: 'GET' });
}

export async function startInterview({
  jobRole,
  interviewType,
  difficulty,
  numQuestions = 3,
  interviewMode = 'text',
  durationMinutes = 15,
  language = 'en',
  useResume = false,
  jobDescription = '',
  enableFollowup = false,
}) {
  return apiRequest('/interview/start', {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify({
      job_role: jobRole,
      interview_type: interviewType,
      difficulty,
      num_questions: numQuestions,
      interview_mode: interviewMode,
      duration_minutes: durationMinutes,
      language,
      use_resume: useResume,
      job_description: jobDescription,
      enable_followup: enableFollowup,
    }),
  });
}

export async function submitInterviewConsent(sessionId, consentPayload) {
  return apiRequest(`/interview/sessions/${sessionId}/consent`, {
    method: 'POST',
    body: JSON.stringify(consentPayload),
  });
}

export async function submitSystemCheck(sessionId, checkPayload) {
  return apiRequest(`/interview/sessions/${sessionId}/system-check`, {
    method: 'POST',
    body: JSON.stringify(checkPayload),
  });
}

export async function beginInterviewSession(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}/begin`, {
    method: 'POST',
  });
}

export async function transcribeInterviewAudio(sessionId, questionNumber, audioBlob, filename = 'answer.webm') {
  const formData = new FormData();
  formData.append('question_number', String(questionNumber));
  formData.append('audio', audioBlob, filename);
  return apiRequest(`/interview/sessions/${sessionId}/transcribe`, {
    method: 'POST',
    body: formData,
    timeoutMs: 65000,
  });
}

export async function submitSpokenAnswer(sessionId, payload) {
  return apiRequest(`/interview/sessions/${sessionId}/spoken-answer`, {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify(payload),
  });
}

export async function submitHybridAnswer(sessionId, payload) {
  return apiRequest(`/interview/sessions/${sessionId}/hybrid-answer`, {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify(payload),
  });
}

export async function skipInterviewQuestion(sessionId, questionNumber, reason = 'skipped_by_candidate') {
  return apiRequest(`/interview/sessions/${sessionId}/skip`, {
    method: 'POST',
    body: JSON.stringify({ question_number: questionNumber, reason }),
  });
}

export async function recordInterviewEvents(sessionId, events) {
  return apiRequest(`/interview/sessions/${sessionId}/events`, {
    method: 'POST',
    body: JSON.stringify({ events }),
  });
}

export async function completeInterviewSession(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}/complete`, {
    method: 'POST',
    timeoutMs: 60000,
  });
}

export async function cancelInterviewSession(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}/cancel`, {
    method: 'POST',
  });
}

export async function reassessInterviewTranscript(
  sessionId,
  questionNumber,
  correctedTranscript,
  note,
  submittedCode = null,
  programmingLanguage = null
) {
  const payload = {
    question_number: questionNumber,
    corrected_transcript: correctedTranscript,
    note,
  };
  if (submittedCode !== null && submittedCode !== undefined) {
    payload.submitted_code = submittedCode;
  }
  if (programmingLanguage !== null && programmingLanguage !== undefined) {
    payload.programming_language = programmingLanguage;
  }
  return apiRequest(`/interview/sessions/${sessionId}/reassess`, {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify(payload),
  });
}

export async function getInterviewReport(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}/report`, { method: 'GET' });
}

export async function deleteInterviewSession(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}`, { method: 'DELETE' });
}

export async function submitInterviewAnswer({
  sessionId,
  questionNumber,
  userAnswer,
  answerFormat = null,
  typedAnswer = '',
  submittedCode = '',
  programmingLanguage = '',
}) {
  return apiRequest('/interview/answer', {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify({
      session_id: sessionId,
      question_number: questionNumber,
      user_answer: userAnswer,
      answer_format: answerFormat,
      typed_answer: typedAnswer,
      submitted_code: submittedCode,
      programming_language: programmingLanguage,
    }),
  });
}

export async function getInterviewHistory() {
  return apiRequest('/interview/history', { method: 'GET' });
}

export async function getInterviewSession(sessionId) {
  return apiRequest(`/interview/sessions/${sessionId}`, { method: 'GET' });
}

export async function generateCareerRoadmap({ targetRole, timeframe }) {
  return apiRequest('/career/roadmap', {
    method: 'POST',
    timeoutMs: 60000,
    body: JSON.stringify({ target_role: targetRole, timeframe }),
  });
}

export async function listCareerPlans() {
  return apiRequest('/career/plans', { method: 'GET' });
}

export async function toggleLearningTask(taskId, isCompleted) {
  return apiRequest(`/career/tasks/${taskId}`, {
    method: 'PATCH',
    body: JSON.stringify({ is_completed: isCompleted }),
  });
}

export async function getProgress() {
  return apiRequest('/progress', { method: 'GET' });
}

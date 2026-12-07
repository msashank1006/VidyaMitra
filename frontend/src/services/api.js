/**
 * Centralized API service for communicating with the FastAPI backend.
 * Uses HttpOnly cookies (credentials: 'include') and double-submit CSRF headers.
 */
const DEFAULT_API_BASE_URL =
  import.meta.env.PROD && import.meta.env.MODE !== 'test'
    ? '/api'
    : 'http://localhost:8000/api';
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/+$/, '');
const DEFAULT_TIMEOUT_MS = 45000;

let cachedCsrfToken = '';

function getCookie(name) {
  const match = document.cookie
    .split('; ')
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split('=')[1]) : '';
}

async function fetchFreshCsrfToken() {
  const res = await fetch(`${API_BASE_URL}/auth/csrf`, { credentials: 'include' });
  if (res.ok) {
    const csrfData = await res.json().catch(() => null);
    const token = csrfData?.csrf_token || getCookie('vidyamitra_csrf') || '';
    if (token) {
      cachedCsrfToken = token;
    }
    return token;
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
  const isMutation = ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method);

  const isFormData = options.body instanceof FormData;
  const headers = {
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
      headers['X-CSRF-Token'] = csrf;
    }
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), options.timeoutMs || DEFAULT_TIMEOUT_MS);

  try {
    const response = await fetch(url, {
      ...options,
      method,
      credentials: 'include',
      signal: controller.signal,
      headers,
    });

    if (
      response.status === 401 &&
      !options.skipRefresh &&
      !endpoint.startsWith('/auth/login') &&
      !endpoint.startsWith('/auth/refresh')
    ) {
      const refreshCsrf = getCookie('vidyamitra_csrf') || cachedCsrfToken || (await fetchFreshCsrfToken());
      const refreshRes = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          ...(refreshCsrf ? { 'X-CSRF-Token': refreshCsrf } : {}),
        },
      });
      if (refreshRes.ok) {
        return apiRequest(endpoint, { ...options, skipRefresh: true });
      }
    }

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const message =
        data?.detail ||
        data?.message ||
        `API request failed with status ${response.status}`;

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

      const error = new Error(message);
      error.status = response.status;
      throw error;
    }

    return data;
  } catch (err) {
    if (err?.name === 'AbortError') {
      const timeoutError = new Error(
        'Request timed out while waiting for the server. Please try again.'
      );
      timeoutError.status = 408;
      throw timeoutError;
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }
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
  return apiRequest('/health', { skipRefresh: true });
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
    timeoutMs: 25000,
  });
}

export async function deleteProfileAvatar() {
  return apiRequest('/profile/avatar', { method: 'DELETE' });
}

export async function getDashboard() {
  return apiRequest('/dashboard', { method: 'GET' });
}

export async function uploadResume(file) {
  const formData = new FormData();
  formData.append('file', file);
  return apiRequest('/resumes/upload', {
    method: 'POST',
    body: formData,
    timeoutMs: 20000,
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
    timeoutMs: 35000,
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
    timeoutMs: 35000,
    body: JSON.stringify({ target_role: targetRole, resume_id: resumeId }),
  });
}

export async function listSkillGaps() {
  return apiRequest('/skills/gaps', { method: 'GET' });
}

export async function chatWithAssistant(message) {
  return apiRequest('/assistant/chat', {
    method: 'POST',
    timeoutMs: 35000,
    body: JSON.stringify({ message }),
  });
}

export async function getChatHistory() {
  return apiRequest('/assistant/history', { method: 'GET' });
}

export async function clearChatHistory() {
  return apiRequest('/assistant/history', { method: 'DELETE' });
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
    timeoutMs: 35000,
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
    timeoutMs: 50000,
  });
}

export async function submitSpokenAnswer(sessionId, payload) {
  return apiRequest(`/interview/sessions/${sessionId}/spoken-answer`, {
    method: 'POST',
    timeoutMs: 35000,
    body: JSON.stringify(payload),
  });
}

export async function submitHybridAnswer(sessionId, payload) {
  return apiRequest(`/interview/sessions/${sessionId}/hybrid-answer`, {
    method: 'POST',
    timeoutMs: 35000,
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
    timeoutMs: 35000,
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
    timeoutMs: 35000,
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
    timeoutMs: 35000,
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
    timeoutMs: 35000,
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

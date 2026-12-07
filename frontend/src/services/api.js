/**
 * Centralized API service for communicating with the FastAPI backend.
 * Uses HttpOnly cookies (credentials: 'include') and double-submit CSRF headers.
 */
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

function getCookie(name) {
  const match = document.cookie
    .split('; ')
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split('=')[1]) : '';
}

export async function ensureCsrfToken() {
  const existing = getCookie('vidyamitra_csrf');
  if (existing) {
    return existing;
  }
  const data = await apiRequest('/auth/csrf', { method: 'GET', skipRefresh: true });
  return data?.csrf_token || getCookie('vidyamitra_csrf');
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
    let csrf = getCookie('vidyamitra_csrf');
    if (!csrf && endpoint !== '/auth/csrf') {
      const res = await fetch(`${API_BASE_URL}/auth/csrf`, { credentials: 'include' });
      if (res.ok) {
        const csrfData = await res.json().catch(() => null);
        csrf = csrfData?.csrf_token || getCookie('vidyamitra_csrf');
      }
    }
    if (csrf) {
      headers['X-CSRF-Token'] = csrf;
    }
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), options.timeoutMs || 10000);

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
      const refreshRes = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCookie('vidyamitra_csrf'),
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
      const error = new Error(message);
      error.status = response.status;
      throw error;
    }

    return data;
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

export async function startInterview({ jobRole, interviewType, difficulty, numQuestions = 3 }) {
  return apiRequest('/interview/start', {
    method: 'POST',
    timeoutMs: 35000,
    body: JSON.stringify({
      job_role: jobRole,
      interview_type: interviewType,
      difficulty,
      num_questions: numQuestions,
    }),
  });
}

export async function submitInterviewAnswer({ sessionId, questionNumber, userAnswer }) {
  return apiRequest('/interview/answer', {
    method: 'POST',
    timeoutMs: 35000,
    body: JSON.stringify({
      session_id: sessionId,
      question_number: questionNumber,
      user_answer: userAnswer,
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

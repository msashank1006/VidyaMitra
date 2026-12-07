import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import PublicLayout from './components/PublicLayout';
import AppLayout from './components/AppLayout';
import ProtectedRoute from './components/ProtectedRoute';
import { CardGridSkeleton } from './components/LoadingSkeleton';

import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import OtpVerificationPage from './pages/OtpVerificationPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage';
import ResetPasswordPage from './pages/ResetPasswordPage';

import DashboardPage from './pages/DashboardPage';
import StudentProfilePage from './pages/StudentProfilePage';

// Lazy-load heavy Recharts, MediaPipe, and module workspaces for faster initial load
const ResumeEvaluatorPage = lazy(() => import('./pages/ResumeEvaluatorPage'));
const ResumeReportPage = lazy(() => import('./pages/ResumeReportPage'));
const SkillGapAnalyzerPage = lazy(() => import('./pages/SkillGapAnalyzerPage'));
const InterviewTrainerPage = lazy(() => import('./pages/InterviewTrainerPage'));
const MockInterviewPage = lazy(() => import('./pages/MockInterviewPage'));
const CareerPlannerPage = lazy(() => import('./pages/CareerPlannerPage'));
const LearningRoadmapPage = lazy(() => import('./pages/LearningRoadmapPage'));
const AiAssistantPage = lazy(() => import('./pages/AiAssistantPage'));
const ProgressTrackerPage = lazy(() => import('./pages/ProgressTrackerPage'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const InterviewPreCheckPage = lazy(() => import('./pages/InterviewPreCheckPage'));
const VoiceVideoInterviewPage = lazy(() => import('./pages/VoiceVideoInterviewPage'));
const InterviewReportPage = lazy(() => import('./pages/InterviewReportPage'));

function withSuspense(node) {
  return <Suspense fallback={<CardGridSkeleton count={3} height="190px" />}>{node}</Suspense>;
}

export default function App() {
  return (
    <Routes>
      {/* Public & Authentication Routes */}
      <Route element={<PublicLayout />}>
        <Route path="/" element={<LandingPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/verify-otp" element={<OtpVerificationPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
      </Route>

      {/* Protected Student Workspace Routes */}
      <Route
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/profile" element={<StudentProfilePage />} />
        <Route path="/resume-evaluator" element={withSuspense(<ResumeEvaluatorPage />)} />
        <Route path="/resume-report" element={withSuspense(<ResumeReportPage />)} />
        <Route path="/skill-gap" element={withSuspense(<SkillGapAnalyzerPage />)} />
        <Route path="/interview-trainer" element={withSuspense(<InterviewTrainerPage />)} />
        <Route path="/mock-interview" element={withSuspense(<MockInterviewPage />)} />
        <Route path="/interview-setup" element={withSuspense(<InterviewPreCheckPage />)} />
        <Route path="/interview-report" element={withSuspense(<InterviewReportPage />)} />
        <Route path="/career-planner" element={withSuspense(<CareerPlannerPage />)} />
        <Route path="/learning-roadmap" element={withSuspense(<LearningRoadmapPage />)} />
        <Route path="/assistant" element={withSuspense(<AiAssistantPage />)} />
        <Route path="/progress" element={withSuspense(<ProgressTrackerPage />)} />
        <Route path="/settings" element={withSuspense(<SettingsPage />)} />
      </Route>

      {/* Distraction-free Fullscreen Voice/Video Live Interview Studio */}
      <Route
        path="/live-interview"
        element={
          <ProtectedRoute>
            <Suspense fallback={<div className="interview-studio-shell">Loading interview studio...</div>}>
              <VoiceVideoInterviewPage />
            </Suspense>
          </ProtectedRoute>
        }
      />

      {/* Fallback */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

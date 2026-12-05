import { Navigate, Route, Routes } from 'react-router-dom';
import PublicLayout from './components/PublicLayout';
import AppLayout from './components/AppLayout';
import ProtectedRoute from './components/ProtectedRoute';

import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import OtpVerificationPage from './pages/OtpVerificationPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage';
import ResetPasswordPage from './pages/ResetPasswordPage';

import DashboardPage from './pages/DashboardPage';
import StudentProfilePage from './pages/StudentProfilePage';
import ResumeEvaluatorPage from './pages/ResumeEvaluatorPage';
import ResumeReportPage from './pages/ResumeReportPage';
import SkillGapAnalyzerPage from './pages/SkillGapAnalyzerPage';
import InterviewTrainerPage from './pages/InterviewTrainerPage';
import MockInterviewPage from './pages/MockInterviewPage';
import CareerPlannerPage from './pages/CareerPlannerPage';
import LearningRoadmapPage from './pages/LearningRoadmapPage';
import AiAssistantPage from './pages/AiAssistantPage';
import ProgressTrackerPage from './pages/ProgressTrackerPage';
import SettingsPage from './pages/SettingsPage';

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
        <Route path="/resume-evaluator" element={<ResumeEvaluatorPage />} />
        <Route path="/resume-report" element={<ResumeReportPage />} />
        <Route path="/skill-gap" element={<SkillGapAnalyzerPage />} />
        <Route path="/interview-trainer" element={<InterviewTrainerPage />} />
        <Route path="/mock-interview" element={<MockInterviewPage />} />
        <Route path="/career-planner" element={<CareerPlannerPage />} />
        <Route path="/learning-roadmap" element={<LearningRoadmapPage />} />
        <Route path="/assistant" element={<AiAssistantPage />} />
        <Route path="/progress" element={<ProgressTrackerPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>

      {/* Fallback */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

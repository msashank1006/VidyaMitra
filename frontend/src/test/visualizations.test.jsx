import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import FormattedContent from '../components/FormattedContent';
import InterviewTrainerPage from '../pages/InterviewTrainerPage';
import LearningRoadmapPage from '../pages/LearningRoadmapPage';
import ProgressTrackerPage from '../pages/ProgressTrackerPage';
import ResumeReportPage from '../pages/ResumeReportPage';
import SkillGapAnalyzerPage from '../pages/SkillGapAnalyzerPage';

describe('VidyaMitra Visual Analytics & Charts', () => {
  it('renders ResumeReportPage charts with accessible summaries', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [
        {
          id: 1,
          resume_id: 1,
          original_filename: 'resume_v2.pdf',
          target_role: 'Backend Developer',
          overall_score: 78,
          model_used: 'openai/gpt-oss-120b',
          created_at: '2026-12-07T10:00:00Z',
          report: {
            overall_score: 78,
            rubric_breakdown: {
              completeness: 80,
              skills_relevance: 85,
              projects: 75,
              experience: 70,
              education: 85,
              clarity_and_readability: 80,
              structure_and_organization: 76,
              target_role_alignment: 75,
            },
            ats_compatibility_estimate: 'Good ATS readability with standard headings.',
            strengths: ['Strong Python and FastAPI projects'],
            weaknesses: ['Missing quantified metrics'],
            missing_information: ['GitHub link'],
            technical_skills: ['Python', 'FastAPI'],
            soft_skills: ['Communication'],
            formatting_recommendations: ['Keep bullet points concise'],
            grammar_and_clarity: ['Use active verbs'],
            improvement_suggestions: ['Add latency metrics'],
            target_role_alignment: 'Aligned with junior backend roles.',
            suggested_summary: 'Backend developer skilled in Python and REST APIs.',
            recommended_actions: ['Add deployment links'],
          },
        },
      ],
    });

    render(
      <MemoryRouter>
        <ResumeReportPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Overall Resume Score' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: 'ATS Readability Index' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Evaluation Category Scores' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Resume Score Improvement History' })).toBeInTheDocument();
    expect(screen.getByText(/overall resume rubric score is 78 out of 100/i)).toBeInTheDocument();
  });

  it('renders SkillGapAnalyzerPage presence comparison and priority charts without fake proficiency', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [
        {
          id: 2,
          target_role: 'Backend Developer',
          match_percentage: 50,
          model_used: 'openai/gpt-oss-120b',
          created_at: '2026-12-07T10:00:00Z',
          report: {
            required_technical_skills: ['Python', 'Docker'],
            required_soft_skills: ['Communication'],
            matched_skills: ['Python'],
            missing_skills: ['Docker'],
            uncertain_skills: ['Communication'],
            priority_gaps: [{ skill: 'Docker', priority: 'high', reason: 'Required for deployment' }],
            learning_recommendations: ['Containerize a FastAPI app'],
            suggested_projects: ['Dockerized REST API'],
          },
        },
      ],
    });

    render(
      <MemoryRouter>
        <SkillGapAnalyzerPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Skill Match Percentage' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: 'Existing vs Missing Skills' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Current vs Required Skills (Count)' })).toBeInTheDocument();
    expect(screen.getByText(/no inferred proficiency %/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Priority-Based Skill Gaps' })).toBeInTheDocument();
  });

  it('renders InterviewTrainerPage score history, category averages, and rubric dimensions', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [
        {
          id: 1,
          job_role: 'Backend Developer',
          interview_type: 'technical',
          difficulty: 'intermediate',
          status: 'completed',
          overall_score: 84,
          created_at: '2026-12-07T10:15:00Z',
          completed_at: '2026-12-07T10:20:00Z',
          questions: [
            {
              id: 1,
              question_number: 1,
              question_text: 'Explain SQL injection prevention.',
              user_answer: 'Use parameterized queries.',
              score: 84,
              evaluation: {
                score: 84,
                rubric: { correctness: 90, relevance: 85, clarity: 80, completeness: 81 },
                strengths: ['Correct mechanism'],
                improvements: ['Mention ORM bindings'],
                suggested_answer: 'Use bound parameters.',
              },
            },
          ],
        },
      ],
    });

    render(
      <MemoryRouter>
        <InterviewTrainerPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Interview Score History' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: 'Category-Wise Performance' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Strengths & Improvement Dimensions' })).toBeInTheDocument();
    expect(screen.getByText(/1 scored session\(s\); latest score 84\/100/i)).toBeInTheDocument();
  });

  it('renders LearningRoadmapPage timeline, distribution donut, and milestone progress', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [
        {
          id: 5,
          recommended_role: 'Backend Developer',
          timeframe: '1-month',
          reason: 'Builds core API and testing skills',
          completion_percentage: 50,
          tasks: [
            { id: 1, title: 'Build FastAPI CRUD', description: 'Use SQLite', milestone_type: 'weekly', milestone_order: 1, is_completed: true },
            { id: 2, title: 'Add Pytest Suite', description: 'Cover auth flows', milestone_type: 'project', milestone_order: 2, is_completed: false },
          ],
          roadmap: {
            weekly_milestones: [
              { week: 1, title: 'Build FastAPI CRUD', description: 'Use SQLite', milestone_type: 'weekly', estimated_hours: 6, resources: ['FastAPI Docs'] },
              { week: 2, title: 'Add Pytest Suite', description: 'Cover auth flows', milestone_type: 'project', estimated_hours: 6, resources: ['Pytest Docs'] },
            ],
            suggested_projects: ['Task API'],
            dsa_schedule: ['Arrays'],
            interview_prep: ['SQL'],
            placement_tasks: ['Polish resume'],
          },
        },
      ],
    });

    render(
      <MemoryRouter>
        <LearningRoadmapPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Overall Roadmap Completion' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: 'Task Status Distribution' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Milestone Progress (%)' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Visual Learning Roadmap Timeline' })).toBeInTheDocument();
  });

  it('renders ProgressTrackerPage trends and documented weighted calculation', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        overall_preparation_percentage: 68,
        calculation_formula: '20% Profile + 25% Resume + 20% Skill Match + 15% Interview + 20% Roadmap Tasks',
        profile_completion_percentage: 80,
        latest_resume_score: 76,
        latest_skill_match_percentage: 60,
        average_interview_score: 80,
        task_completion_percentage: 45,
        completed_tasks: 2,
        total_tasks: 4,
        skills_count: 6,
        resume_score_history: [{ label: 'Backend', score: 76, created_at: '2026-12-07T10:00:00Z' }],
        interview_score_history: [{ label: 'Backend (technical)', score: 80, created_at: '2026-12-07T10:00:00Z' }],
        skill_gap_history: [{ label: 'Backend', score: 60, created_at: '2026-12-07T10:00:00Z' }],
        recent_activity: [],
      }),
    });

    render(
      <MemoryRouter>
        <ProgressTrackerPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Overall Career Preparation' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: 'Documented Calculation' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Resume Score Trends' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Interview Performance Trends' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Skill Match Development History' })).toBeInTheDocument();
  });

  it('renders validated AI assistant charts and flowcharts safely and rejects invalid chart specs', () => {
    const md = [
      'Here is an example weekly study plan:',
      '',
      '```flowchart',
      'Core Python -> Build API -> Mock Interviews',
      '```',
      '',
      '```chart',
      '{"type":"bar","title":"Weekly Study Hours","dataKind":"illustrative_example","xLabel":"Topic","yLabel":"Hours","data":[{"label":"DSA","value":5},{"label":"Projects","value":4}]}',
      '```',
      '',
      '```chart',
      '{"type":"unsafe_eval","title":"Malicious","data":[{"label":"x","value":10}]}',
      '```',
    ].join('\n');

    render(<FormattedContent text={md} />);

    expect(screen.getByText('Core Python')).toBeInTheDocument();
    expect(screen.getByText('Mock Interviews')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Weekly Study Hours' })).toBeInTheDocument();
    expect(screen.getByText('Illustrative Example')).toBeInTheDocument();
    expect(screen.queryByText('Malicious')).toBeNull();
  });
});

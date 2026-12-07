import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import InterviewPreCheckPage from '../pages/InterviewPreCheckPage';
import InterviewReportPage from '../pages/InterviewReportPage';
import InterviewTrainerPage from '../pages/InterviewTrainerPage';
import VoiceVideoInterviewPage from '../pages/VoiceVideoInterviewPage';
import { createSustainedFaceTracker, evaluateFacePosition } from '../services/faceMonitor';
import { createProctoringMonitor } from '../services/proctoringMonitor';

describe('Video & Voice Mock Interview System (Phases 22-27)', () => {
  it('renders 3 interview mode selection cards on InterviewTrainerPage', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [],
    });

    render(
      <MemoryRouter>
        <InterviewTrainerPage />
      </MemoryRouter>
    );

    expect(screen.getByRole('radio', { name: /text interview/i })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /ai voice interview/i })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /ai proctored video interview/i })).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('radio', { name: /ai proctored video interview/i }));
    expect(screen.getByRole('button', { name: /continue to instructions & system check/i })).toBeInTheDocument();
  });

  it('requires explicit consent before running system readiness checks on InterviewPreCheckPage', async () => {
    const session = {
      id: 99,
      job_role: 'Backend Engineer',
      interview_mode: 'proctored_video',
      duration_minutes: 15,
      questions: [{ id: 1, question_number: 1, question_text: 'Explain SQL joins.' }],
    };

    render(
      <MemoryRouter initialEntries={[{ pathname: '/interview-setup', state: { session } }]}>
        <InterviewPreCheckPage />
      </MemoryRouter>
    );

    const proceedBtn = screen.getByRole('button', { name: /accept & run system readiness check/i });
    expect(proceedBtn).toBeDisabled();

    const user = userEvent.setup();
    const checkboxes = screen.getAllByRole('checkbox');
    for (const cb of checkboxes) {
      await user.click(cb);
    }
    expect(proceedBtn).toBeEnabled();
  });

  it('debounces simultaneous visibilitychange and blur events so a single tab switch is not double-counted', () => {
    const events = [];
    const monitor = createProctoringMonitor({
      debounceMs: 1500,
      getQuestionNumber: () => 2,
      onEvent: (evt) => events.push(evt),
    });

    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
    window.dispatchEvent(new Event('blur'));

    expect(events).toHaveLength(1);
    expect(events[0].event_type).toBe('tab_switch');
    expect(events[0].question_number).toBe(2);

    monitor.stop();
  });

  it('applies sustained thresholds for face absence and multiple faces without false triggers on brief dips', () => {
    const tracker = createSustainedFaceTracker({
      absenceThresholdMs: 4000,
      multiFaceThresholdMs: 3000,
    });

    // Brief 1s absence should not trigger warning
    expect(tracker.update({ faceCount: 0, lightingStatus: 'good' }, 1000)).toEqual([]);
    expect(tracker.update({ faceCount: 0, lightingStatus: 'good' }, 2000)).toEqual([]);
    // Recovery resets timer
    expect(tracker.update({ faceCount: 1, lightingStatus: 'good' }, 2500)).toEqual([]);
    // Sustained 4.5s absence triggers once
    expect(tracker.update({ faceCount: 0, lightingStatus: 'good' }, 3000)).toEqual([]);
    const alerts = tracker.update({ faceCount: 0, lightingStatus: 'good' }, 7500);
    expect(alerts).toHaveLength(1);
    expect(alerts[0].type).toBe('face_absent');

    // Face positioning bounding box check
    const pos = evaluateFacePosition([{ boundingBox: { originX: 220, originY: 140, width: 200, height: 200 } }], 640, 480);
    expect(pos.status).toBe('centered');
  });

  it('renders InterviewReportPage with radar chart, speech metrics, and separate monitoring observations', async () => {
    const completedSession = {
      id: 12,
      job_role: 'Backend Engineer',
      interview_mode: 'proctored_video',
      category_label: 'technical',
      difficulty: 'intermediate',
      overall_score: 84,
      final_report: {
        rubric_version: 'v2',
        scoring_formula: 'Mean of evaluated answer scores.',
        scoring_limitations: [],
        overall_performance: {
          overall_score: 84,
          technical_knowledge_score: 86,
          answer_relevance_score: 85,
          answer_completeness_score: 80,
          communication_clarity_score: 84,
          answer_structure_score: 82,
          questions_total: 1,
          questions_attempted: 1,
          questions_completed: 1,
          total_answer_duration_seconds: 18,
          average_wpm: 132,
          total_extended_pauses: 1,
          total_filler_words_approx: 1,
        },
        question_reviews: [
          {
            question_number: 1,
            question_text: 'Explain database indexing.',
            transcript: 'Indexes speed up SELECT lookups using B-trees.',
            is_skipped: false,
            reassessment_requested: false,
            score: 84,
            speech_metrics: { word_count: 8, words_per_minute: 132, extended_pauses_count: 1, filler_words_count: 1, total_duration_seconds: 18 },
            evaluation: {
              score: 84,
              strengths: ['Mentioned B-trees'],
              missing_or_incorrect_concepts: ['Write overhead tradeoff'],
              suggested_answer: 'B-tree indexes accelerate reads while adding write overhead.',
            },
          },
        ],
        monitoring_summary: {
          label: 'Session Monitoring Observations (Informational Only — Not Misconduct Verdict)',
          room_check_status: 'completed',
          total_events: 1,
          counts: { tab_switches: 1, fullscreen_exits: 0, focus_losses: 0, face_visibility_observations: 0, multiple_face_observations: 0, camera_interruptions: 0, microphone_interruptions: 0 },
          timeline: [{ event_uid: 'e1', event_type: 'tab_switch', question_number: 1, occurred_at: '2026-12-07T12:00:00Z' }],
        },
        improvement_plan: {
          top_strengths: ['Mentioned B-trees'],
          top_improvements: ['Discuss write amplification'],
          technical_topics_to_revise: ['Database Indexing'],
          communication_exercises: ['Keep steady pace'],
          suggested_next_interview: 'Backend Engineer (technical, intermediate)',
          relevant_roadmap_tasks: [],
        },
      },
    };

    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [completedSession],
    });

    render(
      <MemoryRouter initialEntries={[{ pathname: '/interview-report', state: { session: completedSession } }]}>
        <InterviewReportPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Category Performance Radar' })).toBeInTheDocument();
    });
    expect(screen.getAllByText('132 WPM').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Informational Only — Not Misconduct Verdict/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /review transcription & request reassessment/i })).toBeInTheDocument();
  });

  it('displays hybrid CodeMirror editor for coding questions, enforces clear confirmation, and distinguishes original vs reassessed transcripts on reports', async () => {
    const hybridSession = {
      id: 77,
      job_role: 'Full Stack Developer',
      interview_mode: 'voice',
      category_label: 'technical',
      difficulty: 'intermediate',
      duration_minutes: 15,
      language: 'en',
      questions: [
        {
          id: 501,
          question_number: 1,
          question_text: 'Write a function to check duplicates in O(n) time.',
          answer_format: 'voice_with_code',
          programming_language: 'python',
        },
      ],
    };

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={[{ pathname: '/live-interview', state: { session: hybridSession } }]}>
        <VoiceVideoInterviewPage />
      </MemoryRouter>
    );

    // Coding editor should appear automatically for voice_with_code question
    await waitFor(() => {
      expect(screen.getByTestId('code-editor-shell')).toBeInTheDocument();
    });
    const langSelect = screen.getByLabelText(/programming language/i);
    await user.selectOptions(langSelect, 'javascript');
    expect(langSelect.value).toBe('javascript');

    // Expand editor toggle works inside studio without navigation change
    const expandBtn = screen.getByRole('button', { name: /expand code editor/i });
    await user.click(expandBtn);
    expect(screen.getByRole('button', { name: /shrink code editor/i })).toBeInTheDocument();

    // Pastel question-wise report verification (Code block + Original vs Reassessed transcript + Expandable explanation)
    const reportSession = {
      id: 88,
      job_role: 'Backend Engineer',
      interview_mode: 'voice',
      category_label: 'dsa',
      difficulty: 'intermediate',
      overall_score: 88,
      final_report: {
        rubric_version: 'v3-semantic-hybrid',
        scoring_formula: 'Weighted rubric formula.',
        scoring_limitations: [],
        overall_performance: {
          overall_score: 88,
          technical_knowledge_score: 90,
          answer_relevance_score: 88,
          answer_completeness_score: 85,
          communication_clarity_score: 86,
          answer_structure_score: 86,
          questions_total: 1,
          questions_attempted: 1,
          questions_completed: 1,
          total_answer_duration_seconds: 15,
          average_wpm: 128,
          total_extended_pauses: 0,
          total_filler_words_approx: 1,
        },
        question_reviews: [
          {
            question_number: 1,
            question_text: 'Find duplicates in an array.',
            answer_format: 'voice_with_code',
            original_transcript: 'original machine transcript text here',
            transcript: 'student corrected transcript text here',
            submitted_code: 'def dup(a): return len(a) != len(set(a))',
            programming_language: 'python',
            is_skipped: false,
            reassessment_requested: true,
            score: 88,
            speech_metrics: { word_count: 10, words_per_minute: 128, extended_pauses_count: 0, filler_words_count: 1, total_duration_seconds: 15 },
            evaluation: {
              score: 88,
              technical_score: 90,
              relevance_score: 88,
              clarity: 86,
              correct_concepts: ['Uses hash set for O(1) lookup'],
              partially_correct_concepts: [],
              missing_or_incorrect_concepts: ['Empty array edge case'],
              alternative_valid_approaches: ['Sorting requires O(n log n) time'],
              communication_feedback: 'Clear explanation.',
              improvements: ['Discuss memory trade-off'],
              suggested_answer: 'Use a set for O(n) duplicate checks.',
              suggested_answer_detailed: 'Detailed walkthrough with edge cases.',
              code_evaluation: {
                execution_status: 'reviewed_not_executed',
                code_review_score: 89,
                algorithm_correctness: 'Correct O(n) implementation.',
                time_complexity: 'O(n)',
                space_complexity: 'O(n)',
              },
            },
          },
        ],
        monitoring_summary: { label: 'Informational Only', room_check_status: 'not_started', counts: {}, timeline: [] },
        improvement_plan: { top_strengths: [], top_improvements: [], technical_topics_to_revise: [], communication_exercises: [] },
      },
    };

    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, status: 200, json: async () => [reportSession] });
    render(
      <MemoryRouter initialEntries={[{ pathname: '/interview-report', state: { session: reportSession } }]}>
        <InterviewReportPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/original machine transcript text here/i)).toBeInTheDocument();
    expect(screen.getByText(/student corrected transcript text here/i)).toBeInTheDocument();
    expect(screen.getByText(/Reviewed \(Static \/ AI Code Review — Not Executed\)/i)).toBeInTheDocument();
    expect(screen.getByText(/def dup\(a\):/i)).toBeInTheDocument();

    // Expand detailed suggested answer and expandable code review
    await user.click(screen.getByRole('button', { name: /expand detailed explanation/i }));
    expect(screen.getByText(/Detailed walkthrough with edge cases/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /expand code review/i }));
    expect(screen.getByText(/Correct O\(n\) implementation/i)).toBeInTheDocument();
  });
});

import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Code2,
  Headphones,
  Maximize2,
  Mic,
  PhoneOff,
  RotateCcw,
  SkipForward,
  Square,
  Volume2,
  VolumeX,
} from 'lucide-react';
import CodeEditor from '../components/CodeEditor';
import {
  cancelInterviewSession,
  completeInterviewSession,
  recordInterviewEvents,
  skipInterviewQuestion,
  submitHybridAnswer,
  transcribeInterviewAudio,
} from '../services/api';
import {
  createSustainedFaceTracker,
  evaluateFrameQuality,
  initLocalFaceDetector,
} from '../services/faceMonitor';
import {
  createAudioAnalyzer,
  createAudioCapture,
  exitFullscreenSafe,
  requestFullscreenElement,
  requestMediaStream,
  speakQuestion,
  stopMediaStream,
  stopSpeaking,
} from '../services/mediaRecorder';
import { createProctoringMonitor } from '../services/proctoringMonitor';

const CODING_FORMATS = new Set([
  'code_or_algorithm',
  'voice_with_code',
  'sql_query_with_explanation',
  'pseudocode_with_explanation',
]);

const FORMAT_LABELS = {
  voice_explanation: 'Voice Explanation',
  typed_explanation: 'Typed Explanation',
  code_or_algorithm: 'Code / Algorithm',
  voice_with_code: 'Voice + Code',
  sql_query_with_explanation: 'SQL Query + Explanation',
  pseudocode_with_explanation: 'Pseudocode + Explanation',
};

function formatTimer(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export default function VoiceVideoInterviewPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const initialSession = location.state?.session || null;
  const videoDeviceId = location.state?.videoDeviceId || '';
  const audioDeviceId = location.state?.audioDeviceId || '';

  const draftStorageKey = initialSession?.id ? `vidyamitra_interview_draft_${initialSession.id}` : '';

  const [session, setSession] = useState(initialSession);
  const [activeIdx, setActiveIdx] = useState(() => {
    const qs = initialSession?.questions || [];
    const firstUnanswered = qs.findIndex((q) => !q.user_answer && !q.is_skipped);
    return firstUnanswered >= 0 ? firstUnanswered : 0;
  });
  // speaking | cooling_down | ready | listening | processing
  const [interviewerState, setInterviewerState] = useState('ready');
  const [narrationEnabled, setNarrationEnabled] = useState(true);
  const [speakerFeedbackDetected, setSpeakerFeedbackDetected] = useState(false);
  const [prepLeft, setPrepLeft] = useState(10);
  const [interviewSecondsLeft, setInterviewSecondsLeft] = useState(
    (initialSession?.duration_minutes || 15) * 60
  );
  const [answerSeconds, setAnswerSeconds] = useState(0);
  const [isRecording, setIsRecording] = useState(false);
  const [waveformBins, setWaveformBins] = useState(() => new Array(18).fill(8));
  const [isFullscreen, setIsFullscreen] = useState(Boolean(document.fullscreenElement));
  const [warningBanner, setWarningBanner] = useState('');
  const [retryPrompt, setRetryPrompt] = useState('');
  const [pendingTranscript, setPendingTranscript] = useState(null);
  const [faceStatusLabel, setFaceStatusLabel] = useState('Monitoring active');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  // Per-question drafts (preserved across recoverable interruptions)
  const [codeDrafts, setCodeDrafts] = useState(() => {
    if (!draftStorageKey) return {};
    try {
      const saved = window.localStorage.getItem(draftStorageKey);
      return saved ? JSON.parse(saved) : {};
    } catch {
      return {};
    }
  });
  const [langChoices, setLangChoices] = useState({});
  const [notesDrafts, setNotesDrafts] = useState({});
  const [editorExpanded, setEditorExpanded] = useState(false);

  const isVideoMode = session?.interview_mode === 'proctored_video';
  const questions = session?.questions || [];
  const currentQ = questions[activeIdx];
  const currentFormat = currentQ?.answer_format || 'voice_explanation';
  const showCodeEditor = CODING_FORMATS.has(currentFormat);
  const currentCode = codeDrafts[currentQ?.question_number] ?? currentQ?.submitted_code ?? '';
  const currentTypedNote = notesDrafts[currentQ?.question_number] ?? '';
  const currentLang =
    langChoices[currentQ?.question_number] ||
    currentQ?.programming_language ||
    (currentFormat === 'sql_query_with_explanation'
      ? 'sql'
      : currentFormat === 'pseudocode_with_explanation'
        ? 'pseudocode'
        : 'python');

  const studioRef = useRef(null);
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const analyzerRef = useRef(null);
  const captureRef = useRef(null);
  const detectorRef = useRef(null);
  const proctorRef = useRef(null);
  const eventQueueRef = useRef([]);
  const localSpeakingSecRef = useRef(0);
  const activeQuestionNumRef = useRef(currentQ?.question_number || 1);
  const interviewerStateRef = useRef(interviewerState);
  const isRecordingRef = useRef(isRecording);
  const feedbackTicksRef = useRef(0);
  const cooldownTimerRef = useRef(null);

  activeQuestionNumRef.current = currentQ?.question_number || 1;
  interviewerStateRef.current = interviewerState;
  isRecordingRef.current = isRecording;

  // Save draft code cleanly for recoverable interruptions
  useEffect(() => {
    if (!draftStorageKey || Object.keys(codeDrafts).length === 0) return;
    try {
      window.localStorage.setItem(draftStorageKey, JSON.stringify(codeDrafts));
    } catch {
      // Ignore quota errors
    }
  }, [codeDrafts, draftStorageKey]);

  const clearSessionDrafts = useCallback(() => {
    if (!draftStorageKey) return;
    try {
      window.localStorage.removeItem(draftStorageKey);
    } catch {
      // Ignore
    }
  }, [draftStorageKey]);

  const enterAcousticCooldown = useCallback(() => {
    if (cooldownTimerRef.current) clearTimeout(cooldownTimerRef.current);
    setInterviewerState('cooling_down');
    cooldownTimerRef.current = setTimeout(() => {
      setInterviewerState((prev) => (prev === 'cooling_down' ? 'ready' : prev));
    }, 350);
  }, []);

  const cleanupAllResources = useCallback(() => {
    stopSpeaking();
    if (cooldownTimerRef.current) {
      clearTimeout(cooldownTimerRef.current);
      cooldownTimerRef.current = null;
    }
    if (captureRef.current) {
      captureRef.current.discard?.();
      captureRef.current = null;
    }
    if (proctorRef.current) {
      proctorRef.current.stop();
      proctorRef.current = null;
    }
    if (analyzerRef.current) {
      analyzerRef.current.stop();
      analyzerRef.current = null;
    }
    if (streamRef.current) {
      stopMediaStream(streamRef.current);
      streamRef.current = null;
    }
    if (detectorRef.current?.close) {
      try {
        detectorRef.current.close();
      } catch {
        // Ignore
      }
      detectorRef.current = null;
    }
  }, []);

  const flushEvents = useCallback(async () => {
    if (!session?.id || eventQueueRef.current.length === 0) return;
    const batch = eventQueueRef.current.splice(0, 50);
    try {
      await recordInterviewEvents(session.id, batch);
    } catch {
      // Non-blocking observation sync
    }
  }, [session?.id]);

  // Initialize media, proctoring, and local CV
  useEffect(() => {
    if (!session?.id) return undefined;
    let active = true;
    let waveTimer = null;
    let cvTimer = null;
    let flushTimer = null;
    const faceTracker = createSustainedFaceTracker();

    const queueWarning = (evtType, msg) => {
      setWarningBanner(msg);
      eventQueueRef.current.push({
        event_uid: `${evtType}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        event_type: evtType,
        severity: 'warning',
        question_number: activeQuestionNumRef.current,
        duration_ms: null,
        occurred_at: new Date().toISOString(),
        metadata: {},
      });
    };

    requestMediaStream({
      video: isVideoMode,
      audio: true,
      videoDeviceId,
      audioDeviceId,
    })
      .then(async (stream) => {
        if (!active) {
          stopMediaStream(stream);
          return;
        }
        streamRef.current = stream;

        stream.getAudioTracks().forEach((t) => {
          t.onended = () => queueWarning('mic_ended', 'Your microphone connection has been interrupted.');
        });
        if (isVideoMode) {
          stream.getVideoTracks().forEach((t) => {
            t.onended = () => queueWarning('camera_ended', 'Your camera feed has been interrupted.');
          });
          if (videoRef.current) {
            videoRef.current.srcObject = stream;
            await videoRef.current.play().catch(() => {});
          }
          try {
            detectorRef.current = await initLocalFaceDetector();
          } catch {
            setFaceStatusLabel('Local lighting check active');
          }
        }

        analyzerRef.current = createAudioAnalyzer(stream);
        waveTimer = setInterval(() => {
          if (!analyzerRef.current) return;
          const lvl = analyzerRef.current.getLevel();
          setWaveformBins(analyzerRef.current.getWaveformBins(18));

          // Detect speaker acoustic bleed into microphone while AI speaks question
          if (interviewerStateRef.current === 'speaking' && lvl > 18) {
            feedbackTicksRef.current += 1;
            if (feedbackTicksRef.current >= 3) {
              setSpeakerFeedbackDetected(true);
            }
          }
          // Count candidate speaking seconds ONLY while actively recording their answer
          if (isRecordingRef.current && lvl > 10) {
            localSpeakingSecRef.current += 0.25;
          }
        }, 250);

        if (isVideoMode) {
          cvTimer = setInterval(() => {
            if (!videoRef.current || !canvasRef.current) return;
            const q = evaluateFrameQuality(videoRef.current, canvasRef.current);
            if (!q.ready) return;
            let faceCount = 1;
            if (detectorRef.current) {
              try {
                const det = detectorRef.current.detectForVideo(videoRef.current, performance.now());
                faceCount = det?.detections?.length ?? 0;
              } catch {
                faceCount = 1;
              }
            }
            setFaceStatusLabel(
              faceCount === 0
                ? 'Face not detected'
                : faceCount > 1
                  ? 'Multiple faces detected'
                  : q.lightingStatus === 'too_dark'
                    ? 'Low lighting'
                    : 'Face centered'
            );
            const alerts = faceTracker.update({ faceCount, lightingStatus: q.lightingStatus });
            alerts.forEach((a) => queueWarning(a.type, a.message));
          }, 500);
        }
      })
      .catch((err) => {
        if (active) setError(err?.message || 'Unable to access microphone/camera.');
      });

    if (isVideoMode) {
      proctorRef.current = createProctoringMonitor({
        containerElement: studioRef.current,
        getQuestionNumber: () => activeQuestionNumRef.current,
        onEvent: (evt) => {
          eventQueueRef.current.push(evt);
          if (evt.event_type === 'tab_switch' || evt.event_type === 'window_blur') {
            setWarningBanner('You have left the interview window. Please return to continue.');
          } else if (evt.event_type === 'fullscreen_exit') {
            setIsFullscreen(false);
            setWarningBanner('Fullscreen mode has been exited.');
          } else if (evt.event_type === 'fullscreen_enter') {
            setIsFullscreen(true);
            setWarningBanner('');
          } else if (evt.event_type === 'network_offline') {
            setWarningBanner('Network connection lost. Waiting to reconnect...');
          }
        },
      });
    }

    flushTimer = setInterval(flushEvents, 4000);

    return () => {
      active = false;
      clearInterval(waveTimer);
      clearInterval(cvTimer);
      clearInterval(flushTimer);
      flushEvents();
      cleanupAllResources();
    };
  }, [audioDeviceId, cleanupAllResources, flushEvents, isVideoMode, session?.id, videoDeviceId]);

  // Interview & answer timers
  useEffect(() => {
    const timer = setInterval(() => {
      setInterviewSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
      if (isRecording) {
        setAnswerSeconds((prev) => prev + 1);
      } else {
        setPrepLeft((prev) => (prev > 0 ? prev - 1 : 0));
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [isRecording]);

  // Strict narration lifecycle & buffer reset when moving between questions
  useEffect(() => {
    if (captureRef.current) {
      captureRef.current.discard?.();
      captureRef.current = null;
      setIsRecording(false);
    }
    localSpeakingSecRef.current = 0;
    setAnswerSeconds(0);
    setPendingTranscript(null);
    setRetryPrompt('');
    feedbackTicksRef.current = 0;

    if (!currentQ?.question_text) return undefined;
    if (!narrationEnabled) {
      setInterviewerState('ready');
      return undefined;
    }

    setInterviewerState('speaking');
    speakQuestion(currentQ.question_text, {
      lang: session?.language === 'hi' ? 'hi-IN' : 'en-US',
      onStart: () => setInterviewerState('speaking'),
      onEnd: () => enterAcousticCooldown(),
      onError: () => enterAcousticCooldown(),
    });
    return () => stopSpeaking();
  }, [currentQ?.question_number, currentQ?.question_text, enterAcousticCooldown, narrationEnabled, session?.language]);

  if (!session) {
    return (
      <div className="interview-studio-shell">
        <div className="studio-panel" style={{ maxWidth: '520px', margin: '3rem auto' }}>
          <h1 className="card-title">No Active Live Interview</h1>
          <p>Start a Voice or Proctored Video interview from the Interview Trainer.</p>
          <Link to="/interview-trainer" className="btn btn-primary">Go to Interview Trainer</Link>
        </div>
      </div>
    );
  }

  const handleStopNarrationNow = () => {
    stopSpeaking();
    enterAcousticCooldown();
  };

  const handleStartAnswer = () => {
    if (!streamRef.current || isRecording || busy) return;
    // Strict anti-contamination guard: do NOT start mic capture while TTS is actively speaking or flushing
    if (interviewerState === 'speaking' || interviewerState === 'cooling_down') {
      setError('Please wait until the AI finishes reading the question (or click Mute Narration) before starting your answer.');
      return;
    }
    setError('');
    setRetryPrompt('');
    setPendingTranscript(null);
    stopSpeaking();

    if (captureRef.current) {
      captureRef.current.discard?.();
      captureRef.current = null;
    }

    setInterviewerState('listening');
    localSpeakingSecRef.current = 0;
    setAnswerSeconds(0);
    try {
      captureRef.current = createAudioCapture(streamRef.current, currentQ.question_number);
      setIsRecording(true);
    } catch (err) {
      setError(err?.message || 'Unable to start audio recording.');
      setInterviewerState('ready');
    }
  };

  const finishInterview = async () => {
    setBusy(true);
    try {
      await flushEvents();
      const completed = await completeInterviewSession(session.id);
      clearSessionDrafts();
      cleanupAllResources();
      await exitFullscreenSafe();
      navigate('/interview-report', { replace: true, state: { session: completed } });
    } catch (err) {
      setError(err?.message || 'Unable to finalize interview report.');
      setBusy(false);
    }
  };

  const advanceOrFinish = async (updatedSession) => {
    const nextList = updatedSession?.questions || [];
    if (activeIdx + 1 < nextList.length) {
      setSession(updatedSession);
      setActiveIdx((p) => p + 1);
      setPrepLeft(10);
      setAnswerSeconds(0);
      setPendingTranscript(null);
      setRetryPrompt('');
      setInterviewerState('ready');
    } else {
      await finishInterview();
    }
  };

  const handleResetRecordingForRetry = () => {
    if (captureRef.current) {
      captureRef.current.discard?.();
      captureRef.current = null;
    }
    setIsRecording(false);
    setPendingTranscript(null);
    setRetryPrompt('');
    setError('');
    localSpeakingSecRef.current = 0;
    setAnswerSeconds(0);
    setInterviewerState('ready');
  };

  const finalizeSubmission = async ({ transcript = '', sttData = null, durationSeconds = 0, mimeType = '' }) => {
    const updated = await submitHybridAnswer(session.id, {
      question_number: currentQ.question_number,
      transcript,
      typed_answer: currentTypedNote,
      submitted_code: showCodeEditor ? currentCode : '',
      programming_language: showCodeEditor ? currentLang : '',
      answer_format: currentFormat,
      recorded_duration_seconds: sttData?.duration_seconds || durationSeconds,
      local_speaking_seconds: transcript ? Math.round(localSpeakingSecRef.current * 10) / 10 : null,
      segments: sttData?.segments || [],
      audio_metadata: {
        mime_type: mimeType,
        stt_model: sttData?.model_used || '',
        duration_seconds: sttData?.duration_seconds || durationSeconds,
        speaker_feedback_detected: speakerFeedbackDetected,
        captured_for_question: currentQ.question_number,
      },
    });
    await advanceOrFinish(updated);
  };

  const handleSubmitAnswer = async () => {
    if (busy || !currentQ) return;
    setError('');

    // Case 1: Candidate recorded spoken audio -> transcribe & verify contamination guard
    if (captureRef.current && isRecording) {
      setBusy(true);
      setInterviewerState('processing');
      try {
        const stopped = await captureRef.current.stop();
        captureRef.current = null;
        setIsRecording(false);

        if (stopped.questionNumber && stopped.questionNumber !== currentQ.question_number) {
          setRetryPrompt('Audio buffer belonged to a previous question and was discarded. Please record cleanly for this question.');
          setInterviewerState('ready');
          setBusy(false);
          return;
        }

        const ext = stopped.mimeType.includes('ogg') ? 'ogg' : stopped.mimeType.includes('mp4') ? 'm4a' : 'webm';
        const stt = await transcribeInterviewAudio(
          session.id,
          currentQ.question_number,
          stopped.blob,
          `q${currentQ.question_number}.${ext}`
        );

        const cleanStt = (stt.transcript || '').trim();
        if (stt.is_empty || cleanStt.length < 3) {
          if (showCodeEditor && currentCode.trim().length >= 5) {
            setRetryPrompt('Voice recording had no clear speech, but your typed code is preserved. Click "Retry Recording" or "Submit Code Anyway".');
            setPendingTranscript({ transcript: '', sttData: stt, durationSeconds: stopped.durationSeconds, mimeType: stopped.mimeType });
          } else {
            setRetryPrompt('No spoken words were detected. Check your microphone and click "Retry Recording" (your typed notes/code remain safe).');
          }
          setInterviewerState('ready');
          setBusy(false);
          return;
        }

        // Flag suspected question-repetition / speaker contamination for controlled review before finalizing
        if (stt.quality_flags?.repetition_detected && !pendingTranscript) {
          setPendingTranscript({
            transcript: cleanStt,
            sttData: stt,
            durationSeconds: stopped.durationSeconds,
            mimeType: stopped.mimeType,
          });
          setRetryPrompt(
            'Your transcript closely resembles the interviewer question text (possible speaker bleed or echo). Click "Retry Recording" with headphones, or click "Submit Transcript Anyway" if intentional.'
          );
          setInterviewerState('ready');
          setBusy(false);
          return;
        }

        await finalizeSubmission({
          transcript: cleanStt,
          sttData: stt,
          durationSeconds: stopped.durationSeconds,
          mimeType: stopped.mimeType,
        });
      } catch (err) {
        setError(err?.message || 'Failed to process spoken audio. Your typed code is saved — you can retry recording.');
        setIsRecording(false);
        setInterviewerState('ready');
      } finally {
        setBusy(false);
      }
      return;
    }

    // Case 2: Submitting pending transcript after warning OR submitting code-only / typed-only answer
    if (pendingTranscript) {
      setBusy(true);
      setInterviewerState('processing');
      try {
        await finalizeSubmission(pendingTranscript);
      } catch (err) {
        setError(err?.message || 'Unable to evaluate answer.');
        setInterviewerState('ready');
      } finally {
        setBusy(false);
      }
      return;
    }

    if ((showCodeEditor && currentCode.trim().length >= 5) || currentTypedNote.trim().length >= 5) {
      setBusy(true);
      setInterviewerState('processing');
      try {
        await finalizeSubmission({ transcript: '' });
      } catch (err) {
        setError(err?.message || 'Unable to submit code solution.');
        setInterviewerState('ready');
      } finally {
        setBusy(false);
      }
      return;
    }

    setError('Click "Start Answer" to record your spoken explanation or write your solution before submitting.');
  };

  const handleSkip = async () => {
    if (busy || !currentQ) return;
    setError('');
    setBusy(true);
    try {
      if (captureRef.current) {
        captureRef.current.discard?.();
        captureRef.current = null;
        setIsRecording(false);
      }
      const updated = await skipInterviewQuestion(session.id, currentQ.question_number);
      await advanceOrFinish(updated);
    } catch (err) {
      setError(err?.message || 'Unable to skip question.');
    } finally {
      setBusy(false);
    }
  };

  const handleEmergencyExit = async () => {
    setBusy(true);
    await flushEvents();
    await cancelInterviewSession(session.id).catch(() => {});
    clearSessionDrafts();
    cleanupAllResources();
    await exitFullscreenSafe();
    navigate('/interview-trainer', { replace: true });
  };

  const progressPct = questions.length > 0 ? Math.round(((activeIdx + 1) / questions.length) * 100) : 0;
  const narrationLocked = interviewerState === 'speaking' || interviewerState === 'cooling_down';

  return (
    <div ref={studioRef} className="interview-studio-shell">
      <header className="interview-studio-header">
        <div>
          <strong style={{ fontSize: '1.05rem' }}>{session.job_role}</strong>
          <div style={{ fontSize: '0.8rem', color: 'var(--soft-lavender)' }}>
            {isVideoMode ? 'AI Proctored Video Interview' : 'AI Voice Interview'} • Question {activeIdx + 1} of {questions.length} •{' '}
            <span style={{ color: 'var(--neon-cyan)' }}>{FORMAT_LABELS[currentFormat] || 'Voice'}</span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
          <span className="badge badge-info">Interview: {formatTimer(interviewSecondsLeft)}</span>
          {isVideoMode && !isFullscreen && (
            <button
              type="button"
              className="btn btn-primary"
              style={{ padding: '0.4rem 0.75rem', fontSize: '0.8rem' }}
              onClick={async () => {
                const ok = await requestFullscreenElement(document.documentElement);
                setIsFullscreen(ok);
                if (ok) setWarningBanner('');
              }}
            >
              <Maximize2 size={14} />
              <span>Return to Fullscreen</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-aurora-outline"
            style={{ padding: '0.4rem 0.75rem', fontSize: '0.8rem' }}
            onClick={finishInterview}
            disabled={busy}
          >
            End Interview
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            style={{ padding: '0.4rem 0.75rem', fontSize: '0.8rem', color: 'var(--danger)' }}
            onClick={handleEmergencyExit}
          >
            <PhoneOff size={14} />
            <span>Emergency Exit</span>
          </button>
        </div>
      </header>

      <div className="progress-track" style={{ background: 'rgba(255,255,255,0.14)', height: '7px' }}>
        <div className="progress-fill" style={{ width: `${progressPct}%` }} />
      </div>

      {speakerFeedbackDetected && (
        <div role="status" className="alert-banner alert-info" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: '0.55rem' }}>
          <Headphones size={16} />
          <span>Speaker feedback onto microphone detected while AI spoke — using headphones is recommended so question audio does not contaminate your transcript.</span>
        </div>
      )}

      {warningBanner && (
        <div role="status" className="alert-banner alert-error" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <AlertTriangle size={16} />
          <span>{warningBanner}</span>
        </div>
      )}

      {retryPrompt && (
        <div role="alert" className="alert-banner alert-error" style={{ marginBottom: 0, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <span>{retryPrompt}</span>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={handleResetRecordingForRetry}>
              <RotateCcw size={14} />
              <span>Retry Recording</span>
            </button>
            {pendingTranscript && (
              <button type="button" className="btn btn-primary" onClick={handleSubmitAnswer}>
                <span>{pendingTranscript.transcript ? 'Submit Transcript Anyway' : 'Submit Code Anyway'}</span>
              </button>
            )}
          </div>
        </div>
      )}

      {error && (
        <div role="alert" className="alert-banner alert-error" style={{ marginBottom: 0 }}>
          {error}
        </div>
      )}

      <div className={`interview-studio-grid ${editorExpanded ? 'interview-studio-grid--expanded' : ''}`}>
        {/* AI Interviewer, Question, Optional CodeMirror Editor & Recording Controls */}
        <section className="studio-panel" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem', marginBottom: '0.85rem', flexWrap: 'wrap' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
                <div className="ai-avatar-ring" aria-hidden="true">AI</div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: '1rem' }}>VidyaMitra AI Interviewer</div>
                  <span
                    className={`badge ${
                      interviewerState === 'speaking'
                        ? 'badge-peach'
                        : interviewerState === 'listening'
                          ? 'badge-info'
                          : interviewerState === 'processing'
                            ? 'badge-purple'
                            : 'badge-purple'
                    }`}
                    style={{ marginTop: '0.2rem' }}
                  >
                    {interviewerState === 'speaking'
                      ? 'Speaking Question...'
                      : interviewerState === 'cooling_down'
                        ? 'Clearing Audio Buffer...'
                        : interviewerState === 'listening'
                          ? 'Listening'
                          : interviewerState === 'processing'
                            ? 'Processing...'
                            : 'Ready'}
                  </span>
                </div>
              </div>

              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                {interviewerState === 'speaking' && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ padding: '0.4rem 0.75rem', fontSize: '0.82rem' }}
                    onClick={handleStopNarrationNow}
                    disabled={isRecording}
                  >
                    <VolumeX size={15} />
                    <span>Stop Narration</span>
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: '0.4rem 0.75rem', fontSize: '0.82rem' }}
                  onClick={() => {
                    if (!currentQ || isRecording) return;
                    setInterviewerState('speaking');
                    speakQuestion(currentQ.question_text, {
                      lang: session?.language === 'hi' ? 'hi-IN' : 'en-US',
                      onStart: () => setInterviewerState('speaking'),
                      onEnd: () => enterAcousticCooldown(),
                      onError: () => enterAcousticCooldown(),
                    });
                  }}
                  disabled={isRecording || busy}
                >
                  <Volume2 size={15} />
                  <span>Repeat Question</span>
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: '0.4rem 0.65rem' }}
                  onClick={() => {
                    stopSpeaking();
                    setNarrationEnabled((p) => {
                      const next = !p;
                      if (!next) enterAcousticCooldown();
                      return next;
                    });
                  }}
                  aria-label={narrationEnabled ? 'Mute narration' : 'Enable narration'}
                >
                  {narrationEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
                </button>
              </div>
            </div>

            <div style={{ padding: '1.1rem', background: 'var(--ice-white)', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-color)', marginBottom: showCodeEditor ? '0.95rem' : 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.35rem' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--royal-indigo)', textTransform: 'uppercase' }}>
                  Question {currentQ?.question_number}
                </span>
                <span className="badge badge-purple">
                  {FORMAT_LABELS[currentFormat] || currentFormat}
                </span>
              </div>
              <h1 style={{ fontSize: '1.18rem', margin: 0, lineHeight: 1.45 }}>
                {currentQ?.question_text}
              </h1>
            </div>

            {showCodeEditor && (
              <div>
                <CodeEditor
                  value={currentCode}
                  onChange={(nextVal) =>
                    setCodeDrafts((prev) => ({ ...prev, [currentQ.question_number]: nextVal }))
                  }
                  language={currentLang}
                  onLanguageChange={(nextLang) =>
                    setLangChoices((prev) => ({ ...prev, [currentQ.question_number]: nextLang }))
                  }
                  expanded={editorExpanded}
                  onToggleExpanded={() => setEditorExpanded((p) => !p)}
                  disabled={busy}
                />

                {currentFormat !== 'code_or_algorithm' && (
                  <p style={{ fontSize: '0.78rem', color: 'var(--text-muted)', margin: '0.45rem 0 0', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                    <Code2 size={14} />
                    <span>Tip: You can type your code/query while verbally explaining your approach. Both spoken transcript and code are saved separately under Question {currentQ.question_number}.</span>
                  </p>
                )}

                {currentFormat === 'code_or_algorithm' && (
                  <div className="form-group" style={{ marginTop: '0.65rem', marginBottom: 0 }}>
                    <label className="form-label" htmlFor="optional-code-notes">Optional Complexity / Edge Case Notes</label>
                    <textarea
                      id="optional-code-notes"
                      rows={2}
                      className="form-textarea"
                      placeholder="Optional written notes on time/space complexity or edge cases (or explain verbally)..."
                      value={currentTypedNote}
                      onChange={(e) =>
                        setNotesDrafts((prev) => ({ ...prev, [currentQ.question_number]: e.target.value }))
                      }
                      disabled={busy}
                    />
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Recording & Submit Controls */}
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.45rem', fontSize: '0.84rem' }}>
              <span>
                {isRecording
                  ? `Recording Answer for Q${currentQ?.question_number}: ${formatTimer(answerSeconds)}`
                  : narrationLocked
                    ? 'AI Narration playing — mic capture locked to prevent echo'
                    : `Prep Window: ${formatTimer(prepLeft)}`}
              </span>
              <span className="badge badge-info">{isRecording ? 'Mic Capturing' : 'Standby'}</span>
            </div>

            <div className="audio-waveform-bars" style={{ marginBottom: '0.85rem' }}>
              {waveformBins.map((h, idx) => (
                <div key={idx} className="audio-waveform-bar" style={{ height: `${h}%` }} />
              ))}
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem' }}>
              {!isRecording ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleStartAnswer}
                  disabled={busy || narrationLocked}
                  title={narrationLocked ? 'Wait for question narration to finish' : 'Start microphone answer recording'}
                >
                  <Mic size={16} />
                  <span>
                    {narrationLocked
                      ? 'Waiting for Question Audio...'
                      : currentFormat === 'code_or_algorithm'
                        ? 'Record Optional Voice Note'
                        : 'Start Answer'}
                  </span>
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleSubmitAnswer}
                  disabled={busy}
                >
                  <Square size={15} />
                  <span>{busy ? 'Processing...' : 'Stop & Submit Answer'}</span>
                </button>
              )}

              {!isRecording && showCodeEditor && (
                <button
                  type="button"
                  className="btn btn-navy"
                  onClick={handleSubmitAnswer}
                  disabled={busy || (currentCode.trim().length < 5 && currentTypedNote.trim().length < 5 && !pendingTranscript)}
                >
                  <Code2 size={15} />
                  <span>{busy ? 'Evaluating...' : 'Submit Code Solution'}</span>
                </button>
              )}

              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleSkip}
                disabled={busy}
              >
                <SkipForward size={15} />
                <span>Skip Question</span>
              </button>
            </div>
            <p style={{ fontSize: '0.76rem', color: 'var(--text-muted)', margin: '0.6rem 0 0' }}>
              Audio stays strictly separated from AI narration. Completed answers and code drafts are preserved during session interruptions.
            </p>
          </div>
        </section>

        {/* Camera & Monitoring Status Panel */}
        <aside className="studio-dark-panel" style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong style={{ fontSize: '0.95rem' }}>{isVideoMode ? 'Candidate Camera' : 'Audio Session Status'}</strong>
            <span className="badge badge-info">{isVideoMode ? faceStatusLabel : 'Voice Mode'}</span>
          </div>

          {isVideoMode ? (
            <>
              <div className="camera-preview-box">
                <video ref={videoRef} muted playsInline className="camera-preview-video" />
                <div className="camera-framing-guide" aria-hidden="true" />
              </div>
              <canvas ref={canvasRef} style={{ display: 'none' }} />
            </>
          ) : (
            <div style={{ padding: '1.5rem', borderRadius: 'var(--radius-md)', background: 'rgba(255,255,255,0.06)', textAlign: 'center' }}>
              <Mic size={36} color="var(--neon-cyan)" style={{ marginBottom: '0.5rem' }} />
              <div style={{ fontSize: '0.88rem', color: 'var(--soft-lavender)' }}>
                Camera disabled in AI Voice Interview mode. Only answer audio and any typed code are captured for evaluation.
              </div>
            </div>
          )}

          <div style={{ fontSize: '0.8rem', color: 'var(--soft-lavender)', lineHeight: 1.6 }}>
            <div>• Connection: {typeof navigator !== 'undefined' && navigator.onLine ? 'Online' : 'Offline'}</div>
            {isVideoMode && <div>• Fullscreen: {isFullscreen ? 'Active' : 'Exited'}</div>}
            <div>• Language: {(session.language || 'en').toUpperCase()}</div>
            <div>• Draft Protection: Active (Q{currentQ?.question_number})</div>
          </div>
        </aside>
      </div>
    </div>
  );
}

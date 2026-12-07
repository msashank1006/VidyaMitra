import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Loader2,
  Mic,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import {
  beginInterviewSession,
  getInterviewCapabilities,
  submitInterviewConsent,
  submitSystemCheck,
} from '../services/api';
import {
  evaluateFacePosition,
  evaluateFrameQuality,
  initLocalFaceDetector,
} from '../services/faceMonitor';
import {
  createAudioAnalyzer,
  isFullscreenSupported,
  isMediaRecordingSupported,
  listMediaDevices,
  requestFullscreenElement,
  requestMediaStream,
  stopMediaStream,
} from '../services/mediaRecorder';

const ROOM_CHECK_STEPS = [
  { id: 1, title: 'Front Workspace', instruction: 'Hold your camera steady showing the area directly in front of you.' },
  { id: 2, title: 'Left Side', instruction: 'Slowly pan or angle your camera to show the left side of your workspace.' },
  { id: 3, title: 'Right Side', instruction: 'Slowly pan or angle your camera to show the right side of your workspace.' },
  { id: 4, title: 'Desk Area', instruction: 'Tilt briefly to show your immediate desk surface and keyboard area.' },
  { id: 5, title: 'Surrounding Area', instruction: 'Show the general surrounding area where reasonably possible.' },
  { id: 6, title: 'Return to Interview Position', instruction: 'Return the camera to face you centered inside the framing guide.' },
];

const STATUS_BADGE = {
  pending: { label: 'Pending', cls: 'badge-info', Icon: Loader2 },
  checking: { label: 'Checking...', cls: 'badge-purple', Icon: Loader2 },
  passed: { label: 'Passed', cls: 'badge-info', Icon: CheckCircle2 },
  warning: { label: 'Warning', cls: 'badge-peach', Icon: AlertTriangle },
  failed: { label: 'Failed', cls: 'badge-peach', Icon: XCircle },
};

export default function InterviewPreCheckPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const session = location.state?.session || null;
  const isVideoMode = session?.interview_mode === 'proctored_video';

  const [step, setStep] = useState(1);
  const [consent, setConsent] = useState({
    microphone_audio_consented: false,
    external_transcription_consented: false,
    camera_monitoring_consented: false,
    browser_monitoring_consented: false,
  });

  const [checks, setChecks] = useState({
    browser: { state: 'pending', detail: 'Not checked yet.' },
    secureContext: { state: 'pending', detail: 'Not checked yet.' },
    network: { state: 'pending', detail: 'Not checked yet.' },
    fullscreen: { state: 'pending', detail: 'Not checked yet.' },
    mediaRecorder: { state: 'pending', detail: 'Not checked yet.' },
    sttConfig: { state: 'pending', detail: 'Not checked yet.' },
    microphone: { state: 'pending', detail: 'Awaiting permission check.' },
    camera: { state: isVideoMode ? 'pending' : 'passed', detail: isVideoMode ? 'Awaiting permission check.' : 'Not required in voice mode.' },
    faceModel: { state: isVideoMode ? 'pending' : 'passed', detail: isVideoMode ? 'Awaiting model load.' : 'Not required in voice mode.' },
  });

  const [devices, setDevices] = useState({ videoInputs: [], audioInputs: [] });
  const [selectedVideoId, setSelectedVideoId] = useState('');
  const [selectedAudioId, setSelectedAudioId] = useState('');
  const [micLevel, setMicLevel] = useState(0);
  const [waveformBins, setWaveformBins] = useState(() => new Array(18).fill(8));
  const [noiseLabel, setNoiseLabel] = useState('Quiet');
  const [frameStatus, setFrameStatus] = useState({
    resolution: '—',
    lightingStatus: 'unknown',
    blurStatus: 'unknown',
    faceStatus: 'waiting',
    faceMessage: 'Start readiness check to inspect camera framing.',
  });

  const [roomStepIdx, setRoomStepIdx] = useState(0);
  const [roomCheckStatus, setRoomCheckStatus] = useState('not_started');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const analyzerRef = useRef(null);
  const detectorRef = useRef(null);
  const pollTimerRef = useRef(null);

  const cleanupMedia = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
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

  useEffect(() => () => cleanupMedia(), [cleanupMedia]);

  if (!session) {
    return (
      <div>
        <PageHeader
          title="Interview System Readiness"
          subtitle="Select a Voice or Proctored Video interview from Interview Trainer first."
          action={<Link to="/interview-trainer" className="btn btn-primary">Go to Interview Trainer</Link>}
        />
        <div className="card">No active setup session found.</div>
      </div>
    );
  }

  const consentComplete = isVideoMode
    ? consent.microphone_audio_consented &&
      consent.external_transcription_consented &&
      consent.camera_monitoring_consented &&
      consent.browser_monitoring_consented
    : consent.microphone_audio_consented && consent.external_transcription_consented;

  const handleConsentContinue = async (e) => {
    e.preventDefault();
    if (!consentComplete || busy) return;
    setError('');
    setBusy(true);
    try {
      await submitInterviewConsent(session.id, { ...consent, consent_version: 'v1' });
      setStep(2);
    } catch (err) {
      setError(err.message || 'Unable to save consent.');
    } finally {
      setBusy(false);
    }
  };

  const runSystemChecks = async (overrideVideoId = selectedVideoId, overrideAudioId = selectedAudioId) => {
    setError('');
    cleanupMedia();

    const updateCheck = (key, state, detail) => {
      setChecks((prev) => ({ ...prev, [key]: { state, detail } }));
    };

    updateCheck('browser', 'checking', 'Checking browser APIs...');
    updateCheck('secureContext', 'checking', 'Checking HTTPS/localhost...');
    updateCheck('network', 'checking', 'Checking connectivity...');
    updateCheck('fullscreen', 'checking', 'Checking Fullscreen API...');
    updateCheck('mediaRecorder', 'checking', 'Checking MediaRecorder...');
    updateCheck('sttConfig', 'checking', 'Checking backend transcription service...');
    updateCheck('microphone', 'checking', 'Requesting microphone permission...');
    if (isVideoMode) {
      updateCheck('camera', 'checking', 'Requesting camera permission...');
      updateCheck('faceModel', 'checking', 'Loading local MediaPipe face model...');
    }

    const isSecure = typeof window !== 'undefined' && (window.isSecureContext || window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1');
    updateCheck('secureContext', isSecure ? 'passed' : 'failed', isSecure ? 'Secure context verified.' : 'HTTPS or localhost is required for media capture.');

    const hasMedia = isMediaRecordingSupported();
    updateCheck('browser', hasMedia ? 'passed' : 'failed', hasMedia ? 'Compatible browser media APIs detected.' : 'Browser lacks MediaDevices or MediaRecorder support.');
    updateCheck('mediaRecorder', hasMedia ? 'passed' : 'failed', hasMedia ? 'Audio capture supported.' : 'MediaRecorder unavailable.');

    const hasFs = isFullscreenSupported();
    updateCheck(
      'fullscreen',
      hasFs ? 'passed' : isVideoMode ? 'warning' : 'passed',
      hasFs ? 'Fullscreen API available.' : 'Fullscreen API restricted on this device/browser.'
    );

    const online = typeof navigator !== 'undefined' ? navigator.onLine : true;
    updateCheck('network', online ? 'passed' : 'failed', online ? 'Online and reachable.' : 'Browser reports offline status.');

    try {
      const caps = await getInterviewCapabilities();
      updateCheck(
        'sttConfig',
        caps.stt_configured ? 'passed' : 'failed',
        caps.stt_configured
          ? `Ready (${caps.stt_model}, max ${caps.max_audio_mb} MB/answer)`
          : 'GroqCloud transcription key is not configured on backend.'
      );
    } catch {
      updateCheck('sttConfig', 'failed', 'Unable to verify backend transcription service.');
    }

    try {
      const stream = await requestMediaStream({
        video: isVideoMode,
        audio: true,
        videoDeviceId: overrideVideoId,
        audioDeviceId: overrideAudioId,
      });
      streamRef.current = stream;

      const audioTracks = stream.getAudioTracks();
      updateCheck(
        'microphone',
        audioTracks.length > 0 ? 'passed' : 'failed',
        audioTracks.length > 0 ? `Active: ${audioTracks[0].label || 'Default Microphone'}` : 'No microphone track detected.'
      );

      if (isVideoMode) {
        const videoTracks = stream.getVideoTracks();
        if (videoTracks.length > 0) {
          const settings = videoTracks[0].getSettings?.() || {};
          updateCheck('camera', 'passed', `Active: ${videoTracks[0].label || 'Default Camera'}`);
          setFrameStatus((prev) => ({
            ...prev,
            resolution: settings.width && settings.height ? `${settings.width}x${settings.height}` : '640x480',
          }));
          if (videoRef.current) {
            videoRef.current.srcObject = stream;
            await videoRef.current.play().catch(() => {});
          }
        } else {
          updateCheck('camera', 'failed', 'No camera video track available.');
        }
      }

      const enumerated = await listMediaDevices();
      setDevices(enumerated);

      const analyzer = createAudioAnalyzer(stream);
      analyzerRef.current = analyzer;

      let detector = null;
      if (isVideoMode) {
        try {
          detector = await initLocalFaceDetector();
          detectorRef.current = detector;
          updateCheck('faceModel', 'passed', 'MediaPipe FaceDetector loaded locally (browser WASM).');
        } catch {
          updateCheck('faceModel', 'warning', 'MediaPipe CDN unavailable; falling back to local brightness/clarity check.');
        }
      }

      pollTimerRef.current = setInterval(() => {
        if (analyzerRef.current) {
          const lvl = analyzerRef.current.getLevel();
          setMicLevel(lvl);
          setWaveformBins(analyzerRef.current.getWaveformBins(18));
          setNoiseLabel(lvl > 45 ? 'High input / noisy' : lvl > 12 ? 'Voice active' : 'Quiet');
        }
        if (isVideoMode && videoRef.current && canvasRef.current) {
          const q = evaluateFrameQuality(videoRef.current, canvasRef.current);
          if (q.ready) {
            let faceRes = { status: 'ready', message: 'Camera lighting and clarity checked.' };
            if (detectorRef.current) {
              try {
                const res = detectorRef.current.detectForVideo(videoRef.current, performance.now());
                faceRes = evaluateFacePosition(
                  res?.detections || [],
                  videoRef.current.videoWidth || 640,
                  videoRef.current.videoHeight || 480
                );
              } catch {
                // Keep lighting check active
              }
            }
            setFrameStatus((prev) => ({
              ...prev,
              lightingStatus: q.lightingStatus,
              blurStatus: q.blurStatus,
              faceStatus: faceRes.status,
              faceMessage: faceRes.message,
            }));
          }
        }
      }, 400);
    } catch (err) {
      const msg = err?.message || 'Permission denied or device unavailable.';
      updateCheck('microphone', 'failed', `${msg} Check browser site permissions.`);
      if (isVideoMode) {
        updateCheck('camera', 'failed', `${msg} Ensure no other app is locking the camera.`);
        updateCheck('faceModel', 'warning', 'Skipped because camera stream is unavailable.');
      }
    }
  };

  const mandatoryKeys = isVideoMode
    ? ['browser', 'secureContext', 'network', 'mediaRecorder', 'sttConfig', 'microphone', 'camera']
    : ['browser', 'secureContext', 'network', 'mediaRecorder', 'sttConfig', 'microphone'];

  const mandatoryPassed = mandatoryKeys.every((k) => checks[k]?.state === 'passed');

  const handleProceedToInterview = async () => {
    if (!mandatoryPassed || busy) return;
    setError('');
    setBusy(true);
    try {
      const finalRoomStatus = isVideoMode
        ? roomCheckStatus === 'not_started'
          ? 'partially_completed'
          : roomCheckStatus
        : 'unavailable';

      await submitSystemCheck(session.id, {
        checks,
        room_check_status: finalRoomStatus,
        mandatory_passed: true,
      });

      if (isVideoMode) {
        await requestFullscreenElement(document.documentElement);
      }
      const startedSession = await beginInterviewSession(session.id);
      cleanupMedia();
      navigate('/live-interview', {
        state: {
          session: startedSession,
          videoDeviceId: selectedVideoId,
          audioDeviceId: selectedAudioId,
        },
      });
    } catch (err) {
      setError(err.message || 'Unable to start live interview.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <AuroraPageHeader
        title={isVideoMode ? 'Proctored Video Interview Setup' : 'AI Voice Interview Setup'}
        subtitle={`${session.job_role} • ${session.num_questions || session.questions?.length || 3} questions • ${session.duration_minutes || 15} min`}
        badge={`Step ${step} of 2`}
        theme="navy"
        illustration="shield"
        action={<Link to="/interview-trainer" className="btn btn-aurora-outline">Back to Mode Selection</Link>}
      />

      {error && (
        <div role="alert" className="card alert-banner alert-error">
          {error}
        </div>
      )}

      {step === 1 && (
        <form onSubmit={handleConsentContinue} className="card card-pastel-sky">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.65rem' }}>
            <ShieldCheck size={22} color="var(--electric-purple-deep)" />
            <h2 className="card-title" style={{ margin: 0 }}>Interview Instructions &amp; Explicit Consent</h2>
          </div>

          <div className="grid-2" style={{ marginBottom: '1rem' }}>
            <div className="card card-pastel-ice">
              <h3 style={{ fontSize: '0.96rem', marginBottom: '0.45rem' }}>What Is Monitored &amp; Processed</h3>
              <ul style={{ margin: 0, paddingLeft: '1.15rem', fontSize: '0.86rem', color: 'var(--text-secondary)', lineHeight: 1.65 }}>
                <li>Spoken answer audio is sent to GroqCloud Whisper for speech-to-text transcription, then temporary audio files are deleted.</li>
                {isVideoMode && (
                  <>
                    <li>Camera frames are analyzed locally in your browser (MediaPipe) for face centering and lighting; raw video is never stored or sent off-device.</li>
                    <li>Fullscreen mode, tab switches, focus loss, and media track interruptions are recorded as informational session observations.</li>
                    <li>Guided 360° workspace check asks you to pan your camera without permanently saving room images.</li>
                  </>
                )}
              </ul>
            </div>
            <div className="card card-pastel-lavender">
              <h3 style={{ fontSize: '0.96rem', marginBottom: '0.45rem' }}>Student Rights &amp; Limitations</h3>
              <ul style={{ margin: 0, paddingLeft: '1.15rem', fontSize: '0.86rem', color: 'var(--text-secondary)', lineHeight: 1.65 }}>
                <li>This is an educational interview simulator — browser monitoring cannot detect external devices or OS shortcuts.</li>
                <li>Monitoring observations never reduce your technical or communication score.</li>
                <li>You may stop the interview at any time via End Interview / Emergency Exit, or delete any interview record from Past Sessions.</li>
                <li>Cannot use camera/microphone/fullscreen? <Link to="/interview-trainer" className="md-link">Switch to Text Interview</Link>.</li>
              </ul>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem', marginBottom: '1.25rem', fontSize: '0.9rem' }}>
            <label style={{ display: 'flex', alignItems: 'flex-start', gap: '0.55rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={consent.microphone_audio_consented}
                onChange={(e) => setConsent((p) => ({ ...p, microphone_audio_consented: e.target.checked }))}
              />
              <span>I consent to microphone recording for my spoken interview answers.</span>
            </label>
            <label style={{ display: 'flex', alignItems: 'flex-start', gap: '0.55rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={consent.external_transcription_consented}
                onChange={(e) => setConsent((p) => ({ ...p, external_transcription_consented: e.target.checked }))}
              />
              <span>I consent to sending my answer audio to GroqCloud for speech-to-text transcription.</span>
            </label>
            {isVideoMode && (
              <>
                <label style={{ display: 'flex', alignItems: 'flex-start', gap: '0.55rem', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={consent.camera_monitoring_consented}
                    onChange={(e) => setConsent((p) => ({ ...p, camera_monitoring_consented: e.target.checked }))}
                  />
                  <span>I consent to local browser camera positioning and guided room check (no raw video saved).</span>
                </label>
                <label style={{ display: 'flex', alignItems: 'flex-start', gap: '0.55rem', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={consent.browser_monitoring_consented}
                    onChange={(e) => setConsent((p) => ({ ...p, browser_monitoring_consented: e.target.checked }))}
                  />
                  <span>I consent to fullscreen and browser focus/tab-switch observation logging during the session.</span>
                </label>
              </>
            )}
          </div>

          <button type="submit" className="btn btn-primary" disabled={!consentComplete || busy}>
            {busy ? 'Saving Consent...' : 'Accept & Run System Readiness Check'}
          </button>
        </form>
      )}

      {step >= 2 && (
        <div className="grid-2">
          <div className="card card-pastel-lavender">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem' }}>
              <h2 className="card-title" style={{ margin: 0 }}>System Readiness Checks</h2>
              <button type="button" className="btn btn-secondary" onClick={() => runSystemChecks()}>
                <RefreshCw size={15} />
                <span>Run / Retry Checks</span>
              </button>
            </div>

            <div className="system-check-list" style={{ marginBottom: '1rem' }}>
              {Object.entries(checks).map(([key, item]) => {
                const cfg = STATUS_BADGE[item.state] || STATUS_BADGE.pending;
                const Icon = cfg.Icon;
                return (
                  <div key={key} className="system-check-row">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: '0.88rem', textTransform: 'capitalize' }}>
                        {key.replace(/([A-Z])/g, ' $1')}
                      </div>
                      <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{item.detail}</div>
                    </div>
                    <span className={`badge ${cfg.cls}`}>
                      <Icon size={13} />
                      <span>{cfg.label}</span>
                    </span>
                  </div>
                );
              })}
            </div>

            {(devices.audioInputs.length > 0 || devices.videoInputs.length > 0) && (
              <div className="grid-2" style={{ marginBottom: '1rem' }}>
                {devices.audioInputs.length > 0 && (
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label" htmlFor="sel-mic">Microphone Device</label>
                    <select
                      id="sel-mic"
                      className="form-select"
                      value={selectedAudioId}
                      onChange={(e) => {
                        setSelectedAudioId(e.target.value);
                        runSystemChecks(selectedVideoId, e.target.value);
                      }}
                    >
                      <option value="">Default Microphone</option>
                      {devices.audioInputs.map((d, i) => (
                        <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Microphone ${i + 1}`}</option>
                      ))}
                    </select>
                  </div>
                )}
                {isVideoMode && devices.videoInputs.length > 0 && (
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label className="form-label" htmlFor="sel-cam">Camera Device</label>
                    <select
                      id="sel-cam"
                      className="form-select"
                      value={selectedVideoId}
                      onChange={(e) => {
                        setSelectedVideoId(e.target.value);
                        runSystemChecks(e.target.value, selectedAudioId);
                      }}
                    >
                      <option value="">Default Camera</option>
                      {devices.videoInputs.map((d, i) => (
                        <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            )}

            <button
              type="button"
              className="btn btn-primary"
              style={{ width: '100%' }}
              disabled={!mandatoryPassed || busy}
              onClick={handleProceedToInterview}
            >
              {busy
                ? 'Starting Interview...'
                : mandatoryPassed
                  ? 'Start Interview'
                  : 'Complete Mandatory Checks to Start'}
            </button>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.15rem' }}>
            {/* Microphone Waveform Test */}
            <div className="card card-pastel-mint">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                <h2 className="card-title" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                  <Mic size={18} color="var(--electric-purple-deep)" />
                  <span>Microphone &amp; Noise Test</span>
                </h2>
                <span className="badge badge-purple">{noiseLabel} ({micLevel}%)</span>
              </div>
              <div className="audio-waveform-bars" aria-label="Live microphone waveform">
                {waveformBins.map((h, i) => (
                  <div key={i} className="audio-waveform-bar" style={{ height: `${h}%` }} />
                ))}
              </div>
            </div>

            {/* Camera Preview & Guided 360 Environment Check */}
            {isVideoMode && (
              <div className="card card-pastel-sky">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.65rem' }}>
                  <h2 className="card-title" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                    <Camera size={18} color="var(--electric-purple-deep)" />
                    <span>Camera Positioning &amp; 360° Room Check</span>
                  </h2>
                  <span className="badge badge-info">{frameStatus.resolution}</span>
                </div>

                <div className="camera-preview-box" style={{ marginBottom: '0.75rem' }}>
                  <video ref={videoRef} muted playsInline className="camera-preview-video" />
                  <div className="camera-framing-guide" aria-hidden="true" />
                </div>
                <canvas ref={canvasRef} style={{ display: 'none' }} />

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.85rem' }}>
                  <span className="badge badge-purple">Lighting: {frameStatus.lightingStatus}</span>
                  <span className="badge badge-info">Clarity: {frameStatus.blurStatus}</span>
                  <span className="badge badge-peach">{frameStatus.faceMessage}</span>
                </div>

                <div className="alert-banner alert-info" style={{ marginBottom: '0.75rem' }}>
                  <strong>Guided Room Check ({roomStepIdx + 1}/{ROOM_CHECK_STEPS.length}):</strong>{' '}
                  {ROOM_CHECK_STEPS[roomStepIdx].title} — {ROOM_CHECK_STEPS[roomStepIdx].instruction}
                  <div style={{ fontSize: '0.76rem', marginTop: '0.3rem', opacity: 0.9 }}>
                    No room images or videos are saved. Browser checks cannot independently verify external objects outside camera view.
                  </div>
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                  {roomStepIdx < ROOM_CHECK_STEPS.length - 1 ? (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => {
                        setRoomStepIdx((p) => p + 1);
                        setRoomCheckStatus('partially_completed');
                      }}
                    >
                      Mark Step Done &amp; Next
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => setRoomCheckStatus('completed')}
                    >
                      Confirm Guided Room Check Complete
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      setRoomStepIdx(0);
                      setRoomCheckStatus('not_started');
                    }}
                  >
                    Retry Room Check
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setRoomCheckStatus('partially_completed')}
                  >
                    Fixed Webcam Alternative
                  </button>
                </div>
                {roomCheckStatus !== 'not_started' && (
                  <p style={{ fontSize: '0.8rem', color: 'var(--success)', fontWeight: 600, margin: '0.5rem 0 0' }}>
                    Room check recorded as: {roomCheckStatus.replaceAll('_', ' ')}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

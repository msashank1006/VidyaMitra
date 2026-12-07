const PREFERRED_AUDIO_MIMES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
];

export function isMediaRecordingSupported() {
  return (
    typeof window !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof window.MediaRecorder !== 'undefined'
  );
}

export function isFullscreenSupported() {
  if (typeof document === 'undefined') return false;
  const el = document.documentElement;
  return Boolean(
    el.requestFullscreen || el.webkitRequestFullscreen || document.fullscreenEnabled
  );
}

export async function requestFullscreenElement(el = document.documentElement) {
  if (!el) return false;
  try {
    if (el.requestFullscreen) {
      await el.requestFullscreen();
      return true;
    }
    if (el.webkitRequestFullscreen) {
      await el.webkitRequestFullscreen();
      return true;
    }
  } catch {
    return false;
  }
  return false;
}

export async function exitFullscreenSafe() {
  try {
    if (document.fullscreenElement && document.exitFullscreen) {
      await document.exitFullscreen();
    }
  } catch {
    // Ignore if already exited
  }
}

export async function listMediaDevices() {
  if (!navigator.mediaDevices?.enumerateDevices) {
    return { videoInputs: [], audioInputs: [] };
  }
  const devices = await navigator.mediaDevices.enumerateDevices();
  return {
    videoInputs: devices.filter((d) => d.kind === 'videoinput'),
    audioInputs: devices.filter((d) => d.kind === 'audioinput'),
  };
}

export async function requestMediaStream({
  video = false,
  audio = true,
  videoDeviceId = '',
  audioDeviceId = '',
} = {}) {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Camera and microphone access is not supported in this browser.');
  }
  const constraints = {
    audio: audio
      ? audioDeviceId
        ? {
            deviceId: { exact: audioDeviceId },
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          }
        : {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          }
      : false,
    video: video
      ? videoDeviceId
        ? { deviceId: { exact: videoDeviceId }, width: { ideal: 640 }, height: { ideal: 480 } }
        : { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' }
      : false,
  };
  return navigator.mediaDevices.getUserMedia(constraints);
}

export function stopMediaStream(stream) {
  if (!stream) return;
  try {
    stream.getTracks().forEach((track) => {
      try {
        track.stop();
      } catch {
        // Ignore track stop errors
      }
    });
  } catch {
    // Ignore
  }
}

export function createAudioAnalyzer(stream) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx || !stream || stream.getAudioTracks().length === 0) {
    return {
      getLevel: () => 0,
      getWaveformBins: () => new Array(20).fill(6),
      stop: () => {},
    };
  }

  const ctx = new AudioCtx();
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  source.connect(analyser);

  const dataArray = new Uint8Array(analyser.frequencyBinCount);

  return {
    getLevel() {
      analyser.getByteTimeDomainData(dataArray);
      let sumSquares = 0;
      for (let i = 0; i < dataArray.length; i += 1) {
        const normalized = (dataArray[i] - 128) / 128;
        sumSquares += normalized * normalized;
      }
      const rms = Math.sqrt(sumSquares / dataArray.length);
      return Math.min(100, Math.round(rms * 260));
    },
    getWaveformBins(count = 20) {
      analyser.getByteFrequencyData(dataArray);
      const step = Math.max(1, Math.floor(dataArray.length / count));
      const bins = [];
      for (let i = 0; i < count; i += 1) {
        const val = dataArray[i * step] || 0;
        bins.push(Math.max(8, Math.min(100, Math.round((val / 255) * 100))));
      }
      return bins;
    },
    stop() {
      try {
        source.disconnect();
      } catch {
        // Ignore
      }
      try {
        if (ctx.state !== 'closed') {
          ctx.close();
        }
      } catch {
        // Ignore
      }
    },
  };
}

export function selectSupportedAudioMime() {
  if (typeof window === 'undefined' || typeof window.MediaRecorder === 'undefined') {
    return '';
  }
  if (typeof window.MediaRecorder.isTypeSupported !== 'function') {
    return 'audio/webm';
  }
  for (const mime of PREFERRED_AUDIO_MIMES) {
    if (window.MediaRecorder.isTypeSupported(mime)) {
      return mime;
    }
  }
  return '';
}

export function createAudioCapture(stream, questionNumber = 1) {
  const audioTracks = stream ? stream.getAudioTracks() : [];
  if (audioTracks.length === 0) {
    throw new Error('No active microphone track available.');
  }
  // Audio-only stream so raw video is NEVER recorded or uploaded
  const audioOnlyStream = new MediaStream(audioTracks);
  const mimeType = selectSupportedAudioMime();
  const options = mimeType ? { mimeType } : undefined;
  const recorder = new MediaRecorder(audioOnlyStream, options);
  const chunks = [];
  const startedAt = Date.now();
  let discarded = false;

  recorder.ondataavailable = (event) => {
    if (!discarded && event.data && event.data.size > 0) {
      chunks.push(event.data);
    }
  };

  recorder.start(500);

  return {
    questionNumber,
    mimeType: recorder.mimeType || mimeType || 'audio/webm',
    discard() {
      discarded = true;
      chunks.length = 0;
      try {
        if (recorder.state !== 'inactive') {
          recorder.onstop = null;
          recorder.onerror = null;
          recorder.stop();
        }
      } catch {
        // Ignore cleanup stop errors
      }
    },
    stop() {
      return new Promise((resolve, reject) => {
        if (discarded) {
          resolve({ blob: new Blob([], { type: mimeType || 'audio/webm' }), durationSeconds: 0, mimeType: mimeType || 'audio/webm', discarded: true });
          return;
        }
        if (recorder.state === 'inactive') {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
          chunks.length = 0;
          resolve({
            blob,
            durationSeconds: Math.max(0.5, (Date.now() - startedAt) / 1000),
            mimeType: blob.type || 'audio/webm',
            questionNumber,
          });
          return;
        }
        recorder.onstop = () => {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
          chunks.length = 0;
          resolve({
            blob,
            durationSeconds: Math.max(0.5, (Date.now() - startedAt) / 1000),
            mimeType: blob.type || 'audio/webm',
            questionNumber,
          });
        };
        recorder.onerror = () => {
          chunks.length = 0;
          reject(new Error('Audio recording failed.'));
        };
        try {
          recorder.stop();
        } catch (err) {
          reject(err);
        }
      });
    },
  };
}

export function speakQuestion(text, { lang = 'en-US', onStart, onEnd, onError } = {}) {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    onEnd?.();
    return false;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang;
    utterance.rate = 1.0;
    utterance.onstart = () => onStart?.();
    utterance.onend = () => onEnd?.();
    utterance.onerror = () => onError?.();
    window.speechSynthesis.speak(utterance);
    return true;
  } catch {
    onEnd?.();
    return false;
  }
}

export function stopSpeaking() {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore
    }
  }
}

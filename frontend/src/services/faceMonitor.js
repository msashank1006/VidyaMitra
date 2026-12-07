const WASM_ROOT = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@latest/wasm';
const FACE_MODEL_URL =
  'https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite';

/**
 * Lazy-load MediaPipe FaceDetector only when video interview / system check runs.
 * Zero raw video frames leave the browser; zero facial biometrics or identities are stored.
 */
export async function initLocalFaceDetector() {
  const visionPkg = await import('@mediapipe/tasks-vision');
  const { FilesetResolver, FaceDetector } = visionPkg;
  const vision = await FilesetResolver.forVisionTasks(WASM_ROOT);
  const detector = await FaceDetector.createFromOptions(vision, {
    baseOptions: {
      modelAssetPath: FACE_MODEL_URL,
      delegate: 'GPU',
    },
    runningMode: 'VIDEO',
    minDetectionConfidence: 0.55,
  });
  return detector;
}

/**
 * Inspect canvas brightness & edge variance (sharpness) locally.
 */
export function evaluateFrameQuality(videoEl, canvasEl) {
  if (!videoEl || !canvasEl || videoEl.readyState < 2) {
    return { ready: false, brightness: 0, sharpness: 0, lightingStatus: 'unknown', blurStatus: 'unknown' };
  }
  const w = 160;
  const h = 120;
  canvasEl.width = w;
  canvasEl.height = h;
  const ctx = canvasEl.getContext('2d', { willReadFrequently: true });
  if (!ctx) {
    return { ready: false, brightness: 0, sharpness: 0, lightingStatus: 'unknown', blurStatus: 'unknown' };
  }
  ctx.drawImage(videoEl, 0, 0, w, h);
  const imgData = ctx.getImageData(0, 0, w, h).data;

  let lumSum = 0;
  let edgeSum = 0;
  let prevLum = 0;
  const totalPixels = w * h;

  for (let i = 0; i < imgData.length; i += 4) {
    const lum = 0.299 * imgData[i] + 0.587 * imgData[i + 1] + 0.114 * imgData[i + 2];
    lumSum += lum;
    if (i > 0) {
      edgeSum += Math.abs(lum - prevLum);
    }
    prevLum = lum;
  }

  const brightness = Math.round(lumSum / totalPixels);
  const sharpness = Math.round((edgeSum / totalPixels) * 10) / 10;

  let lightingStatus = 'good';
  if (brightness < 45) lightingStatus = 'too_dark';
  else if (brightness > 235) lightingStatus = 'overexposed';

  const blurStatus = sharpness < 2.2 ? 'blurry' : 'clear';

  return {
    ready: true,
    brightness,
    sharpness,
    lightingStatus,
    blurStatus,
  };
}

/**
 * Evaluate face count & framing position using MediaPipe detections.
 */
export function evaluateFacePosition(detections = [], videoWidth = 640, videoHeight = 480) {
  const count = detections.length;
  if (count === 0) {
    return {
      faceCount: 0,
      status: 'no_face',
      message: 'Your face is not clearly visible. Please center yourself in the frame.',
    };
  }
  if (count > 1) {
    return {
      faceCount: count,
      status: 'multiple_faces',
      message: 'Multiple faces detected in frame. Ensure you are in a quiet, solo workspace.',
    };
  }

  const box = detections[0]?.boundingBox;
  if (!box || !videoWidth || !videoHeight) {
    return { faceCount: 1, status: 'centered', message: 'Face detected.' };
  }

  const cx = (box.originX + box.width / 2) / videoWidth;
  const cy = (box.originY + box.height / 2) / videoHeight;
  const sizeRatio = box.width / videoWidth;

  if (sizeRatio < 0.12) {
    return { faceCount: 1, status: 'too_far', message: 'Move slightly closer to the camera.' };
  }
  if (sizeRatio > 0.62) {
    return { faceCount: 1, status: 'too_close', message: 'Move slightly further back from the camera.' };
  }
  if (cx < 0.25 || cx > 0.75 || cy < 0.18 || cy > 0.82) {
    return { faceCount: 1, status: 'off_center', message: 'Center your face inside the guide oval.' };
  }

  return { faceCount: 1, status: 'centered', message: 'Face well positioned.' };
}

/**
 * Sustained-duration threshold tracker so normal blinking or brief head turns
 * never trigger spurious monitoring warnings.
 */
export function createSustainedFaceTracker({
  absenceThresholdMs = 4000,
  multiFaceThresholdMs = 3000,
  darknessThresholdMs = 5000,
} = {}) {
  let absentSince = null;
  let multiSince = null;
  let darkSince = null;
  let emittedAbsent = false;
  let emittedMulti = false;
  let emittedDark = false;

  return {
    update({ faceCount, lightingStatus }, now = Date.now()) {
      const triggered = [];

      if (faceCount === 0) {
        if (!absentSince) absentSince = now;
        if (!emittedAbsent && now - absentSince >= absenceThresholdMs) {
          emittedAbsent = true;
          triggered.push({ type: 'face_absent', message: 'Your face is not clearly visible. Please adjust your position.' });
        }
      } else {
        absentSince = null;
        emittedAbsent = false;
      }

      if (faceCount > 1) {
        if (!multiSince) multiSince = now;
        if (!emittedMulti && now - multiSince >= multiFaceThresholdMs) {
          emittedMulti = true;
          triggered.push({ type: 'multiple_faces', message: 'Multiple faces detected in the camera view.' });
        }
      } else {
        multiSince = null;
        emittedMulti = false;
      }

      if (lightingStatus === 'too_dark') {
        if (!darkSince) darkSince = now;
        if (!emittedDark && now - darkSince >= darknessThresholdMs) {
          emittedDark = true;
          triggered.push({ type: 'low_lighting', message: 'Camera lighting appears very low. Improve room lighting if possible.' });
        }
      } else {
        darkSince = null;
        emittedDark = false;
      }

      return triggered;
    },
  };
}

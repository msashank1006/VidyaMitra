/**
 * Official MSG91 OTP Widget Web SDK wrapper for Custom UI.
 * Loads https://verify.msg91.com/otp-provider.js with exposeMethods: true,
 * supports captchaRenderId for visible CAPTCHA rendering, and enforces
 * SMS-only retry channel ('11') to disable unnecessary paid fallback channels.
 */

const MSG91_WIDGET_SCRIPT_URL = 'https://verify.msg91.com/otp-provider.js';
const MSG91_SMS_CHANNEL = '11';

let scriptLoadPromise = null;
let initializedKey = '';
let activeWidgetInstance = null;

export function formatMsg91Mobile(mobileNumber) {
  return String(mobileNumber || '')
    .trim()
    .replace(/^\+/, '')
    .replace(/\s+/g, '');
}

function extractSdkErrorMessage(err, fallback) {
  if (!err) return fallback;
  if (typeof err === 'string') return err;
  if (err?.pending) {
    return 'Please complete the CAPTCHA verification before requesting an OTP.';
  }
  const rawMessage =
    (typeof err?.message === 'string' && err.message.trim()) ||
    (typeof err?.data?.message === 'string' && err.data.message.trim()) ||
    (typeof err?.error?.message === 'string' && err.error.message.trim()) ||
    '';
  if (rawMessage) {
    if (rawMessage.toLowerCase().includes('already verified')) {
      return 'This OTP was already verified with MSG91. Please request a new OTP if verification did not finish.';
    }
    return rawMessage;
  }
  return fallback;
}

export function resolveClientWidgetConfig(config = {}) {
  const widgetId = (
    config.widgetId ||
    config.widget_id ||
    import.meta.env.VITE_MSG91_WIDGET_ID ||
    ''
  ).trim();
  const tokenAuth = (
    config.tokenAuth ||
    config.widgetTokenAuth ||
    config.widget_token_auth ||
    import.meta.env.VITE_MSG91_WIDGET_TOKEN_AUTH ||
    ''
  ).trim();
  const captchaRenderId = String(config.captchaRenderId || '').trim();
  return { widgetId, tokenAuth, captchaRenderId };
}

async function waitForWidgetMetadata(timeoutMs = 4000) {
  if (typeof window.getWidgetData !== 'function') return;
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    if (window.getWidgetData()) {
      return;
    }
    await new Promise((r) => setTimeout(r, 100));
  }
}

export async function ensureMsg91WidgetReady(config = {}) {
  const { widgetId, tokenAuth, captchaRenderId } = resolveClientWidgetConfig(config);
  if (!widgetId || !tokenAuth) {
    throw new Error('MSG91 OTP Widget configuration is missing. Please check widget credentials.');
  }

  // Allow Vitest/manual stubs where window methods are directly provided without initSendOTP
  if (
    typeof window.initSendOTP !== 'function' &&
    typeof window.sendOtp === 'function' &&
    typeof window.retryOtp === 'function' &&
    typeof window.verifyOtp === 'function'
  ) {
    return { widgetId, tokenAuth, captchaRenderId };
  }

  if (typeof window.initSendOTP !== 'function') {
    if (!scriptLoadPromise) {
      scriptLoadPromise = new Promise((resolve, reject) => {
        const existing = document.querySelector(`script[src="${MSG91_WIDGET_SCRIPT_URL}"]`);
        if (existing) {
          existing.addEventListener('load', () => resolve(), { once: true });
          existing.addEventListener(
            'error',
            () => {
              scriptLoadPromise = null;
              reject(new Error('Failed to load MSG91 OTP Widget script.'));
            },
            { once: true }
          );
          return;
        }
        const script = document.createElement('script');
        script.type = 'text/javascript';
        script.src = MSG91_WIDGET_SCRIPT_URL;
        script.async = true;
        script.onload = () => resolve();
        script.onerror = () => {
          scriptLoadPromise = null;
          reject(new Error('Failed to load MSG91 OTP Widget script.'));
        };
        document.head.appendChild(script);
      });
    }
    await scriptLoadPromise;
  }

  if (typeof window.initSendOTP !== 'function') {
    throw new Error('MSG91 OTP Widget SDK failed to initialize.');
  }

  const captchaEl = captchaRenderId ? document.getElementById(captchaRenderId) : null;
  const needsCaptchaRemount = Boolean(captchaEl && captchaEl.childElementCount === 0);
  const cacheKey = `${widgetId}:${tokenAuth}:${captchaRenderId}`;

  if (
    initializedKey !== cacheKey ||
    needsCaptchaRemount ||
    typeof window.sendOtp !== 'function'
  ) {
    if (activeWidgetInstance && typeof window.destroyOTPWidget === 'function') {
      try {
        window.destroyOTPWidget(activeWidgetInstance);
      } catch {
        // Ignore cleanup errors on already-unmounted containers
      }
      activeWidgetInstance = null;
    }

    const sdkConfig = {
      widgetId,
      tokenAuth,
      exposeMethods: true,
      success: () => {},
      failure: () => {},
    };
    if (captchaRenderId && captchaEl) {
      sdkConfig.captchaRenderId = captchaRenderId;
    }

    activeWidgetInstance = window.initSendOTP(sdkConfig);
    initializedKey = cacheKey;
    await waitForWidgetMetadata();
  }

  if (
    typeof window.sendOtp !== 'function' ||
    typeof window.retryOtp !== 'function' ||
    typeof window.verifyOtp !== 'function'
  ) {
    throw new Error('MSG91 OTP Widget methods were not exposed.');
  }

  return { widgetId, tokenAuth, captchaRenderId };
}

export function getWidgetCaptchaState() {
  const widgetData = typeof window.getWidgetData === 'function' ? window.getWidgetData() : null;
  const captchaType = Number(widgetData?.captcha_type || 0);
  // captcha_type 1 = hCaptcha (visible when captchaRenderId is passed), 3 = reCAPTCHA v2
  const visibleRequired = captchaType === 1 || captchaType === 3;
  const verified = visibleRequired
    ? typeof window.isCaptchaVerified === 'function' && Boolean(window.isCaptchaVerified())
    : true;
  return {
    required: captchaType > 0,
    visible: visibleRequired,
    verified,
  };
}

export async function sendWidgetOtp({ widgetId, tokenAuth, captchaRenderId, mobileNumber }) {
  await ensureMsg91WidgetReady({ widgetId, tokenAuth, captchaRenderId });
  const identifier = formatMsg91Mobile(mobileNumber);
  if (!identifier) {
    throw new Error('Valid mobile number is required to send OTP.');
  }

  return new Promise((resolve, reject) => {
    window.sendOtp(
      identifier,
      (data) => {
        const reqId = String(data?.reqId || data?.message || '');
        resolve({ reqId, raw: data });
      },
      (err) => {
        reject(new Error(extractSdkErrorMessage(err, 'Unable to send OTP via MSG91 Widget.')));
      }
    );
  });
}

export async function retryWidgetOtp({ widgetId, tokenAuth, captchaRenderId, reqId, mobileNumber }) {
  await ensureMsg91WidgetReady({ widgetId, tokenAuth, captchaRenderId });
  if (!reqId && mobileNumber) {
    return sendWidgetOtp({ widgetId, tokenAuth, captchaRenderId, mobileNumber });
  }

  return new Promise((resolve, reject) => {
    window.retryOtp(
      MSG91_SMS_CHANNEL,
      (data) => {
        const nextReqId = String(data?.reqId || reqId || '');
        resolve({ reqId: nextReqId, raw: data });
      },
      (err) => {
        reject(new Error(extractSdkErrorMessage(err, 'Unable to resend OTP via MSG91 Widget.')));
      },
      reqId || undefined
    );
  });
}

export async function verifyWidgetOtp({ widgetId, tokenAuth, otp, reqId }) {
  await ensureMsg91WidgetReady({ widgetId, tokenAuth });
  return new Promise((resolve, reject) => {
    window.verifyOtp(
      String(otp || '').trim(),
      (data) => {
        const accessToken =
          (typeof data === 'string' && data) ||
          data?.message ||
          data?.data?.['access-token'] ||
          data?.['access-token'] ||
          '';
        if (!accessToken || typeof accessToken !== 'string') {
          reject(new Error('MSG91 did not return a verification token.'));
          return;
        }
        resolve({ accessToken, raw: data });
      },
      (err) => {
        reject(new Error(extractSdkErrorMessage(err, 'Invalid or expired OTP code.')));
      },
      reqId || undefined
    );
  });
}

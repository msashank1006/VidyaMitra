function makeUid(prefix) {
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

/**
 * Browser-based event monitor with debouncing so a single tab switch
 * does not double-count visibilitychange + blur as two separate incidents.
 */
export function createProctoringMonitor({
  onEvent,
  getQuestionNumber = () => null,
  containerElement = null,
  debounceMs = 1500,
} = {}) {
  let lastFocusLossAt = 0;
  let focusLostTimestamp = null;

  const emit = (eventType, severity = 'info', durationMs = null, metadata = {}) => {
    onEvent?.({
      event_uid: makeUid(eventType),
      event_type: eventType,
      severity,
      question_number: getQuestionNumber(),
      duration_ms: durationMs,
      occurred_at: new Date().toISOString(),
      metadata,
    });
  };

  const handleVisibilityChange = () => {
    if (document.visibilityState === 'hidden') {
      const now = Date.now();
      if (now - lastFocusLossAt < debounceMs) return;
      lastFocusLossAt = now;
      focusLostTimestamp = now;
      emit('tab_switch', 'warning', null, { source: 'visibilitychange' });
    } else if (document.visibilityState === 'visible' && focusLostTimestamp) {
      const elapsed = Date.now() - focusLostTimestamp;
      focusLostTimestamp = null;
      emit('window_focus', 'info', elapsed, { source: 'visibilitychange' });
    }
  };

  const handleBlur = () => {
    const now = Date.now();
    if (now - lastFocusLossAt < debounceMs) return;
    lastFocusLossAt = now;
    focusLostTimestamp = now;
    emit('window_blur', 'warning', null, { source: 'blur' });
  };

  const handleFocus = () => {
    if (focusLostTimestamp) {
      const elapsed = Date.now() - focusLostTimestamp;
      focusLostTimestamp = null;
      emit('window_focus', 'info', elapsed, { source: 'focus' });
    }
  };

  const handleFullscreenChange = () => {
    if (document.fullscreenElement) {
      emit('fullscreen_enter', 'info');
    } else {
      emit('fullscreen_exit', 'warning');
    }
  };

  const handleOffline = () => emit('network_offline', 'warning');
  const handleOnline = () => emit('network_online', 'info');
  const handleCopy = () => emit('copy', 'warning');
  const handlePaste = () => emit('paste', 'warning');
  const handleCut = () => emit('cut', 'warning');
  const handleContextMenu = () => emit('context_menu', 'info');

  document.addEventListener('visibilitychange', handleVisibilityChange);
  window.addEventListener('blur', handleBlur);
  window.addEventListener('focus', handleFocus);
  document.addEventListener('fullscreenchange', handleFullscreenChange);
  window.addEventListener('offline', handleOffline);
  window.addEventListener('online', handleOnline);

  const target = containerElement || document;
  target.addEventListener('copy', handleCopy);
  target.addEventListener('paste', handlePaste);
  target.addEventListener('cut', handleCut);
  target.addEventListener('contextmenu', handleContextMenu);

  return {
    emitCustom(eventType, severity = 'info', durationMs = null, metadata = {}) {
      emit(eventType, severity, durationMs, metadata);
    },
    stop() {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('blur', handleBlur);
      window.removeEventListener('focus', handleFocus);
      document.removeEventListener('fullscreenchange', handleFullscreenChange);
      window.removeEventListener('offline', handleOffline);
      window.removeEventListener('online', handleOnline);
      target.removeEventListener('copy', handleCopy);
      target.removeEventListener('paste', handlePaste);
      target.removeEventListener('cut', handleCut);
      target.removeEventListener('contextmenu', handleContextMenu);
    },
  };
}

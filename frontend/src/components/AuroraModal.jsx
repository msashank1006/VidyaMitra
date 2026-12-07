import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

/**
 * Viewport-centered accessible modal portal anchored to document.body.
 * Escapes ancestor transforms/overflow containers, locks background scroll,
 * preserves scroll position, traps focus, and supports Escape + backdrop close.
 */
export default function AuroraModal({
  isOpen,
  onClose,
  ariaLabelledBy,
  ariaLabel,
  disableClose = false,
  maxWidth = '540px',
  children,
}) {
  const [mounted, setMounted] = useState(isOpen);
  const [closing, setClosing] = useState(false);
  const panelRef = useRef(null);
  const previousFocusRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const disableCloseRef = useRef(disableClose);

  onCloseRef.current = onClose;
  disableCloseRef.current = disableClose;

  useEffect(() => {
    if (isOpen) {
      setMounted(true);
      setClosing(false);
      return undefined;
    }
    if (!mounted) return undefined;

    const reducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (reducedMotion) {
      setMounted(false);
      setClosing(false);
      return undefined;
    }

    setClosing(true);
    const timer = setTimeout(() => {
      setMounted(false);
      setClosing(false);
    }, 160);
    return () => clearTimeout(timer);
  }, [isOpen, mounted]);

  useEffect(() => {
    if (!isOpen || typeof document === 'undefined') return undefined;

    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    const savedScrollY = typeof window !== 'undefined' ? window.scrollY : 0;
    const html = document.documentElement;
    const body = document.body;
    const prevHtmlOverflow = html.style.overflow;
    const prevBodyOverflow = body.style.overflow;

    html.style.overflow = 'hidden';
    body.style.overflow = 'hidden';

    const focusTimer = setTimeout(() => {
      const panel = panelRef.current;
      if (!panel) return;
      const first = panel.querySelector(FOCUSABLE_SELECTOR);
      if (first instanceof HTMLElement) {
        first.focus({ preventScroll: true });
      } else {
        panel.focus({ preventScroll: true });
      }
    }, 0);

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        if (!disableCloseRef.current) {
          e.preventDefault();
          onCloseRef.current?.();
        }
        return;
      }

      if (e.key !== 'Tab' || !panelRef.current) return;
      const focusables = Array.from(panelRef.current.querySelectorAll(FOCUSABLE_SELECTOR)).filter(
        (el) => el instanceof HTMLElement && el.offsetParent !== null
      );
      if (focusables.length === 0) {
        e.preventDefault();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && (document.activeElement === first || !panelRef.current.contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (document.activeElement === last || !panelRef.current.contains(document.activeElement))) {
        e.preventDefault();
        first.focus();
      }
    };

    window.addEventListener('keydown', handleKeyDown);

    return () => {
      clearTimeout(focusTimer);
      window.removeEventListener('keydown', handleKeyDown);
      html.style.overflow = prevHtmlOverflow;
      body.style.overflow = prevBodyOverflow;

      if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
        if (window.scrollY !== savedScrollY) {
          window.scrollTo({ top: savedScrollY, behavior: 'auto' });
        }
      }

      const prevEl = previousFocusRef.current;
      if (prevEl && typeof prevEl.focus === 'function' && document.contains(prevEl)) {
        prevEl.focus({ preventScroll: true });
      }
    };
  }, [isOpen]);

  if (!mounted || typeof document === 'undefined') return null;

  const handleBackdropClick = (e) => {
    if (e.target === e.currentTarget && !disableClose) {
      onClose?.();
    }
  };

  return createPortal(
    <div
      className={`modal-backdrop ${closing ? 'is-closing' : ''}`.trim()}
      role="dialog"
      aria-modal="true"
      aria-labelledby={ariaLabelledBy}
      aria-label={ariaLabel}
      onClick={handleBackdropClick}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        className={`modal-panel ${closing ? 'is-closing' : ''}`.trim()}
        style={{ maxWidth }}
      >
        {children}
      </div>
    </div>,
    document.body
  );
}

import { useEffect, useRef, useState } from 'react';
import { Code2, Maximize2, Minimize2, Redo2, RotateCcw, Undo2 } from 'lucide-react';
import { EditorState, Compartment } from '@codemirror/state';
import { EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter } from '@codemirror/view';
import { defaultKeymap, history, historyKeymap, indentWithTab, undo, redo } from '@codemirror/commands';
import { bracketMatching, defaultHighlightStyle, indentOnInput, syntaxHighlighting } from '@codemirror/language';
import { closeBrackets, closeBracketsKeymap } from '@codemirror/autocomplete';
import { oneDark } from '@codemirror/theme-one-dark';
import { python } from '@codemirror/lang-python';
import { java } from '@codemirror/lang-java';
import { cpp } from '@codemirror/lang-cpp';
import { javascript } from '@codemirror/lang-javascript';
import { sql } from '@codemirror/lang-sql';

export const EDITOR_LANGUAGES = [
  { id: 'python', label: 'Python' },
  { id: 'java', label: 'Java' },
  { id: 'c', label: 'C' },
  { id: 'cpp', label: 'C++' },
  { id: 'javascript', label: 'JavaScript' },
  { id: 'sql', label: 'SQL' },
  { id: 'pseudocode', label: 'Pseudocode' },
  { id: 'plaintext', label: 'Plain Text Algorithm' },
];

function getLanguageExtension(lang) {
  switch ((lang || 'python').toLowerCase()) {
    case 'python':
      return python();
    case 'java':
      return java();
    case 'c':
    case 'cpp':
      return cpp();
    case 'javascript':
      return javascript({ jsx: false });
    case 'sql':
      return sql();
    default:
      return [];
  }
}

/**
 * Lightweight CodeMirror 6 code/SQL/pseudocode editor without AI autocomplete/hints.
 * Supports undo/redo, bracket matching, auto-indent, line numbers, expand view, and clear confirmation.
 */
export default function CodeEditor({
  value = '',
  onChange,
  language = 'python',
  onLanguageChange,
  expanded = false,
  onToggleExpanded,
  disabled = false,
  placeholder = 'Write your solution, SQL query, or algorithm here...',
  editorId = 'interview-code-editor',
}) {
  const hostRef = useRef(null);
  const viewRef = useRef(null);
  const langCompartmentRef = useRef(new Compartment());
  const readOnlyCompartmentRef = useRef(new Compartment());
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const [fallbackMode, setFallbackMode] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);

  useEffect(() => {
    if (!hostRef.current) return undefined;
    try {
      const startState = EditorState.create({
        doc: value || '',
        extensions: [
          lineNumbers(),
          highlightActiveLineGutter(),
          highlightActiveLine(),
          history(),
          indentOnInput(),
          bracketMatching(),
          closeBrackets(),
          syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
          oneDark,
          keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
          langCompartmentRef.current.of(getLanguageExtension(language)),
          readOnlyCompartmentRef.current.of([
            EditorState.readOnly.of(Boolean(disabled)),
            EditorView.editable.of(!disabled),
          ]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) {
              const docVal = update.state.doc.toString();
              onChangeRef.current?.(docVal);
            }
          }),
          EditorView.theme({
            '&': {
              fontSize: '13.5px',
              backgroundColor: '#101D35',
              color: '#F0F5FA',
            },
            '.cm-gutters': {
              backgroundColor: '#0B1228',
              color: '#94A3B8',
              borderRight: '1px solid rgba(34, 211, 238, 0.2)',
            },
            '.cm-scroller': {
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
              minHeight: expanded ? '360px' : '220px',
              maxHeight: expanded ? '62vh' : '320px',
              overflow: 'auto',
            },
          }),
        ],
      });

      const view = new EditorView({
        state: startState,
        parent: hostRef.current,
      });
      viewRef.current = view;
      setFallbackMode(false);

      return () => {
        view.destroy();
        viewRef.current = null;
      };
    } catch {
      // Safe fallback for restricted DOM environments
      setFallbackMode(true);
      return undefined;
    }
    // Recreate cleanly only on mount; external prop updates sync below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sync external value changes (question transitions / draft loads / clear)
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const currentDoc = view.state.doc.toString();
    if ((value || '') !== currentDoc) {
      view.dispatch({
        changes: { from: 0, to: currentDoc.length, insert: value || '' },
      });
    }
  }, [value]);

  // Reconfigure language & readonly dynamically without losing undo history
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    view.dispatch({
      effects: [
        langCompartmentRef.current.reconfigure(getLanguageExtension(language)),
        readOnlyCompartmentRef.current.reconfigure([
          EditorState.readOnly.of(Boolean(disabled)),
          EditorView.editable.of(!disabled),
        ]),
      ],
    });
  }, [language, disabled]);

  const handleUndo = () => {
    if (viewRef.current && !disabled) {
      undo(viewRef.current);
      viewRef.current.focus();
    }
  };

  const handleRedo = () => {
    if (viewRef.current && !disabled) {
      redo(viewRef.current);
      viewRef.current.focus();
    }
  };

  const handleConfirmClear = () => {
    onChange?.('');
    setConfirmClear(false);
    viewRef.current?.focus();
  };

  const lineCount = Math.max(1, (value || '').split('\n').length);

  return (
    <div className="code-editor-shell" data-testid="code-editor-shell">
      <div className="code-editor-toolbar">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <span className="code-editor-title">
            <Code2 size={15} color="var(--neon-cyan)" />
            <span>Code Editor</span>
          </span>
          <label htmlFor={`${editorId}-lang`} className="sr-only" style={{ position: 'absolute', left: '-9999px' }}>
            Programming Language
          </label>
          <select
            id={`${editorId}-lang`}
            aria-label="Programming Language"
            className="code-editor-select"
            value={language || 'python'}
            onChange={(e) => onLanguageChange?.(e.target.value)}
            disabled={disabled}
          >
            {EDITOR_LANGUAGES.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </select>
          <span className="code-editor-meta">{lineCount} line{lineCount === 1 ? '' : 's'} • AI hints off</span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', flexWrap: 'wrap' }}>
          {!fallbackMode && (
            <>
              <button
                type="button"
                className="code-editor-btn"
                onClick={handleUndo}
                disabled={disabled}
                aria-label="Undo code edit"
                title="Undo"
              >
                <Undo2 size={14} />
              </button>
              <button
                type="button"
                className="code-editor-btn"
                onClick={handleRedo}
                disabled={disabled}
                aria-label="Redo code edit"
                title="Redo"
              >
                <Redo2 size={14} />
              </button>
            </>
          )}

          {!confirmClear ? (
            <button
              type="button"
              className="code-editor-btn"
              onClick={() => setConfirmClear(true)}
              disabled={disabled || !(value || '').trim()}
              aria-label="Clear code editor"
              title="Clear Editor"
            >
              <RotateCcw size={13} />
              <span>Clear</span>
            </button>
          ) : (
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
              <button
                type="button"
                className="code-editor-btn code-editor-btn--danger"
                onClick={handleConfirmClear}
              >
                Confirm Clear
              </button>
              <button
                type="button"
                className="code-editor-btn"
                onClick={() => setConfirmClear(false)}
              >
                Cancel
              </button>
            </div>
          )}

          {onToggleExpanded && (
            <button
              type="button"
              className="code-editor-btn"
              onClick={onToggleExpanded}
              aria-label={expanded ? 'Shrink code editor' : 'Expand code editor'}
              title={expanded ? 'Compact editor' : 'Expand editor view'}
            >
              {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
              <span>{expanded ? 'Compact' : 'Expand'}</span>
            </button>
          )}
        </div>
      </div>

      {!fallbackMode ? (
        <div
          ref={hostRef}
          className={`code-editor-cm-host ${expanded ? 'expanded' : ''}`}
          aria-label="Code editor input"
        />
      ) : (
        <textarea
          id={editorId}
          aria-label="Code editor input"
          className="code-editor-fallback-textarea"
          style={{ minHeight: expanded ? '360px' : '220px' }}
          value={value}
          onChange={(e) => onChange?.(e.target.value)}
          disabled={disabled}
          placeholder={placeholder}
          spellCheck={false}
        />
      )}
    </div>
  );
}

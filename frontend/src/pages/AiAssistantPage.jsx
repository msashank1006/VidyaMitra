import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
  BarChart3,
  Bot,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FileSearch,
  FileText,
  GitCompare,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  Paperclip,
  Pencil,
  RefreshCw,
  Send,
  ShieldCheck,
  Square,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import FormattedContent from '../components/FormattedContent';
import { SkeletonBlock } from '../components/LoadingSkeleton';
import RagEvaluationPanel from '../components/RagEvaluationPanel';
import {
  chatWithAssistant,
  clearChatHistory,
  compareResumeWithJd,
  createAssistantConversation,
  deleteAssistantConversation,
  deleteAssistantDocument,
  getAuthorizedSourceChunk,
  getChatHistory,
  getConversationMessages,
  indexResumeForAssistant,
  listAssistantConversations,
  listAssistantDocuments,
  retryAssistantDocument,
  updateAssistantConversation,
  uploadAssistantDocument,
} from '../services/api';

const MODES = [
  { id: 'general', label: 'General Career', desc: 'Shared career knowledge base' },
  { id: 'resume', label: 'Chat with Resume', desc: 'Strict Q&A grounded in your selected resume' },
  { id: 'documents', label: 'Chat with Documents', desc: 'Private PDF, DOCX, TXT & multi-doc comparison' },
  { id: 'mentor', label: 'Personalized Mentor', desc: 'Combines resume, profile, skills & career KB' },
];

const SUGGESTED_BY_MODE = {
  general: [
    'How should I structure my resume for ATS readability?',
    'How do I answer behavioral interview questions using STAR?',
    'What SQL and backend fundamentals should I prepare?',
    'How should I split my weekly placement preparation time?',
  ],
  resume: [
    'Summarize my resume and key strengths.',
    'What programming languages and technical skills are mentioned in my resume?',
    'Explain the projects listed in my resume.',
    'Generate technical interview questions based on my projects.',
  ],
  documents: [
    'Summarize the key points from my selected documents.',
    'Compare my resume with the uploaded job description and list missing skills.',
    'Extract the main technical requirements and responsibilities.',
    'What preparation topics should I focus on based on these documents?',
  ],
  mentor: [
    'Suggest suitable career roles based on my resume and profile.',
    'What improvements should I make to my resume for a full-stack role?',
    'Create a 4-week roadmap based on my missing skills.',
    'Generate a tailored HR self-introduction based on my resume.',
  ],
};

function deduplicateCitations(citations = []) {
  const bySource = new Map();
  for (const item of citations) {
    if (!item?.source_name) continue;
    const key = `${item.chunk_uid || item.source_name}::${item.section_name || item.category || ''}::${item.page_number ?? ''}`;
    const prev = bySource.get(key);
    const sim = Number(item.similarity || 0);
    if (!prev || sim > Number(prev.similarity || 0)) {
      bySource.set(key, { ...item, similarity: sim });
    }
  }
  return Array.from(bySource.values()).sort((a, b) => b.similarity - a.similarity);
}

function StatusStageBadge({ status }) {
  const s = String(status || 'ready').toLowerCase();
  const labelMap = {
    uploading: 'Uploading...',
    extracting: 'Extracting...',
    chunking: 'Chunking...',
    embedding: 'Embedding...',
    indexing: 'Indexing...',
    ready: 'Ready',
    failed: 'Failed',
    not_indexed: 'Not Indexed',
  };
  const badgeClass =
    s === 'ready'
      ? 'badge badge-mint'
      : s === 'failed'
        ? 'badge badge-rose'
        : s === 'not_indexed'
          ? 'badge badge-info'
          : 'badge badge-amber';
  return <span className={badgeClass}>{labelMap[s] || s}</span>;
}

export default function AiAssistantPage() {
  const location = useLocation();
  const initialMode = location.state?.mode || 'general';
  const initialResumeId = location.state?.resumeId ? Number(location.state.resumeId) : null;

  const [showSidebar, setShowSidebar] = useState(true);
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [editingConvId, setEditingConvId] = useState(null);
  const [editingTitle, setEditingTitle] = useState('');

  const [mode, setMode] = useState(initialMode);
  const [resumes, setResumes] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [selectedResumeId, setSelectedResumeId] = useState(initialResumeId);
  const [selectedDocIds, setSelectedDocIds] = useState([]);

  const [pendingStage, setPendingStage] = useState('');
  const [pendingFilePreview, setPendingFilePreview] = useState(null);
  const [dragging, setDragging] = useState(false);

  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');

  const [copiedId, setCopiedId] = useState(null);
  const [expandedCitations, setExpandedCitations] = useState({});
  const [expandedInspectors, setExpandedInspectors] = useState({});
  const [fullExcerptsByUid, setFullExcerptsByUid] = useState({});

  const [showJdPanel, setShowJdPanel] = useState(false);
  const [jdText, setJdText] = useState('');
  const [comparingJd, setComparingJd] = useState(false);
  const [jdComparison, setJdComparison] = useState(null);
  const [showEvalPanel, setShowEvalPanel] = useState(false);

  const fileInputRef = useRef(null);
  const abortRef = useRef(null);

  const refreshWorkspaceData = useCallback(async () => {
    setLoading(true);
    try {
      const [docsRes, convsRes, historyRes] = await Promise.all([
        listAssistantDocuments().catch(() => ({ documents: [], resumes: [] })),
        listAssistantConversations().catch(() => []),
        getChatHistory().catch(() => []),
      ]);
      const docs = docsRes?.documents || [];
      const resList = docsRes?.resumes || [];
      setDocuments(docs);
      setResumes(resList);
      if (resList.length > 0 && !selectedResumeId) {
        setSelectedResumeId(Number(resList[0].resume_id));
      }
      const convList = Array.isArray(convsRes) ? convsRes : [];
      setConversations(convList);
      if (convList.length > 0 && !initialResumeId) {
        const first = convList[0];
        setActiveConvId(first.id);
        setMode(first.mode || 'general');
        if (first.selected_resume_id) setSelectedResumeId(Number(first.selected_resume_id));
        if (Array.isArray(first.selected_document_ids)) setSelectedDocIds(first.selected_document_ids);
        const convMsgs = await getConversationMessages(first.id).catch(() => []);
        setMessages(convMsgs || []);
      } else {
        setMessages(historyRes || []);
      }
    } catch (err) {
      setError(err.message || 'Unable to load AI Career Assistant workspace.');
    } finally {
      setLoading(false);
    }
  }, [initialResumeId, selectedResumeId]);

  useEffect(() => {
    refreshWorkspaceData();
  }, [refreshWorkspaceData]);

  const reloadDocumentsOnly = async () => {
    const docsRes = await listAssistantDocuments().catch(() => ({ documents: [], resumes: [] }));
    setDocuments(docsRes?.documents || []);
    setResumes(docsRes?.resumes || []);
  };

  const handleSelectConversation = async (conv) => {
    setError('');
    setInfo('');
    setActiveConvId(conv.id);
    setMode(conv.mode || 'general');
    setSelectedResumeId(conv.selected_resume_id ? Number(conv.selected_resume_id) : null);
    setSelectedDocIds(Array.isArray(conv.selected_document_ids) ? conv.selected_document_ids : []);
    try {
      const msgs = await getConversationMessages(conv.id);
      setMessages(msgs || []);
    } catch (err) {
      setError(err.message || 'Unable to load conversation messages.');
    }
  };

  const handleNewChat = async () => {
    setError('');
    setInfo('');
    try {
      const created = await createAssistantConversation({
        title: 'New Career Chat',
        mode,
        selectedResumeId,
        selectedDocumentIds: selectedDocIds,
      });
      setConversations((prev) => [created, ...prev]);
      setActiveConvId(created.id);
      setMessages([]);
      setInfo('Started a fresh grounded conversation.');
    } catch {
      // Fallback for legacy/offline test environments
      await clearChatHistory().catch(() => {});
      setMessages([]);
      setActiveConvId(null);
    }
  };

  const handleRenameSave = async (convId) => {
    const trimmed = editingTitle.trim();
    if (!trimmed) {
      setEditingConvId(null);
      return;
    }
    try {
      const updated = await updateAssistantConversation(convId, { title: trimmed });
      setConversations((prev) => prev.map((c) => (c.id === convId ? updated : c)));
    } catch (err) {
      setError(err.message || 'Unable to rename conversation.');
    } finally {
      setEditingConvId(null);
    }
  };

  const handleDeleteConversation = async (convId) => {
    setError('');
    try {
      await deleteAssistantConversation(convId);
      const remaining = conversations.filter((c) => c.id !== convId);
      setConversations(remaining);
      if (activeConvId === convId) {
        setActiveConvId(remaining[0]?.id || null);
        if (remaining[0]) {
          const msgs = await getConversationMessages(remaining[0].id).catch(() => []);
          setMessages(msgs || []);
        } else {
          setMessages([]);
        }
      }
    } catch (err) {
      setError(err.message || 'Unable to delete conversation.');
    }
  };

  const handleFileUpload = async (file) => {
    if (!file) return;
    setError('');
    setInfo('');
    const lower = file.name.toLowerCase();
    if (!lower.endsWith('.pdf') && !lower.endsWith('.docx') && !lower.endsWith('.txt')) {
      setError('Only PDF, DOCX, and TXT files are supported.');
      return;
    }
    if (file.size === 0) {
      setError('Selected document is empty.');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setError('File size exceeds the 5 MB upload limit.');
      return;
    }

    setPendingFilePreview({ name: file.name, sizeKb: Math.ceil(file.size / 1024) });
    const stages = ['uploading', 'extracting', 'chunking', 'embedding', 'indexing'];
    let stageIdx = 0;
    setPendingStage(stages[0]);
    const stageTimer = setInterval(() => {
      stageIdx = Math.min(stageIdx + 1, stages.length - 1);
      setPendingStage(stages[stageIdx]);
    }, 350);

    try {
      const uploaded = await uploadAssistantDocument({ file, sourceType: 'document' });
      setDocuments((prev) => [uploaded, ...prev.filter((d) => d.id !== uploaded.id)]);
      setSelectedDocIds((prev) => (prev.includes(uploaded.id) ? prev : [...prev, uploaded.id]));
      if (mode === 'general') {
        setMode('documents');
      }
      setInfo(
        uploaded.deduplicated
          ? `"${uploaded.original_filename}" is already indexed (${uploaded.chunk_count} chunks ready).`
          : `"${uploaded.original_filename}" indexed cleanly (${uploaded.chunk_count} chunks ready).`
      );
    } catch (err) {
      setError(err.message || 'Document indexing failed.');
      await reloadDocumentsOnly();
    } finally {
      clearInterval(stageTimer);
      setPendingStage('');
      setPendingFilePreview(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleRetryDocument = async (docId) => {
    setError('');
    try {
      const updated = await retryAssistantDocument(docId);
      setDocuments((prev) => prev.map((d) => (d.id === docId ? updated : d)));
      setInfo(`Re-indexed "${updated.original_filename}" (${updated.chunk_count} chunks).`);
    } catch (err) {
      setError(err.message || 'Retry indexing failed.');
    }
  };

  const handleDeleteDocument = async (docId) => {
    setError('');
    try {
      await deleteAssistantDocument(docId);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
      setInfo('Document and its private vector chunks removed.');
    } catch (err) {
      setError(err.message || 'Unable to delete document.');
    }
  };

  const handleSelectResume = async (rawVal) => {
    const nextId = rawVal ? Number(rawVal) : null;
    setSelectedResumeId(nextId);
    if (!nextId) return;
    const match = resumes.find((r) => Number(r.resume_id) === nextId);
    if (match && !match.indexed) {
      setInfo(`Indexing "${match.original_filename}" into private resume vector store...`);
      try {
        await indexResumeForAssistant(nextId);
        await reloadDocumentsOnly();
        setInfo(`"${match.original_filename}" is ready for grounded Q&A.`);
      } catch (err) {
        setError(err.message || 'Unable to index selected resume.');
      }
    }
  };

  const toggleDocSelection = (docId) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const sendMessage = async (text) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError('');
    setInfo('');

    let targetConvId = activeConvId;
    if (!targetConvId) {
      try {
        const created = await createAssistantConversation({
          title: trimmed.slice(0, 48),
          mode,
          selectedResumeId,
          selectedDocumentIds: selectedDocIds,
        });
        targetConvId = created.id;
        setActiveConvId(created.id);
        setConversations((prev) => [created, ...prev]);
      } catch {
        targetConvId = null;
      }
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setSending(true);
    try {
      const res = await chatWithAssistant(
        {
          message: trimmed,
          mode,
          conversationId: targetConvId,
          resumeId: selectedResumeId,
          documentIds: selectedDocIds,
          jobDescription: jdText,
        },
        controller.signal
      );
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      if (res.conversation) {
        setConversations((prev) => [
          res.conversation,
          ...prev.filter((c) => c.id !== res.conversation.id),
        ]);
      }
      setQuestion('');
    } catch (err) {
      if (err?.isTimeout || err?.name === 'AbortError') {
        setInfo('Generation stopped.');
      } else {
        setError(err.message || 'Unable to reach AI Career Assistant.');
      }
    } finally {
      abortRef.current = null;
      setSending(false);
    }
  };

  const handleStopGeneration = () => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
  };

  const handleCopyMessage = async (msgId, text) => {
    try {
      await navigator.clipboard.writeText(text || '');
      setCopiedId(msgId);
      setTimeout(() => setCopiedId(null), 1800);
    } catch {
      // Ignore clipboard failures in headless environments
    }
  };

  const handleRegenerateLast = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === 'user');
    if (lastUser?.message) {
      sendMessage(lastUser.message);
    }
  };

  const handleInspectCitation = async (citation) => {
    const key = citation.chunk_uid || `${citation.source_name}-${citation.section_name}`;
    setExpandedCitations((prev) => ({ ...prev, [key]: !prev[key] }));
    if (citation.document_id && citation.chunk_uid && !fullExcerptsByUid[citation.chunk_uid]) {
      try {
        const full = await getAuthorizedSourceChunk(citation.document_id, citation.chunk_uid);
        setFullExcerptsByUid((prev) => ({ ...prev, [citation.chunk_uid]: full.content }));
      } catch {
        // Keep embedded excerpt cleanly
      }
    }
  };

  const handleCompareJd = async () => {
    if (!selectedResumeId || !jdText.trim() || comparingJd) return;
    setError('');
    setComparingJd(true);
    try {
      const res = await compareResumeWithJd({
        resumeId: selectedResumeId,
        jobDescription: jdText.trim(),
      });
      setJdComparison(res);
    } catch (err) {
      setError(err.message || 'Job description comparison failed.');
    } finally {
      setComparingJd(false);
    }
  };

  const activeSuggestions = useMemo(() => SUGGESTED_BY_MODE[mode] || SUGGESTED_BY_MODE.general, [mode]);

  return (
    <div>
      <AuroraPageHeader
        title="AI Career Assistant"
        subtitle="Document-grounded Conversational RAG across your uploaded resume, private PDF/DOCX/TXT files, and career knowledge base."
        badge="Private Document RAG"
        theme="navy"
        illustration="assistant"
        action={
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-aurora-outline"
              onClick={() => setShowSidebar((s) => !s)}
            >
              {showSidebar ? <PanelLeftClose size={15} /> : <PanelLeftOpen size={15} />}
              <span>{showSidebar ? 'Hide Chats' : 'Show Chats'}</span>
            </button>
            <button
              type="button"
              className="btn btn-aurora-outline"
              onClick={() => setShowEvalPanel((v) => !v)}
            >
              <BarChart3 size={15} />
              <span>{showEvalPanel ? 'Hide RAG Eval' : 'RAG Benchmark'}</span>
            </button>
            <button type="button" className="btn btn-primary" onClick={handleNewChat}>
              <MessageSquarePlus size={15} />
              <span>New Chat</span>
            </button>
          </div>
        }
      />

      {info && (
        <div role="status" className="alert-banner alert-info">
          {info}
        </div>
      )}

      {error && (
        <div role="alert" className="alert-banner alert-error">
          {error}
        </div>
      )}

      {/* Mode Selector + Resume/Doc/JD Controls */}
      <div className="card card-glass" style={{ marginBottom: '1rem', padding: '1rem' }}>
        <div className="rag-mode-tabs" role="tablist" aria-label="Assistant Modes">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={mode === m.id}
              className={`rag-mode-tab ${mode === m.id ? 'active' : ''}`}
              onClick={() => setMode(m.id)}
              title={m.desc}
            >
              <span style={{ fontWeight: 700 }}>{m.label}</span>
              <small>{m.desc}</small>
            </button>
          ))}
        </div>

        <div className="rag-context-toolbar">
          <div className="form-group" style={{ marginBottom: 0, flex: '1 1 240px' }}>
            <label className="form-label" htmlFor="rag-resume-select" style={{ fontSize: '0.78rem' }}>
              Active Resume (Private Resume Collection)
            </label>
            <select
              id="rag-resume-select"
              className="form-select"
              value={selectedResumeId || ''}
              onChange={(e) => handleSelectResume(e.target.value)}
            >
              <option value="">No resume selected</option>
              {resumes.map((r) => (
                <option key={r.resume_id} value={r.resume_id}>
                  {r.original_filename} ({r.indexed ? `${r.chunk_count} chunks ready` : 'click to index'})
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              style={{ display: 'none' }}
              aria-label="Attach document"
              onChange={(e) => handleFileUpload(e.target.files?.[0] || null)}
            />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => fileInputRef.current?.click()}
              disabled={Boolean(pendingStage)}
            >
              <Paperclip size={15} />
              <span>{pendingStage ? `${pendingStage}...` : 'Attach PDF / DOCX / TXT'}</span>
            </button>
            <button
              type="button"
              className="btn btn-aurora-outline"
              onClick={() => setShowJdPanel((v) => !v)}
            >
              <GitCompare size={15} />
              <span>{showJdPanel ? 'Hide JD Matcher' : 'Resume vs JD Compare'}</span>
            </button>
          </div>
        </div>

        {/* Drag-and-Drop Document Zone + Uploaded Private Documents */}
        <div
          className={`rag-dropzone ${dragging ? 'dragging' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFileUpload(e.dataTransfer.files?.[0] || null);
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              <UploadCloud size={15} color="var(--royal-indigo)" />
              <span>
                Drag &amp; drop a PDF, DOCX, or TXT document here for private vector indexing (max 5 MB).
              </span>
            </span>
            {pendingFilePreview && (
              <span className="badge badge-amber">
                {pendingFilePreview.name} ({pendingFilePreview.sizeKb} KB) · <StatusStageBadge status={pendingStage} />
              </span>
            )}
          </div>

          {documents.length > 0 && (
            <div className="rag-doc-list">
              {documents.map((doc) => {
                const checked = selectedDocIds.includes(doc.id);
                return (
                  <div key={doc.id} className={`rag-doc-chip ${checked ? 'selected' : ''}`}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={doc.status !== 'ready'}
                        onChange={() => toggleDocSelection(doc.id)}
                      />
                      <FileText size={14} color="var(--royal-indigo)" />
                      <span style={{ fontWeight: 600, fontSize: '0.82rem' }}>{doc.original_filename}</span>
                    </label>
                    <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                      {Math.ceil((doc.file_size_bytes || 0) / 1024)} KB • {doc.chunk_count} chunks
                    </span>
                    <StatusStageBadge status={doc.status} />
                    {doc.status === 'failed' && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ padding: '0.2rem 0.5rem', fontSize: '0.72rem' }}
                        onClick={() => handleRetryDocument(doc.id)}
                        title={doc.error_message || 'Retry indexing'}
                      >
                        <RefreshCw size={12} />
                        <span>Retry</span>
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-icon-subtle"
                      aria-label={`Remove ${doc.original_filename}`}
                      onClick={() => handleDeleteDocument(doc.id)}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Resume vs JD Comparison Panel */}
        {showJdPanel && (
          <div className="card card-pastel-peach" style={{ marginTop: '0.9rem', padding: '0.95rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
              <h3 style={{ margin: 0, fontSize: '0.95rem' }}>Resume &amp; Job Description Matcher</h3>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!selectedResumeId || !jdText.trim() || comparingJd}
                onClick={handleCompareJd}
              >
                <GitCompare size={14} />
                <span>{comparingJd ? 'Comparing...' : 'Run Resume vs JD Comparison'}</span>
              </button>
            </div>
            <textarea
              className="form-input"
              rows={3}
              placeholder="Paste target job description requirements here (also used automatically in Chat with Resume / Chat with Documents)..."
              value={jdText}
              onChange={(e) => setJdText(e.target.value)}
            />
            {jdComparison && (
              <div style={{ marginTop: '0.85rem' }}>
                <div className="alert-banner alert-info" style={{ marginBottom: '0.75rem' }}>
                  <strong>{jdComparison.resume_name}</strong> — Requirement Coverage:{' '}
                  <strong>{jdComparison.coverage_metrics?.coverage_percentage ?? 0}%</strong>{' '}
                  ({jdComparison.coverage_metrics?.matched_count ?? 0}/{jdComparison.coverage_metrics?.total_extracted_requirements ?? 0} extracted requirements).{' '}
                  <small>{jdComparison.coverage_metrics?.formula}</small>
                </div>
                <div className="report-grid-boxes" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.65rem' }}>
                  <div className="report-box report-box-mint">
                    <div className="report-box-label">Matched Skills</div>
                    <p style={{ margin: '0.35rem 0 0', fontSize: '0.82rem' }}>{jdComparison.matched_skills.join(', ') || 'None detected'}</p>
                  </div>
                  <div className="report-box report-box-rose">
                    <div className="report-box-label">Missing Requirements</div>
                    <p style={{ margin: '0.35rem 0 0', fontSize: '0.82rem' }}>{jdComparison.missing_skills.join(', ') || 'None detected'}</p>
                  </div>
                  <div className="report-box report-box-lavender">
                    <div className="report-box-label">Interview Prep Topics</div>
                    <p style={{ margin: '0.35rem 0 0', fontSize: '0.82rem' }}>{jdComparison.interview_preparation_topics.join(' • ') || 'N/A'}</p>
                  </div>
                  <div className="report-box report-box-amber">
                    <div className="report-box-label">Improvements</div>
                    <p style={{ margin: '0.35rem 0 0', fontSize: '0.82rem' }}>{jdComparison.improvement_recommendations.join(' • ') || 'N/A'}</p>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Main Split Workspace: Conversation Sidebar + Grounded Chat Area */}
      <div className={`rag-workspace ${showSidebar ? '' : 'rag-workspace--no-sidebar'}`}>
        {showSidebar && (
          <aside className="card card-pastel-lavender rag-conv-sidebar" aria-label="Conversations">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.65rem' }}>
              <strong style={{ fontSize: '0.86rem', color: 'var(--midnight-navy)' }}>Conversations</strong>
              <span className="badge badge-purple">{conversations.length}</span>
            </div>
            {conversations.length === 0 ? (
              <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', margin: 0 }}>
                No saved threads yet. Start asking a question below.
              </p>
            ) : (
              <ul className="rag-conv-list">
                {conversations.map((c) => {
                  const isActive = c.id === activeConvId;
                  return (
                    <li key={c.id} className={`rag-conv-item ${isActive ? 'active' : ''}`}>
                      {editingConvId === c.id ? (
                        <div style={{ display: 'flex', gap: '0.3rem', width: '100%' }}>
                          <input
                            type="text"
                            className="form-input"
                            style={{ padding: '0.25rem 0.4rem', fontSize: '0.8rem' }}
                            value={editingTitle}
                            onChange={(e) => setEditingTitle(e.target.value)}
                            onKeyDown={(e) => e.key === 'Enter' && handleRenameSave(c.id)}
                          />
                          <button type="button" className="btn btn-primary" style={{ padding: '0.2rem 0.45rem' }} onClick={() => handleRenameSave(c.id)}>
                            <Check size={12} />
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="rag-conv-select"
                            onClick={() => handleSelectConversation(c)}
                          >
                            <span className="rag-conv-title">{c.title}</span>
                            <span className="rag-conv-meta">{c.mode}</span>
                          </button>
                          <div className="rag-conv-actions">
                            <button
                              type="button"
                              className="btn-icon-subtle"
                              aria-label={`Rename ${c.title}`}
                              onClick={() => {
                                setEditingConvId(c.id);
                                setEditingTitle(c.title);
                              }}
                            >
                              <Pencil size={12} />
                            </button>
                            <button
                              type="button"
                              className="btn-icon-subtle"
                              aria-label={`Delete ${c.title}`}
                              onClick={() => handleDeleteConversation(c.id)}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </aside>
        )}

        <div className="card card-pastel-lavender" style={{ display: 'flex', flexDirection: 'column', minHeight: '480px', minWidth: 0 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.85rem' }}>
            {activeSuggestions.map((q) => (
              <button
                key={q}
                type="button"
                className="btn btn-secondary"
                style={{ fontSize: '0.78rem', padding: '0.38rem 0.72rem' }}
                onClick={() => sendMessage(q)}
                disabled={sending}
              >
                {q}
              </button>
            ))}
          </div>

          <div className="assistant-chat-box">
            {loading ? (
              <div role="status" aria-label="Loading conversation" aria-busy="true" style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                <SkeletonBlock width="68%" height="48px" radius="12px" />
                <SkeletonBlock width="82%" height="72px" radius="12px" />
              </div>
            ) : messages.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '2rem 1rem', color: 'var(--text-muted)' }}>
                <Bot size={28} color="var(--royal-indigo)" style={{ marginBottom: '0.5rem' }} />
                <p style={{ margin: 0, fontSize: '0.92rem' }}>
                  Select a mode above (<strong>{MODES.find((m) => m.id === mode)?.label}</strong>), attach documents or pick a resume, and ask grounded questions.
                </p>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.95rem' }}>
                {messages.map((m, idx) => {
                  const uniqueCitations = m.role === 'assistant' ? deduplicateCitations(m.citations) : [];
                  const details = m.retrieval_details;
                  const isLastAi = m.role === 'assistant' && idx === messages.length - 1;
                  return (
                    <div
                      key={m.id}
                      className={`assistant-message ${m.role === 'user' ? 'assistant-message-user' : 'assistant-message-ai'}`}
                    >
                      {m.role === 'user' ? (
                        <div style={{ whiteSpace: 'pre-wrap', fontSize: '0.92rem' }}>{m.message}</div>
                      ) : (
                        <>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', marginBottom: '0.4rem' }}>
                            <span className="badge badge-purple" style={{ fontSize: '0.7rem' }}>
                              {m.mode || mode} mode
                            </span>
                            <div style={{ display: 'flex', gap: '0.35rem' }}>
                              <button
                                type="button"
                                className="btn-icon-subtle"
                                aria-label="Copy response"
                                onClick={() => handleCopyMessage(m.id, m.message)}
                                title="Copy answer"
                              >
                                {copiedId === m.id ? <Check size={13} /> : <Copy size={13} />}
                              </button>
                              {isLastAi && (
                                <button
                                  type="button"
                                  className="btn-icon-subtle"
                                  aria-label="Regenerate response"
                                  onClick={handleRegenerateLast}
                                  disabled={sending}
                                  title="Regenerate response"
                                >
                                  <RefreshCw size={13} />
                                </button>
                              )}
                            </div>
                          </div>

                          <FormattedContent text={m.message} />

                          {uniqueCitations.length > 0 && (
                            <div className="assistant-citations">
                              <span className="assistant-citations-label">
                                Verified Retrieved Sources (chunk similarity, not answer confidence):
                              </span>
                              <div className="assistant-citations-list">
                                {uniqueCitations.map((c, cIdx) => {
                                  const key = c.chunk_uid || `${c.source_name}-${c.section_name || c.category}-${cIdx}`;
                                  const open = Boolean(expandedCitations[key]);
                                  const contextTag = [
                                    c.section_name || c.category,
                                    c.page_number ? `Page ${c.page_number}` : '',
                                  ]
                                    .filter(Boolean)
                                    .join(', ');
                                  return (
                                    <div key={key} className="rag-citation-card">
                                      <button
                                        type="button"
                                        className="rag-citation-trigger"
                                        onClick={() => handleInspectCitation(c)}
                                      >
                                        <span>
                                          [{c.ref_index || cIdx + 1}] {c.source_name} · {Math.round(c.similarity * 100)}% retrieval similarity
                                          {contextTag ? ` — ${contextTag}` : ''}
                                        </span>
                                        {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                                      </button>
                                      {open && (
                                        <div className="rag-citation-body">
                                          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                                            Chunk ID: <code>{c.chunk_uid || 'shared-kb'}</code> • Type: {c.source_type || 'knowledge_base'}
                                          </div>
                                          <p style={{ margin: 0, fontSize: '0.8rem', whiteSpace: 'pre-wrap' }}>
                                            {(c.chunk_uid && fullExcerptsByUid[c.chunk_uid]) || c.excerpt || 'Source snippet attached in retrieval context.'}
                                          </p>
                                        </div>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          )}

                          {details && (
                            <div className="rag-inspector">
                              <button
                                type="button"
                                className="rag-inspector-toggle"
                                onClick={() =>
                                  setExpandedInspectors((p) => ({ ...p, [m.id]: !p[m.id] }))
                                }
                              >
                                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
                                  <FileSearch size={13} />
                                  <span>
                                    Retrieval Details ({details.retrieved_chunks_count} chunks · {details.retrieval_duration_ms} ms)
                                  </span>
                                </span>
                                {expandedInspectors[m.id] ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                              </button>
                              {expandedInspectors[m.id] && (
                                <div className="rag-inspector-body">
                                  <div><strong>Mode:</strong> {details.mode}</div>
                                  {details.rewritten_query && (
                                    <div><strong>Retrieval Query:</strong> {details.rewritten_query}</div>
                                  )}
                                  <div><strong>Selected Docs:</strong> {(details.selected_documents || []).join(', ') || 'None'}</div>
                                  <div><strong>Context Sources:</strong> {(details.context_sources || []).join(', ') || 'None'}</div>
                                  <div><strong>Timing:</strong> Retrieval {details.retrieval_duration_ms} ms | Total {details.total_response_duration_ms} ms</div>
                                  {details.retrieval_backend && (
                                    <div>
                                      <strong>Retrieval Provider:</strong> <code>{details.retrieval_backend}</code>
                                      {details.embedding_dim ? ` (${details.embedding_dim}-d` : ''}
                                      {details.embedding_dim ? ` · ${details.is_semantic_embeddings === false ? 'Non-Semantic Fallback' : 'Semantic Embeddings Active'})` : ''}
                                      {details.fallback_active ? ' — Degraded Fallback Active' : ''}
                                    </div>
                                  )}
                                  {(details.retrieval_excerpts || []).length > 0 && (
                                    <div style={{ marginTop: '0.4rem' }}>
                                      <strong>Retrieved Chunks:</strong>
                                      <ul style={{ margin: '0.25rem 0 0 1rem', padding: 0 }}>
                                        {details.retrieval_excerpts.map((ex) => (
                                          <li key={ex.chunk_uid} style={{ marginBottom: '0.3rem' }}>
                                            <code>[{ex.ref_index}] {ex.document_name}</code>
                                            {ex.section_name ? ` (${ex.section_name})` : ''}
                                            {ex.page_number ? ` p.${ex.page_number}` : ''} — {Math.round(ex.similarity * 100)}%: {ex.excerpt}
                                          </li>
                                        ))}
                                      </ul>
                                    </div>
                                  )}
                                  <div style={{ marginTop: '0.35rem', color: 'var(--emerald-700, #047857)', display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                                    <ShieldCheck size={12} />
                                    <span>Private ownership filter &amp; citation grounding enforced server-side.</span>
                                  </div>
                                </div>
                              )}
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  );
                })}
                {sending && (
                  <div className="typing-indicator" role="status" aria-live="polite">
                    <div className="typing-dots" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </div>
                    <span>Retrieving document context &amp; generating grounded answer...</span>
                  </div>
                )}
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(question);
            }}
            className="assistant-form"
          >
            <input
              type="text"
              className="form-input"
              placeholder={
                mode === 'resume'
                  ? 'Ask a specific question about your selected resume...'
                  : mode === 'documents'
                    ? 'Ask about your uploaded documents or compare resume vs JD...'
                    : 'Ask about your resume, documents, interview prep, or career roadmap...'
              }
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={sending}
            />
            {sending ? (
              <button type="button" className="btn btn-secondary" onClick={handleStopGeneration}>
                <Square size={15} />
                <span>Stop</span>
              </button>
            ) : (
              <button type="submit" className="btn btn-primary" disabled={!question.trim()}>
                <Send size={16} />
                <span>Send</span>
              </button>
            )}
          </form>
          <p style={{ margin: '0.45rem 0 0', fontSize: '0.73rem', color: 'var(--text-muted)' }}>
            Privacy notice: Private documents are isolated per authenticated account (`user_id`), while relevant text excerpts are transmitted over HTTPS TLS to configured AI/embedding providers (GroqCloud LLM and, when enabled in cloud deployment, Hugging Face Inference) to generate grounded answers.
          </p>
        </div>
      </div>

      {showEvalPanel && <RagEvaluationPanel />}
    </div>
  );
}

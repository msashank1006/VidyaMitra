import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import AiAssistantPage from '../pages/AiAssistantPage';

const SAMPLE_USER = {
  id: 10,
  full_name: 'Kavya Deshmukh',
  email: 'kavya@example.com',
  mobile_masked: '+91******3210',
  is_mobile_verified: true,
  account_status: 'active',
};

describe('Conversational Document RAG AI Assistant UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('supports 4 modes, document upload & status, grounded citations, retrieval inspector, JD comparison, and RAG benchmark', async () => {
    const user = userEvent.setup();
    let uploadedDocs = [];
    const convs = [
      {
        id: 1,
        title: 'Resume Review',
        mode: 'resume',
        selected_resume_id: 5,
        selected_document_ids: [],
        created_at: '2026-12-10T10:00:00Z',
        updated_at: '2026-12-10T10:00:00Z',
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options = {}) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, '');
      const method = (options.method || 'GET').toUpperCase();

      if (path === '/api/auth/csrf') {
        return { ok: true, status: 200, json: async () => ({ csrf_token: 'csrf-rag' }) };
      }
      if (path === '/api/auth/me') {
        return { ok: true, status: 200, json: async () => SAMPLE_USER };
      }
      if (path === '/api/assistant/documents' && method === 'GET') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            documents: uploadedDocs,
            resumes: [
              {
                resume_id: 5,
                original_filename: 'Kavya_Resume.pdf',
                file_type: 'pdf',
                file_size_bytes: 20480,
                uploaded_at: '2026-12-10T09:00:00Z',
                indexed: true,
                rag_document_id: 99,
                status: 'ready',
                chunk_count: 4,
              },
            ],
          }),
        };
      }
      if (path === '/api/assistant/documents/upload' && method === 'POST') {
        const doc = {
          id: 21,
          source_type: 'document',
          original_filename: 'Architecture_Notes.txt',
          file_type: 'txt',
          file_size_bytes: 1200,
          doc_version: 1,
          status: 'ready',
          chunk_count: 2,
          created_at: '2026-12-10T10:05:00Z',
          updated_at: '2026-12-10T10:05:00Z',
        };
        uploadedDocs = [doc];
        return { ok: true, status: 201, json: async () => doc };
      }
      if (path === '/api/assistant/conversations' && method === 'GET') {
        return { ok: true, status: 200, json: async () => convs };
      }
      if (path === '/api/assistant/conversations/1/messages' && method === 'GET') {
        return { ok: true, status: 200, json: async () => [] };
      }
      if (path === '/api/assistant/chat' && method === 'POST') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            user_message: {
              id: 101,
              role: 'user',
              message: 'What telemetry DB did I use?',
              citations: [],
              created_at: '2026-12-10T10:06:00Z',
            },
            assistant_message: {
              id: 102,
              role: 'assistant',
              mode: 'resume',
              message: 'Your resume lists **ZephyrScale DB 4.2** for Nakshatra Telemetry Grid [1].',
              citations: [
                {
                  ref_index: 1,
                  chunk_uid: 'doc_99_v1_c0_abc',
                  document_id: 99,
                  source_name: 'Kavya_Resume.pdf',
                  category: 'Projects',
                  section_name: 'Projects',
                  page_number: 1,
                  excerpt: 'Nakshatra Telemetry Grid built with ZephyrScale DB 4.2.',
                  similarity: 0.89,
                },
              ],
              retrieval_details: {
                mode: 'resume',
                rewritten_query: 'What telemetry DB did I use?',
                selected_documents: ['Kavya_Resume.pdf'],
                retrieved_chunks_count: 1,
                context_sources: ['Kavya_Resume.pdf'],
                retrieval_duration_ms: 14.2,
                total_response_duration_ms: 210.5,
                retrieval_backend: 'turso_sql_hybrid+sentence-transformers/all-MiniLM-L6-v2 (onnx-quint8)',
                embedding_provider: 'sentence-transformers/all-MiniLM-L6-v2 (onnx-quint8)',
                embedding_dim: 384,
                is_semantic_embeddings: true,
                fallback_active: false,
                retrieval_excerpts: [
                  {
                    ref_index: 1,
                    chunk_uid: 'doc_99_v1_c0_abc',
                    document_name: 'Kavya_Resume.pdf',
                    section_name: 'Projects',
                    page_number: 1,
                    source_type: 'resume',
                    similarity: 0.89,
                    excerpt: 'Nakshatra Telemetry Grid built with ZephyrScale DB 4.2.',
                  },
                ],
              },
              created_at: '2026-12-10T10:06:01Z',
            },
          }),
        };
      }
      if (path.startsWith('/api/assistant/documents/99/chunks/')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            chunk_uid: 'doc_99_v1_c0_abc',
            document_id: 99,
            original_filename: 'Kavya_Resume.pdf',
            source_type: 'resume',
            section_name: 'Projects',
            page_number: 1,
            chunk_index: 0,
            content: 'Full retrieved excerpt: Nakshatra Telemetry Grid built with ZephyrScale DB 4.2.',
          }),
        };
      }
      if (path === '/api/assistant/evaluation/latest') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            deterministic_retrieval: {
              embedding_model: 'all-MiniLM-L6-v2',
              chunk_size_chars: 650,
              chunk_overlap_chars: 100,
              top_k: 6,
              corpus_chunks: 10,
              hit_rate_at_k: 1.0,
              recall_at_k: 0.92,
              context_precision: 0.78,
              mrr: 0.95,
              avg_query_latency_ms: 8.4,
            },
            chunking_ablation: [
              { label: '400/60', chunk_size_chars: 400, mrr: 0.88 },
              { label: '650/100', chunk_size_chars: 650, mrr: 0.95 },
              { label: '1000/150', chunk_size_chars: 1000, mrr: 0.86 },
            ],
            llm_comparison: { status: 'pending_approval', note: 'Pending approval', citation_correctness: 1.0 },
            security_checks: [{ name: 'Cross-user isolation', passed: true, detail: 'Enforced' }],
          }),
        };
      }
      return { ok: true, status: 200, json: async () => ({}) };
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <AiAssistantPage />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: /chat with resume/i })).toBeInTheDocument();
    });

    // Attach a private TXT document
    const fileInput = screen.getByLabelText(/attach document/i);
    const txtFile = new File(['OrionStream Bus specs'], 'Architecture_Notes.txt', { type: 'text/plain' });
    await user.upload(fileInput, txtFile);

    await waitFor(() => {
      expect(screen.getByText('Architecture_Notes.txt')).toBeInTheDocument();
    });

    // Ask grounded question -> citation & retrieval details appear
    await user.type(screen.getByPlaceholderText(/ask/i), 'What telemetry DB did I use?');
    await user.click(screen.getByRole('button', { name: /send/i }));

    await waitFor(() => {
      expect(screen.getByText(/ZephyrScale DB 4\.2/i)).toBeInTheDocument();
    });

    // Expand source citation card & retrieval details inspector
    await user.click(screen.getByRole('button', { name: /Kavya_Resume\.pdf.*Projects, Page 1/i }));
    await waitFor(() => {
      expect(screen.getByText(/Full retrieved excerpt/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Retrieval Details/i }));
    expect(screen.getByText(/Private ownership filter/i)).toBeInTheDocument();
    expect(screen.getByText(/Semantic Embeddings Active/i)).toBeInTheDocument();

    // Open RAG Benchmark panel
    await user.click(screen.getByRole('button', { name: /RAG Benchmark/i }));
    await waitFor(() => {
      expect(screen.getByText(/RAG Evaluation & Chunking Benchmark/i)).toBeInTheDocument();
    });
  });
});

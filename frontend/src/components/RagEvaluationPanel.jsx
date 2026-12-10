import { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Download, Play, RefreshCw } from 'lucide-react';
import {
  CHART_COLORS,
  CategoryBarChart,
} from './charts/AnalyticsCharts';
import {
  getLatestRagEvaluation,
  getRagEvaluationExportUrl,
  runRagEvaluation,
} from '../services/api';

export default function RagEvaluationPanel() {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    getLatestRagEvaluation()
      .then((data) => {
        if (active) setReport(data);
      })
      .catch((err) => {
        if (active) setError(err?.message || 'Evaluation analytics unavailable in this environment.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleRun = async (runLiveLlm = false) => {
    if (running) return;
    setError('');
    setRunning(true);
    try {
      const next = await runRagEvaluation({ runLiveLlm });
      setReport(next);
    } catch (err) {
      setError(err?.message || 'Unable to execute RAG evaluation.');
    } finally {
      setRunning(false);
    }
  };

  if (loading) {
    return (
      <div className="card card-pastel-sky" style={{ marginTop: '1rem' }}>
        <p style={{ margin: 0, color: 'var(--text-secondary)' }}>Loading anonymized synthetic RAG benchmark...</p>
      </div>
    );
  }

  if (error && !report) {
    return (
      <div role="alert" className="card alert-banner alert-warning" style={{ marginTop: '1rem' }}>
        {error}
      </div>
    );
  }

  if (!report) return null;

  const det = report.deterministic_retrieval || {};
  const before = report.retrieval_before_optimization || {};
  const prodFb = report.production_fallback_retrieval || {};
  const topKRows = report.top_k_comparison || [];
  const llm = report.llm_comparison || {};
  const ablation = report.chunking_ablation || [];
  const security = report.security_checks || [];
  const ds = report.dataset_summary || {};
  const ragas = llm.ragas || {};

  const retrievalMetricsData = [
    ...(before.context_precision !== undefined
      ? [{ label: 'Precision (Before)', value: Math.round(before.context_precision * 100), color: '#64748B' }]
      : []),
    { label: 'Precision (After)', value: Math.round((det.context_precision || 0) * 100), color: CHART_COLORS.indigo },
    { label: 'Recall@K', value: Math.round((det.recall_at_k || 0) * 100), color: CHART_COLORS.purple },
    { label: 'Hit Rate@K', value: Math.round((det.hit_rate_at_k || 0) * 100), color: CHART_COLORS.emerald },
    { label: 'MRR', value: Math.round((det.mrr || 0) * 100), color: CHART_COLORS.cyan },
    { label: 'Citation Acc', value: Math.round((llm.citation_correctness ?? 1) * 100), color: CHART_COLORS.navy },
  ];

  const hasLiveComparison =
    llm.status === 'completed' &&
    llm.baseline_answer_correctness !== null &&
    llm.rag_answer_correctness !== null;

  const correctnessChartData = hasLiveComparison
    ? [
        { label: 'Baseline LLM', value: Math.round(llm.baseline_answer_correctness * 100), color: CHART_COLORS.amber },
        { label: 'Document RAG', value: Math.round(llm.rag_answer_correctness * 100), color: CHART_COLORS.emerald },
      ]
    : [];

  const faithfulnessChartData = hasLiveComparison
    ? [
        { label: 'Baseline Faith.', value: Math.round((llm.baseline_faithfulness || 0) * 100), color: CHART_COLORS.rose },
        { label: 'RAG Faith.', value: Math.round((llm.rag_faithfulness || 0) * 100), color: CHART_COLORS.purple },
      ]
    : [];

  const latencyChartData = [
    { label: 'Avg Retrieval (ms)', value: Math.round(det.avg_query_latency_ms || 0), color: CHART_COLORS.cyan },
    ...(hasLiveComparison
      ? [
          { label: 'Baseline LLM (ms)', value: Math.round(llm.baseline_avg_latency_ms || 0), color: CHART_COLORS.amber },
          { label: 'RAG Total (ms)', value: Math.round(llm.rag_avg_latency_ms || 0), color: CHART_COLORS.indigo },
        ]
      : []),
  ];

  const ablationChartData = (topKRows.length ? topKRows : ablation).map((row) => ({
    label: row.label,
    value: Math.round(((topKRows.length ? row.context_precision : row.mrr) || 0) * 100),
    color: row.adaptive || row.chunk_size_chars === 650 ? CHART_COLORS.emerald : CHART_COLORS.purple,
  }));

  return (
    <section className="card card-pastel-sky" style={{ marginTop: '1.25rem' }} aria-label="RAG Evaluation Benchmarks">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
        <div>
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', marginBottom: '0.2rem' }}>
            <BarChart3 size={18} color="var(--royal-indigo)" />
            <span>RAG Evaluation &amp; Chunking Benchmark (Synthetic Non-PII Corpus)</span>
          </h2>
          <p style={{ margin: 0, fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
            Corpus: <strong>{ds.documents_count || 12} docs / {ds.cases_count || 45} cases</strong> • Embedder: <strong>{det.embedding_model}</strong> • Chunking: <strong>{det.chunk_size_chars}/{det.chunk_overlap_chars} chars</strong> • Adaptive Top-K: <strong>{det.top_k}</strong>
          </p>
          {prodFb.implementation && (
            <p style={{ margin: '0.2rem 0 0', fontSize: '0.78rem', color: 'var(--text-muted)' }}>
              Render Zero-ML Fallback (<code>{prodFb.implementation}</code>): Hit {Math.round((prodFb.hit_rate_at_k || 0) * 100)}% • Precision {Math.round((prodFb.context_precision || 0) * 100)}% • Recall {Math.round((prodFb.context_recall || 0) * 100)}%
            </p>
          )}
        </div>

        <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={() => handleRun(false)} disabled={running}>
            <RefreshCw size={14} />
            <span>{running ? 'Running...' : 'Re-run Retrieval Eval'}</span>
          </button>
          <button type="button" className="btn btn-primary" onClick={() => handleRun(true)} disabled={running}>
            <Play size={14} />
            <span>Run Live Baseline vs RAG</span>
          </button>
          <a href={getRagEvaluationExportUrl('csv')} className="btn btn-aurora-outline" download>
            <Download size={14} />
            <span>CSV</span>
          </a>
          <a href={getRagEvaluationExportUrl('json')} className="btn btn-aurora-outline" download>
            <Download size={14} />
            <span>JSON</span>
          </a>
        </div>
      </div>

      {error && (
        <div role="alert" className="alert-banner alert-error" style={{ marginBottom: '0.9rem' }}>
          {error}
        </div>
      )}

      <div className="grid-2" style={{ gap: '1rem', marginBottom: '1rem' }}>
        <CategoryBarChart
          title="Deterministic Retrieval Quality (%)"
          subtitle="Measured locally on synthetic fictional career & telemetry documents"
          badge={`${det.corpus_chunks || 0} chunks`}
          data={retrievalMetricsData}
          domainMax={100}
        />
        <CategoryBarChart
          title={topKRows.length ? 'Top-K Precision Optimization (%)' : 'Chunk Size / Overlap Ablation (MRR %)'}
          subtitle={topKRows.length ? 'Fixed k=6 before optimization vs Adaptive Hybrid k<=4' : 'Comparison across 400/60, 650/100, and 1000/150 character configs'}
          badge={topKRows.length ? 'Adaptive Hybrid k<=4' : 'Selected: 650/100'}
          data={ablationChartData}
          domainMax={100}
        />
      </div>

      {ragas.status === 'completed' && (
        <div className="report-grid-boxes" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.65rem', marginBottom: '1rem' }}>
          <div className="report-box report-box-sky">
            <div className="report-box-label">RAGAS Faithfulness</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700 }}>{ragas.faithfulness != null ? `${Math.round(ragas.faithfulness * 100)}%` : 'N/A'}</div>
          </div>
          <div className="report-box report-box-sky">
            <div className="report-box-label">RAGAS Answer Relevancy</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700 }}>{ragas.answer_relevancy != null ? `${Math.round(ragas.answer_relevancy * 100)}%` : 'N/A'}</div>
          </div>
          <div className="report-box report-box-sky">
            <div className="report-box-label">RAGAS Context Precision</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700 }}>{ragas.context_precision != null ? `${Math.round(ragas.context_precision * 100)}%` : 'N/A'}</div>
          </div>
          <div className="report-box report-box-sky">
            <div className="report-box-label">RAGAS Context Recall</div>
            <div style={{ fontSize: '1.15rem', fontWeight: 700 }}>{ragas.context_recall != null ? `${Math.round(ragas.context_recall * 100)}%` : 'N/A'}</div>
          </div>
        </div>
      )}

      <div className="grid-2" style={{ gap: '1rem', marginBottom: '1rem' }}>
        <CategoryBarChart
          title="Baseline LLM vs Document RAG Answer Correctness (%)"
          subtitle={hasLiveComparison ? 'Measured against synthetic ground-truth answers' : llm.note}
          badge={hasLiveComparison ? 'Live Verified' : 'Pending Approval'}
          data={correctnessChartData}
          empty={!hasLiveComparison}
          emptyMessage="Click 'Run Live Baseline vs RAG' to measure live GPT-OSS-120B comparison (uses billable API calls)."
          domainMax={100}
        />
        <CategoryBarChart
          title="Latency & Faithfulness Overview"
          subtitle={hasLiveComparison ? 'Measured retrieval & end-to-end LLM comparison' : 'Deterministic retrieval timing shown; LLM faithfulness pending live run'}
          badge={`${det.avg_query_latency_ms || 0} ms avg query`}
          data={hasLiveComparison ? faithfulnessChartData : latencyChartData}
        />
      </div>

      <div className="report-grid-boxes" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '0.75rem' }}>
        {security.map((chk) => (
          <div key={chk.name} className={`report-box ${chk.passed ? 'report-box-mint' : 'report-box-rose'}`}>
            <div className="report-box-label" style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
              <CheckCircle2 size={14} />
              <span>{chk.passed ? 'PASS' : 'FAIL'}: {chk.name}</span>
            </div>
            <p style={{ margin: '0.35rem 0 0', fontSize: '0.8rem' }}>{chk.detail}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

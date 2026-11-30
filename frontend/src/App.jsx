import { useState, useEffect, useRef, useCallback } from 'react';
import { renderMarkdown, formatDate } from './utils.js';

const API = 'http://localhost:8000';

// ── Pipeline stages ───────────────────────────────────────────────────────────
const STAGES = [
  { id: 'gatherer',    name: 'Gatherer',         icon: '🔍', desc: 'Web Search / PDF Parser' },
  { id: 'verifier',   name: 'Verifier',          icon: '✅', desc: 'Cross-checking claims' },
  { id: 'checkpoint', name: 'Human Checkpoint',  icon: '⏸', desc: 'Your review required' },
  { id: 'writer',     name: 'Writer',            icon: '📄', desc: 'Final report synthesis' },
];

// Derive pipeline stage statuses from threadData.status
function getPipelineStatus(status) {
  switch (status) {
    case 'running':
      return { gatherer: 'running', verifier: 'idle', checkpoint: 'idle', writer: 'idle' };
    case 'awaiting_approval':
      return { gatherer: 'done', verifier: 'done', checkpoint: 'active', writer: 'idle' };
    case 'completed':
      return { gatherer: 'done', verifier: 'done', checkpoint: 'done', writer: 'done' };
    case 'failed':
      return { gatherer: 'failed', verifier: 'idle', checkpoint: 'idle', writer: 'idle' };
    default:
      return {};
  }
}

// ── Quote Modal ───────────────────────────────────────────────────────────────
function QuoteModal({ quoteData, onClose }) {
  if (!quoteData) return null;

  const statusLabel = {
    verified: '✓ Exact Verbatim Match',
    verified_page_corrected: '⚡ Auto-Corrected Page Match',
    verified_fuzzy: '≈ Fuzzy Match (≥90% similarity)',
    unverified: '✗ Unverified in Document',
  }[quoteData.status] || quoteData.status;

  return (
    <div className="quote-modal-backdrop" onClick={onClose}>
      <div className="quote-modal-card" onClick={e => e.stopPropagation()}>
        <div className="quote-modal-header">
          <div className="quote-modal-title">
            <span>🔎</span> Citation Quote Inspector
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--text-muted)',
              fontSize: '1.2rem',
              cursor: 'pointer',
            }}
          >
            ✕
          </button>
        </div>

        <div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: 4 }}>
            Verbatim Quote from Document
          </div>
          <div className="quote-verbatim-box">
            "{quoteData.quote || 'No verbatim quote provided'}"
          </div>
        </div>

        <div className="quote-modal-meta">
          <div>
            <strong>Verification Status:</strong>{' '}
            <span className={`citation-badge ${quoteData.status}`}>
              {statusLabel}
            </span>
          </div>
          <div>
            <strong>Cited Page:</strong> Page {quoteData.page || '—'}
            {quoteData.original_page && quoteData.original_page !== quoteData.page && (
              <span style={{ color: '#fbbf24', marginLeft: 6 }}>
                (LLM originally claimed Page {quoteData.original_page} — auto-corrected)
              </span>
            )}
          </div>
          {quoteData.claim && (
            <div style={{ marginTop: 6, fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              <strong>Supporting Claim:</strong> {quoteData.claim}
            </div>
          )}
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
          <button className="approve-btn-primary" style={{ padding: '8px 18px', fontSize: '0.85rem' }} onClick={onClose}>
            Close Inspector
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Coverage Card ─────────────────────────────────────────────────────────────
function CoverageCard({ coverageReport }) {
  const [showTable, setShowTable] = useState(false);
  if (!coverageReport) return null;

  const sum = coverageReport.summary || {};
  const scanned = coverageReport.scanned_pages || [];
  const sections = coverageReport.sections || [];

  return (
    <div className="coverage-card">
      <div className="coverage-header">
        <div className="coverage-title">
          <span>📊</span> Exhaustive Document Coverage Report
        </div>
        <button
          onClick={() => setShowTable(v => !v)}
          style={{
            background: 'rgba(99,102,241,0.15)',
            border: '1px solid rgba(99,102,241,0.3)',
            borderRadius: 6,
            color: '#a5b4fc',
            padding: '4px 10px',
            fontSize: '0.75rem',
            cursor: 'pointer',
          }}
        >
          {showTable ? 'Hide Section Breakdown ▲' : 'Show Section Breakdown ▼'}
        </button>
      </div>

      {scanned.length > 0 && (
        <div className="scanned-warning">
          <span>⚠️</span>
          <span>
            <strong>{scanned.length} page(s) with no text layer detected</strong> (Pages: {scanned.join(', ')}) — likely scanned images without embedded text.
          </span>
        </div>
      )}

      <div className="coverage-stats-row">
        <div className="coverage-stat-box">
          <div className="coverage-stat-val">{sum.total_pages ?? '—'}</div>
          <div className="coverage-stat-lbl">Total Pages</div>
        </div>
        <div className="coverage-stat-box">
          <div className="coverage-stat-val">{sum.total_sections ?? '—'}</div>
          <div className="coverage-stat-lbl">Sections (N=4)</div>
        </div>
        <div className="coverage-stat-box">
          <div className="coverage-stat-val" style={{ color: '#34d399' }}>{sum.verified_facts ?? '—'}</div>
          <div className="coverage-stat-lbl">Verified Facts</div>
        </div>
        <div className="coverage-stat-box">
          <div className="coverage-stat-val" style={{ color: (sum.unverified_facts > 0 ? '#f87171' : 'var(--text-muted)') }}>
            {sum.unverified_facts ?? 0}
          </div>
          <div className="coverage-stat-lbl">Unverified</div>
        </div>
        <div className="coverage-stat-box">
          <div className="coverage-stat-val" style={{ color: scanned.length > 0 ? '#fbbf24' : 'var(--text-muted)' }}>
            {scanned.length}
          </div>
          <div className="coverage-stat-lbl">Scanned Pages</div>
        </div>
      </div>

      {showTable && sections.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="coverage-table">
            <thead>
              <tr>
                <th>Section</th>
                <th>Page Range</th>
                <th>Extracted</th>
                <th>Verified</th>
                <th>Unverified</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {sections.map((sec, idx) => (
                <tr key={sec.section_id || idx}>
                  <td>Section {idx + 1}</td>
                  <td>Pages {sec.page_range?.[0]}–{sec.page_range?.[1]}</td>
                  <td>{sec.facts_extracted}</td>
                  <td style={{ color: '#34d399' }}>{sec.facts_verified}</td>
                  <td style={{ color: sec.facts_unverified > 0 ? '#f87171' : 'inherit' }}>{sec.facts_unverified}</td>
                  <td>
                    <span className={`coverage-status-tag ${sec.status}`}>
                      {sec.status === 'ok' ? '✓ OK' : sec.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ── Checkpoint / HITL Review Panel ────────────────────────────────────────────
function CheckpointPanel({ verificationReport, editedFindings, setEditedFindings,
                           reviewerNotes, setReviewerNotes, onApprove, approving, sources = [],
                           coverageReport, unverifiedFacts = [], onAcceptUnverified }) {

  const [activeQuote, setActiveQuote] = useState(null);

  const addFinding = () => {
    const newItem = {
      id: `custom-${Date.now()}`,
      claim: '',
      source_id: 'manual',
      status: 'VERIFIED',
      confidence: 1.0,
      reason: 'Manually added by reviewer',
    };
    setEditedFindings(prev => [...prev, newItem]);
  };

  const removeFinding = (id) => {
    setEditedFindings(prev => prev.filter(f => f.id !== id));
  };

  const updateClaim = (id, value) => {
    setEditedFindings(prev => prev.map(f => f.id === id ? { ...f, claim: value } : f));
  };

  const statusBadgeClass = (status) => {
    if (status === 'VERIFIED') return 'status-badge verified';
    if (status === 'WEAK_EVIDENCE') return 'status-badge weak';
    return 'status-badge unsupported';
  };

  const confidencePct = (c) => {
    if (typeof c === 'number') return `${Math.round(c * 100)}%`;
    return '—';
  };

  const getSourceLabel = (finding) => {
    if (finding.source_title) {
      const clean = finding.source_title.replace(/^[0-9a-f-]{8,}_/i, '');
      return `📎 ${clean}`;
    }
    const srcId = finding.source_id;
    if (!srcId || srcId === 'manual') return '✏️ Manual';
    const idx = sources.findIndex(s => s.source_id === srcId);
    if (idx !== -1) {
      const src = sources[idx];
      const rawTitle = (src.title || '').replace(/^[0-9a-f-]{8,}_/i, '');
      return rawTitle ? `📎 ${rawTitle}` : `📎 Source #${idx + 1}`;
    }
    return `📎 Source`;
  };

  if (!verificationReport?.length && !editedFindings?.length) {
    return (
      <div className="empty-state">
        <div className="empty-icon">⏸</div>
        <p>No verification report available yet.</p>
      </div>
    );
  }

  return (
    <div className="checkpoint-panel fade-in">
      {/* Quote inspector modal */}
      {activeQuote && (
        <QuoteModal quoteData={activeQuote} onClose={() => setActiveQuote(null)} />
      )}

      {/* Coverage Card (shown for exhaustive mode) */}
      {coverageReport && <CoverageCard coverageReport={coverageReport} />}

      {/* Hero Action Card */}
      <div className="checkpoint-hero-card">
        <div className="checkpoint-hero-header">
          <div className="checkpoint-hero-title-group">
            <div className="checkpoint-hero-icon">📋</div>
            <div>
              <div className="checkpoint-hero-title">Step 3 of 4: Review Verified Findings</div>
              <p className="checkpoint-hero-desc">
                The agent verified <strong>{editedFindings.length} facts</strong> from your sources. Click <strong>Generate Final Report</strong> to synthesize them, or edit any claim below.
              </p>
            </div>
          </div>
          <button
            className="approve-btn-primary"
            onClick={onApprove}
            disabled={approving}
          >
            {approving
              ? <><span className="spin">⚙️</span> Synthesizing Report…</>
              : <>🚀 Generate Final Report Now</>}
          </button>
        </div>
      </div>

      {/* Findings list as clean cards */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {editedFindings.map((f, i) => (
          <div key={f.id || i} className="finding-card">
            <div className="finding-card-header">
              <div className="finding-badges">
                <span className={statusBadgeClass(f.status)}>
                  {f.status === 'VERIFIED' ? '✓ Verified' : f.status?.replace('_', ' ')}
                </span>
                <span className="source-id-badge">{getSourceLabel(f)}</span>

                {/* Exhaustive citation status badge (clickable to inspect verbatim quote) */}
                {f.citation_status && (
                  <button
                    type="button"
                    className={`citation-badge ${f.citation_status}`}
                    onClick={() => setActiveQuote({
                      quote: f.quote,
                      claim: f.claim,
                      page: f.page,
                      original_page: f.original_page,
                      status: f.citation_status,
                    })}
                    title="Click to inspect verbatim quote from PDF"
                  >
                    <span>🔍</span>
                    {f.citation_status === 'verified' && `p.${f.page} (verified quote)`}
                    {f.citation_status === 'verified_page_corrected' && `p.${f.page} (corrected from p.${f.original_page})`}
                    {f.citation_status === 'verified_fuzzy' && `p.${f.page} (fuzzy match)`}
                    {f.citation_status === 'unverified' && `p.${f.page || '?'} (unverified)`}
                  </button>
                )}

                {/* Legacy page badge (if no citation_status) */}
                {!f.citation_status && f.page != null && (
                  <span className="confidence-badge" style={{ background: 'rgba(99,102,241,0.12)', color: '#a5b4fc', borderColor: 'rgba(165,180,252,0.2)' }}>
                    p.{f.page}
                  </span>
                )}
                {f.rag_score != null && (
                  <span className="confidence-badge" style={{ background: 'rgba(139,92,246,0.12)', color: '#c4b5fd', borderColor: 'rgba(196,181,253,0.2)' }}>
                    🔍 {Math.round(f.rag_score * 100)}% sim
                  </span>
                )}
                {f.confidence != null && (
                  <span className="confidence-badge">{confidencePct(f.confidence)} match</span>
                )}
              </div>
              <button
                className="finding-remove-btn"
                onClick={() => removeFinding(f.id)}
                title="Remove finding"
              >
                ✕ Remove
              </button>
            </div>

            <textarea
              className="finding-edit-area"
              rows={2}
              value={f.claim}
              onChange={e => updateClaim(f.id, e.target.value)}
              placeholder="Finding statement…"
            />

            {f.reason && (
              <div className="finding-card-footer">
                <div className="finding-reason">
                  💬 {f.reason}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Add finding button */}
      <button className="add-finding-btn" onClick={addFinding}>
        ＋ Add Your Own Custom Finding
      </button>

      {/* Unverified Facts Section (excluded from report by default) */}
      {unverifiedFacts && unverifiedFacts.length > 0 && (
        <div className="unverified-section">
          <div className="unverified-header">
            <div className="unverified-title">
              <span>⚠️</span> Unverified Claims ({unverifiedFacts.length})
            </div>
            <span style={{ fontSize: '0.75rem', color: '#f87171' }}>
              Excluded from report by default. Review and accept manually if desired.
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {unverifiedFacts.map((uf, i) => (
              <div key={uf.id || i} className="unverified-item">
                <div className="unverified-claim">
                  <strong>p.{uf.page || '?'}:</strong> {uf.claim}
                  {uf.quote && (
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', fontStyle: 'italic', marginTop: 4 }}>
                      Claimed quote: "{uf.quote}"
                    </div>
                  )}
                </div>
                <button
                  className="accept-btn"
                  onClick={() => onAcceptUnverified && onAcceptUnverified(uf)}
                  title="Promote this claim into the final report"
                >
                  ✓ Accept into Report
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Reviewer notes */}
      <div style={{ marginTop: 14 }}>
        <label style={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--text-muted)', display: 'block', marginBottom: 8, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
          Optional Instructions for the Report Writer
        </label>
        <textarea
          className="reviewer-notes-area"
          rows={3}
          placeholder="e.g. 'Focus on business implications and summarize risks first.'"
          value={reviewerNotes}
          onChange={e => setReviewerNotes(e.target.value)}
        />
      </div>

      {/* Bottom approve button */}
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 12 }}>
        <button
          className="approve-btn-primary"
          style={{ width: '100%', justifyContent: 'center' }}
          onClick={onApprove}
          disabled={approving}
        >
          {approving
            ? <><span className="spin">⚙️</span> Writing Report with Gemini…</>
            : <>✅ Approve & Generate Final Report</>}
        </button>
      </div>
    </div>
  );
}
function PipelineCard({ stage, stageStatus }) {
  const st = stageStatus[stage.id] || 'idle';
  const isCheckpoint = stage.id === 'checkpoint';
  const isActive = st === 'active';

  return (
    <div className={`agent-card ${stage.id} ${
      st === 'running' ? 'active' : 
      st === 'done' ? 'done' : 
      isActive ? 'checkpoint-active' : ''
    }`}>
      <div className={`agent-icon ${stage.id}`}>
        {st === 'running' ? <span className="spin">⚙️</span> : 
         isActive ? <span className="pulse-icon">{stage.icon}</span> :
         stage.icon}
      </div>
      <div className="agent-name">{stage.name}</div>
      <div className="agent-status-text">
        {st === 'idle'    ? stage.desc     : ''}
        {st === 'running' ? 'Working…'    : ''}
        {st === 'done'    ? '✓ Complete'  : ''}
        {isActive         ? '⚡ Awaiting your review' : ''}
        {st === 'failed'  ? '✗ Failed'   : ''}
      </div>
    </div>
  );
}

// ── Checkpoint / HITL Review Panel ────────────────────────────────────────────


// ── Plan tab ──────────────────────────────────────────────────────────────────
function PlanTab({ plan }) {
  if (!plan) return <div className="empty-state"><div className="empty-icon">🧩</div><p>No plan available yet.</p></div>;
  return (
    <div className="fade-in">
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header">
          <div className="card-icon" style={{ background: 'rgba(165,180,252,0.15)', color: '#a5b4fc' }}>🎯</div>
          <div className="card-title">Refined Research Topic</div>
        </div>
        <p style={{ fontSize: '1.05rem', color: 'var(--text-primary)', fontWeight: 600 }}>
          {plan.refined_topic || plan.topic || JSON.stringify(plan).slice(0, 120)}
        </p>
      </div>

      <div className="plan-grid">
        {plan.sub_queries?.length > 0 && (
          <div className="card">
            <div className="card-header">
              <div className="card-icon" style={{ background: 'rgba(103,232,249,0.12)', color: '#67e8f9' }}>🔍</div>
              <div className="card-title">Sub-Queries ({plan.sub_queries.length})</div>
            </div>
            <ul className="finding-list">
              {plan.sub_queries.map((q, i) => (
                <li key={i} className="finding-item"><span>→</span> {q}</li>
              ))}
            </ul>
          </div>
        )}

        {(plan.research_angles?.length > 0 || plan.key_aspects?.length > 0) && (
          <div className="card">
            <div className="card-header">
              <div className="card-icon" style={{ background: 'rgba(134,239,172,0.12)', color: '#86efac' }}>🔬</div>
              <div className="card-title">Research Angles</div>
            </div>
            <div className="tag-list" style={{ marginBottom: 16 }}>
              {(plan.research_angles || []).map((a, i) => <span key={i} className="tag">📐 {a}</span>)}
            </div>
            {plan.key_aspects?.length > 0 && (
              <>
                <div className="card-title" style={{ fontSize: '0.82rem', marginBottom: 8 }}>Key Aspects</div>
                <div className="tag-list">
                  {plan.key_aspects.map((a, i) => <span key={i} className="tag" style={{ background: 'rgba(6,182,212,0.08)', color: '#67e8f9', borderColor: 'rgba(103,232,249,0.2)' }}>◆ {a}</span>)}
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {plan.expected_report_sections?.length > 0 && (
        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(249,168,212,0.12)', color: '#f9a8d4' }}>📑</div>
            <div className="card-title">Planned Report Sections</div>
          </div>
          <div className="tag-list">
            {plan.expected_report_sections.map((s, i) => (
              <span key={i} className="tag" style={{ background: 'rgba(249,168,212,0.08)', color: '#f9a8d4', borderColor: 'rgba(249,168,212,0.2)' }}>
                {i + 1}. {s}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Sources tab ───────────────────────────────────────────────────────────────
function SourcesTab({ sources, mode }) {
  if (!sources?.length) return <div className="empty-state"><div className="empty-icon">🌐</div><p>No sources collected yet.</p></div>;

  const isDoc = mode === 'document';

  return (
    <div className="fade-in">
      <div className="stat-row" style={{ marginBottom: 20 }}>
        <div className="stat-card"><div className="stat-value">{sources.length}</div><div className="stat-label">Total Sources</div></div>
        {!isDoc && (
          <div className="stat-card">
            <div className="stat-value">
              {new Set(sources.map(s => { try { return new URL(s.url || 'http://x').hostname; } catch { return 'local'; } })).size}
            </div>
            <div className="stat-label">Unique Domains</div>
          </div>
        )}
        <div className="stat-card"><div className="stat-value">{isDoc ? '📄 Doc' : 'Web'}</div><div className="stat-label">Source Type</div></div>
      </div>

      <div className="sources-grid">
        {sources.map((s, i) => {
          if (isDoc) {
            return (
              <div key={i} className="source-card">
                <div className="source-title">{s.title || `Page ${s.page || i + 1}`}</div>
                {s.page != null && <div className="source-url">📄 Page {s.page}</div>}
                {s.content && <div className="source-preview">{s.content.slice(0, 120)}…</div>}
              </div>
            );
          }
          let hostname = '';
          try { hostname = new URL(s.url).hostname; } catch {}
          return (
            <a key={i} href={s.url} target="_blank" rel="noopener noreferrer" className="source-card">
              <div className="source-title">{s.title || 'Untitled Source'}</div>
              <div className="source-url">🌐 {hostname}</div>
            </a>
          );
        })}
      </div>
    </div>
  );
}

// ── Report tab ────────────────────────────────────────────────────────────────
function ReportTab({ finalReport, threadId }) {
  const [copied, setCopied] = useState(false);

  const copyReport = () => {
    navigator.clipboard.writeText(finalReport || '');
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const downloadReport = () => {
    const blob = new Blob([finalReport], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `report-${threadId?.slice(0, 8) || 'download'}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!finalReport) return <div className="empty-state"><div className="empty-icon">📄</div><p>Report not generated yet. Approve findings to continue.</p></div>;

  return (
    <div className="fade-in">
      <div className="report-toolbar">
        <button className="copy-btn" onClick={copyReport}>
          {copied ? '✓ Copied!' : '📋 Copy Markdown'}
        </button>
        <button className="download-btn" onClick={downloadReport}>
          ⬇ Download .md
        </button>
      </div>
      <div className="report-container">
        <div
          className="report-markdown"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(finalReport) }}
        />
      </div>
    </div>
  );
}

// ── Dropzone ──────────────────────────────────────────────────────────────────
function Dropzone({ file, setFile }) {
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef(null);

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    const dropped = e.dataTransfer.files[0];
    if (dropped) setFile(dropped);
  };

  return (
    <div
      className={`dropzone ${dragOver ? 'drag-over' : ''}`}
      onDragOver={e => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.txt,.md"
        style={{ display: 'none' }}
        onChange={e => setFile(e.target.files[0])}
      />
      {file
        ? <><span style={{ fontSize: '1.2rem' }}>📎</span> <strong>{file.name}</strong> <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>({(file.size / 1024).toFixed(1)} KB)</span></>
        : <><span style={{ fontSize: '1.4rem' }}>📂</span> Drop <strong>.pdf</strong> or <strong>.txt</strong> here, or <u>click to browse</u></>
      }
    </div>
  );
}

// ── Main App ──────────────────────────────────────────────────────────────────
export default function App() {
  // Input state
  const [mode, setMode]           = useState('research');   // 'research' | 'document'
  const [docMode, setDocMode]     = useState('rag');        // 'rag' | 'exhaustive'
  const [topic, setTopic]         = useState('');
  const [file, setFile]           = useState(null);
  const [geminiKey, setGeminiKey] = useState('');
  const [tavilyKey, setTavilyKey] = useState('');
  const [showKeys, setShowKeys]   = useState(false);

  // Thread state
  const [threadId, setThreadId]     = useState(null);
  const [threadData, setThreadData] = useState(null);
  const [threads, setThreads]       = useState([]);    // sidebar list

  // UI state
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]           = useState('');
  const [activeTab, setActiveTab]   = useState('plan');

  // HITL state
  const [editedFindings, setEditedFindings] = useState([]);
  const [unverifiedList, setUnverifiedList] = useState([]);
  const [reviewerNotes, setReviewerNotes]   = useState('');
  const [approving, setApproving]           = useState(false);

  const pollRef = useRef(null);

  // Derived values
  const rawSources       = threadData?.raw_sources || [];
  const verificationRpt  = threadData?.verification_report || [];
  const finalReport      = threadData?.final_report || null;
  const plan             = threadData?.plan || null;
  const status           = threadData?.status;
  const isRunning        = status === 'running';
  const isAwaiting       = status === 'awaiting_approval';
  const isCompleted      = status === 'completed';
  const isFailed         = status === 'failed';
  const ragEnabled       = threadData?.rag_enabled || false;
  const ragChunkCount    = threadData?.rag_chunk_count || 0;
  const isExhaustive     = threadData?.mode === 'exhaustive' || threadData?.doc_mode === 'exhaustive';
  const coverageReport   = threadData?.coverage_report || null;

  const stageStatus = getPipelineStatus(status);

  const TABS = [
    { id: 'plan',       icon: '🧠', label: 'Research Plan',                show: !!plan },
    { id: 'sources',    icon: '🌐', label: `Sources (${rawSources.length})`, show: rawSources.length > 0 },
    { id: 'checkpoint', icon: '⏸', label: 'Review Findings',              show: isAwaiting || isCompleted },
    { id: 'report',     icon: '📄', label: 'Full Report',                  show: !!finalReport },
  ].filter(t => t.show);

  // ── Polling ────────────────────────────────────────────────────────────────
  const pollThread = useCallback(async (id) => {
    try {
      const res  = await fetch(`${API}/api/status/${id}`);
      const data = await res.json();
      setThreadData(data);
      setThreads(prev => prev.map(t => t.thread_id === id ? { ...t, status: data.status } : t));

      if (data.status === 'awaiting_approval') {
        const trusted = data.verification_report?.filter(f => f.citation_status !== 'unverified') || data.verification_report || [];
        const untrusted = data.unverified_facts || data.verification_report?.filter(f => f.citation_status === 'unverified') || [];
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('checkpoint');
      } else if (data.status === 'completed') {
        setActiveTab(data.final_report ? 'report' : 'checkpoint');
      }

      if (data.status === 'running') {
        pollRef.current = setTimeout(() => pollThread(id), 2500);
      } else {
        clearTimeout(pollRef.current);
      }
    } catch (e) {
      console.error('Poll error', e);
    }
  }, []);

  // Load thread list on mount
  useEffect(() => {
    fetch(`${API}/api/threads`)
      .then(r => r.json())
      .then(data => setThreads(Array.isArray(data) ? data : []))
      .catch(() => {});
  }, []);

  // Cleanup on unmount
  useEffect(() => () => clearTimeout(pollRef.current), []);

  const handleAcceptUnverified = (fact) => {
    const accepted = {
      ...fact,
      status: 'VERIFIED',
      confidence: 0.90,
      reason: 'Manually verified and accepted by reviewer.',
      citation_status: 'verified',
    };
    setEditedFindings(prev => [...prev, accepted]);
    setUnverifiedList(prev => prev.filter(f => (f.id || f.claim) !== (fact.id || fact.claim)));
  };

  // ── Submit ─────────────────────────────────────────────────────────────────
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting || isRunning) return;
    if (mode === 'research' && !topic.trim()) return;
    if (mode === 'document' && !file) return;

    if (mode === 'document' && file && file.size > 50 * 1024 * 1024) {
      setError('File exceeds the 50 MB upload limit. Please select a smaller PDF.');
      return;
    }

    setError('');
    setSubmitting(true);
    setThreadData(null);
    setEditedFindings([]);
    setUnverifiedList([]);
    setReviewerNotes('');
    setActiveTab('plan');
    clearTimeout(pollRef.current);

    try {
      let res, data;

      if (mode === 'research') {
        res = await fetch(`${API}/api/start-research`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            topic: topic.trim(),
            llm_provider: 'gemini',
            api_key: geminiKey || undefined,
            tavily_api_key: tavilyKey || undefined,
          }),
        });
      } else {
        const form = new FormData();
        form.append('file', file);
        form.append('doc_mode', docMode);
        if (geminiKey)  form.append('api_key', geminiKey);
        if (tavilyKey)  form.append('tavily_api_key', tavilyKey);
        form.append('llm_provider', 'gemini');
        res = await fetch(`${API}/api/start-document`, { method: 'POST', body: form });
      }

      data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      const tid = data.thread_id;
      setThreadId(tid);
      setThreadData(data);
      setThreads(prev => [{ thread_id: tid, status: data.status }, ...prev.filter(t => t.thread_id !== tid)]);

      if (data.status === 'awaiting_approval') {
        const trusted = data.verification_report?.filter(f => f.citation_status !== 'unverified') || data.verification_report || [];
        const untrusted = data.unverified_facts || data.verification_report?.filter(f => f.citation_status === 'unverified') || [];
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('checkpoint');
      } else if (data.status === 'running') {
        pollRef.current = setTimeout(() => pollThread(tid), 2500);
      } else if (data.status === 'completed') {
        setActiveTab(data.final_report ? 'report' : 'checkpoint');
      }
    } catch (err) {
      setError(err.message || 'Failed to connect to backend. Is it running on port 8000?');
    } finally {
      setSubmitting(false);
    }
  };

  // ── Approve ────────────────────────────────────────────────────────────────
  const handleApprove = async () => {
    if (approving) return;
    setApproving(true);
    try {
      const res = await fetch(`${API}/api/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          thread_id: threadId,
          edited_findings: editedFindings,
          reviewer_notes: reviewerNotes,
          is_approved: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setThreadData(data);
      setThreads(prev => prev.map(t => t.thread_id === threadId ? { ...t, status: data.status } : t));
      setActiveTab('report');
    } catch (err) {
      setError(err.message || 'Approval failed.');
    } finally {
      setApproving(false);
    }
  };

  // ── Load thread from sidebar ───────────────────────────────────────────────
  const selectThread = async (tid) => {
    clearTimeout(pollRef.current);
    setThreadId(tid);
    setThreadData(null);
    setEditedFindings([]);
    setUnverifiedList([]);
    setReviewerNotes('');
    setActiveTab('plan');
    setError('');
    try {
      const res  = await fetch(`${API}/api/status/${tid}`);
      const data = await res.json();
      setThreadData(data);
      if (data.status === 'awaiting_approval') {
        const trusted = data.verification_report?.filter(f => f.citation_status !== 'unverified') || data.verification_report || [];
        const untrusted = data.unverified_facts || data.verification_report?.filter(f => f.citation_status === 'unverified') || [];
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('checkpoint');
      } else if (data.status === 'completed') {
        setActiveTab(data.final_report ? 'report' : 'checkpoint');
      } else if (data.status === 'running') {
        pollRef.current = setTimeout(() => pollThread(tid), 2500);
      }
    } catch (e) {
      setError('Failed to load thread.');
    }
  };

  const hasContent = threadData || threads.length > 0;

  return (
    <div className="app">
      {/* Header */}
      <header className="header">
        <div className="header-logo">
          <div className="logo-icon">🔬</div>
          <span>ResearchMind</span>
        </div>
        <div className="header-badge">
          <span className="dot" />
          LangGraph · 4-Stage Pipeline
        </div>
      </header>

      {/* Main */}
      <main className="main">
        {/* Hero */}
        <section className="hero">
          <div className="hero-eyebrow">✨ Powered by Gemini · LangGraph Multi-Agent Pipeline</div>
          <h1>
            Research with <span className="gradient-text">AI + Human Review</span>
          </h1>
          <p>
            Gather from the web or your documents, verify every claim, review before publish, and get a polished report.
          </p>

          <div className="agent-pills">
            {STAGES.map(s => (
              <div key={s.id} className={`agent-pill ${s.id}`}>
                {s.icon} {s.name}
              </div>
            ))}
          </div>
        </section>

        {/* Search / Upload form */}
        <section className="search-section" id="search-section">
          {/* Mode toggle */}
          <div className="mode-toggle">
            <button
              type="button"
              className={mode === 'research' ? 'active' : ''}
              onClick={() => { setMode('research'); setFile(null); }}
            >
              🌐 Web Research
            </button>
            <button
              type="button"
              className={mode === 'document' ? 'active' : ''}
              onClick={() => setMode('document')}
            >
              📄 Document Intelligence
            </button>
          </div>

          <form onSubmit={handleSubmit}>
            {mode === 'research' ? (
              <div className="search-box">
                <div className="search-input-wrapper">
                  <span className="search-icon">🔭</span>
                  <input
                    id="research-topic-input"
                    className="search-input"
                    type="text"
                    placeholder="e.g. 'The future of quantum computing in cryptography'…"
                    value={topic}
                    onChange={e => setTopic(e.target.value)}
                    disabled={submitting || isRunning}
                    autoFocus
                  />
                </div>
                <button
                  id="start-research-btn"
                  className="search-btn"
                  type="submit"
                  disabled={submitting || isRunning || !topic.trim()}
                >
                  {submitting || isRunning
                    ? <><span className="spin">⚙️</span> Researching…</>
                    : <> 🚀 Research</>}
                </button>
              </div>
            ) : (
              <>
                <div className="search-box document-mode">
                  <Dropzone file={file} setFile={setFile} />
                  <button
                    className="search-btn"
                    type="submit"
                    disabled={submitting || isRunning || !file}
                  >
                    {submitting || isRunning
                      ? <><span className="spin">⚙️</span> Analysing…</>
                      : <> 📤 Analyse Document</>}
                  </button>
                </div>

                <div className="doc-mode-selector">
                  <label className={`doc-mode-option ${docMode === 'rag' ? 'active' : ''}`}>
                    <input
                      type="radio"
                      name="docMode"
                      value="rag"
                      checked={docMode === 'rag'}
                      onChange={() => setDocMode('rag')}
                    />
                    <div>
                      <div className="doc-mode-title">⚡ Fast RAG Search</div>
                      <div className="doc-mode-desc">Retrieves top semantic chunks via ChromaDB</div>
                    </div>
                  </label>
                  <label className={`doc-mode-option ${docMode === 'exhaustive' ? 'active' : ''}`}>
                    <input
                      type="radio"
                      name="docMode"
                      value="exhaustive"
                      checked={docMode === 'exhaustive'}
                      onChange={() => setDocMode('exhaustive')}
                    />
                    <div>
                      <div className="doc-mode-title">📖 Exhaustive Document Review</div>
                      <div className="doc-mode-desc">100% page coverage, verified citations & section audit</div>
                    </div>
                  </label>
                </div>
              </>
            )}

            {/* API key toggle */}
            <div className="api-keys-section">
              <button type="button" className="api-keys-toggle" onClick={() => setShowKeys(v => !v)}>
                🔑 {showKeys ? 'Hide' : 'Configure'} API Keys {showKeys ? '▲' : '▼'}
              </button>
              {showKeys && (
                <div className="api-keys-fields">
                  <div className="api-key-field">
                    <label htmlFor="gemini-key-input">Gemini API Key</label>
                    <input
                      id="gemini-key-input"
                      className="api-key-input"
                      type="password"
                      placeholder="AIzaSy… (leave blank to use .env)"
                      value={geminiKey}
                      onChange={e => setGeminiKey(e.target.value)}
                    />
                  </div>
                  <div className="api-key-field">
                    <label htmlFor="tavily-key-input">Tavily API Key</label>
                    <input
                      id="tavily-key-input"
                      className="api-key-input"
                      type="password"
                      placeholder="tvly-… (leave blank to use .env)"
                      value={tavilyKey}
                      onChange={e => setTavilyKey(e.target.value)}
                    />
                  </div>
                </div>
              )}
            </div>
          </form>

          {error && (
            <div className="error-banner" style={{ marginTop: 16 }}>
              ⚠️ {error}
            </div>
          )}
        </section>

        {/* Layout with sidebar */}
        {hasContent && (
          <div className="layout-with-sidebar">
            {/* Main content */}
            <div>
              {/* Pipeline progress */}
              {threadData && (
                <section className="pipeline-section fade-in">
                  <div className="section-title">
                    {isRunning     ? '⚙️ Pipeline Running…'          : ''}
                    {isAwaiting    ? '⏸ Awaiting Your Review'         : ''}
                    {isCompleted   ? '✅ Pipeline Complete'           : ''}
                    {isFailed      ? '❌ Pipeline Failed'             : ''}
                  </div>
                  <div className="pipeline-grid">
                    {STAGES.map(s => <PipelineCard key={s.id} stage={s} stageStatus={stageStatus} />)}
                  </div>

                  {/* RAG badge — shown for document mode when RAG is active */}
                  {ragEnabled && (
                    <div style={{
                      marginTop: 14,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 8,
                      background: 'rgba(139,92,246,0.12)',
                      border: '1px solid rgba(139,92,246,0.35)',
                      borderRadius: 8,
                      padding: '6px 14px',
                      fontSize: 13,
                      color: '#c4b5fd',
                    }}>
                      🔍 <strong>RAG Active</strong> — Document indexed into ChromaDB
                      ({ragChunkCount} chunks · all-MiniLM-L6-v2 embeddings · semantic retrieval)
                    </div>
                  )}

                  {/* Exhaustive Mode badge */}
                  {isExhaustive && (
                    <div style={{
                      marginTop: 14,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 8,
                      background: 'rgba(99,102,241,0.12)',
                      border: '1px solid rgba(99,102,241,0.35)',
                      borderRadius: 8,
                      padding: '6px 14px',
                      fontSize: 13,
                      color: '#a5b4fc',
                    }}>
                      📖 <strong>Exhaustive Review Active</strong> — 100% Page Coverage · Citation Verification · Section Audit
                    </div>
                  )}

                  {isFailed && threadData.error && (
                    <div className="error-banner" style={{ marginTop: 16 }}>
                      ❌ {threadData.error}
                    </div>
                  )}
                </section>
              )}

              {/* Tabs — show when any tab has content */}
              {(threadData && TABS.length > 0) && (
                <section className="results-section slide-up">
                  <div className="tabs">
                    {TABS.map(tab => (
                      <button
                        key={tab.id}
                        id={`tab-${tab.id}`}
                        className={`tab-btn ${activeTab === tab.id ? 'active' : ''} ${tab.id === 'checkpoint' && isAwaiting ? 'tab-checkpoint-active' : ''}`}
                        onClick={() => setActiveTab(tab.id)}
                      >
                        {tab.icon} {tab.label}
                      </button>
                    ))}
                  </div>

                  <div className="tab-content">
                    {activeTab === 'plan' && <PlanTab plan={plan} />}
                    {activeTab === 'sources' && <SourcesTab sources={rawSources} mode={threadData?.mode} />}
                    {activeTab === 'checkpoint' && (
                      isCompleted && finalReport
                        ? (
                          <div className="fade-in">
                            <div className="card" style={{ marginBottom: 16, borderColor: 'rgba(16,185,129,0.4)' }}>
                              <div className="card-header">
                                <div className="card-icon" style={{ background: 'rgba(16,185,129,0.15)', color: '#10b981' }}>✅</div>
                                <div className="card-title">Checkpoint Approved</div>
                              </div>
                              <p style={{ fontSize: '0.88rem', color: 'var(--text-secondary)', marginBottom: 0 }}>
                                {verificationRpt.length} findings were approved. See the Full Report tab.
                              </p>
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                              {verificationRpt.map((f, i) => (
                                <div key={i} className="finding-row" style={{ opacity: 0.75 }}>
                                  <div className="finding-badges">
                                    <span className={f.status === 'VERIFIED' ? 'status-badge verified' : f.status === 'WEAK_EVIDENCE' ? 'status-badge weak' : 'status-badge unsupported'}>
                                      {f.status?.replace('_', ' ')}
                                    </span>
                                  </div>
                                  <div style={{ flex: 1, fontSize: '0.88rem', color: 'var(--text-secondary)' }}>{f.claim}</div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )
                        : (
                          <CheckpointPanel
                            verificationReport={verificationRpt}
                            editedFindings={editedFindings}
                            setEditedFindings={setEditedFindings}
                            reviewerNotes={reviewerNotes}
                            setReviewerNotes={setReviewerNotes}
                            onApprove={handleApprove}
                            approving={approving}
                            sources={rawSources}
                            coverageReport={coverageReport}
                            unverifiedFacts={unverifiedList}
                            onAcceptUnverified={handleAcceptUnverified}
                          />
                        )
                    )}
                    {activeTab === 'report' && <ReportTab finalReport={finalReport} threadId={threadId} />}
                  </div>
                </section>
              )}
            </div>

            {/* Sidebar */}
            <aside className="sidebar">
              <div className="sidebar-title">📚 Thread History</div>
              {threads.length === 0 && (
                <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>No threads yet.</div>
              )}
              {threads.map(t => (
                <div
                  key={t.thread_id}
                  className={`job-item ${t.thread_id === threadId ? 'active' : ''}`}
                  onClick={() => selectThread(t.thread_id)}
                >
                  <div className="job-topic" title={t.thread_id}>
                    {t.query_or_filename
                      ? (t.query_or_filename.length > 40 ? t.query_or_filename.slice(0, 40) + '…' : t.query_or_filename)
                      : t.thread_id.slice(0, 16) + '…'}
                  </div>
                  <div className="job-meta">
                    <span className={`status-dot ${t.status}`} />
                    <span className={`status-badge-pill ${t.status === 'awaiting_approval' ? 'awaiting' : t.status === 'completed' ? 'completed' : ''}`}>
                      {t.status === 'awaiting_approval' ? '⏸ review' : t.status}
                    </span>
                  </div>
                </div>
              ))}
            </aside>
          </div>
        )}

        {/* Empty state */}
        {!hasContent && (
          <div className="empty-state fade-in">
            <div className="empty-icon">🔬</div>
            <h3 style={{ color: 'var(--text-primary)', marginBottom: 8 }}>Ready to research</h3>
            <p>Enter any topic above or upload a document to start the 4-stage LangGraph pipeline.</p>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="footer">
        Built with <span>ResearchMind</span> · Gatherer → Verifier → ⏸ Human Checkpoint → Writer
      </footer>
    </div>
  );
}

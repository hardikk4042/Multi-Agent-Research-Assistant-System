import React, { useState, useEffect, useRef, useCallback } from 'react';
import { renderMarkdown } from './utils';

const API = 'http://localhost:8000';

// ── SVG Icons (Consistent Stroke Style) ──────────────────────────────────────
function IconGlobe({ className = '', size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <circle cx="12" cy="12" r="10" />
      <line x1="2" y1="12" x2="22" y2="12" />
      <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
    </svg>
  );
}

function IconDocument({ className = '', size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="16" y1="13" x2="8" y2="13" />
      <line x1="16" y1="17" x2="8" y2="17" />
      <polyline points="10 9 9 9 8 9" />
    </svg>
  );
}

function IconCheck({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#166534" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="20 6 9 17 4 12" />
    </svg>
  );
}

function IconQueuedCircle({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#94a3b8" strokeWidth="2">
      <circle cx="12" cy="12" r="9" strokeDasharray="3 3" />
    </svg>
  );
}

function IconFailedCross({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#991b1b" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <line x1="18" y1="6" x2="6" y2="18" />
      <line x1="6" y1="6" x2="18" y2="18" />
    </svg>
  );
}

function IconArrowRight({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <line x1="5" y1="12" x2="19" y2="12" />
      <polyline points="12 5 19 12 12 19" />
    </svg>
  );
}

function IconArrowLeft({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <line x1="19" y1="12" x2="5" y2="12" />
      <polyline points="12 19 5 12 12 5" />
    </svg>
  );
}

// ── Quote Inspector Modal ───────────────────────────────────────────────────
function QuoteModal({ quoteData, onClose }) {
  if (!quoteData) return null;

  const statusLabel = {
    verified: 'Confirmed',
    verified_page_corrected: 'Page corrected',
    verified_fuzzy: 'Close match',
    unverified: 'Not found in document',
  }[quoteData.status] || quoteData.status;

  const badgeClass =
    quoteData.status === 'verified'
      ? 'confirmed'
      : quoteData.status === 'verified_page_corrected'
      ? 'corrected'
      : quoteData.status === 'verified_fuzzy'
      ? 'close-match'
      : 'unverified';

  return (
    <div className="quote-modal-backdrop" onClick={onClose}>
      <div className="quote-modal-card" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3>Source quote verification</h3>
          <button
            onClick={onClose}
            style={{ background: 'transparent', border: 'none', fontSize: 18, color: 'var(--text-muted)', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>

        <div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: 6, fontWeight: 600 }}>
            Verbatim quote from source
          </div>
          <div className="quote-verbatim-box">
            "{quoteData.quote || 'No verbatim quote captured'}"
          </div>
        </div>

        <div style={{ fontSize: 13, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div>
            <strong>Status:</strong>{' '}
            <span className={`fact-badge ${badgeClass}`} style={{ marginLeft: 6 }}>
              {statusLabel}
            </span>
          </div>
          <div>
            <strong>Referenced page:</strong> Page {quoteData.page || '—'}
            {quoteData.original_page && quoteData.original_page !== quoteData.page && (
              <span style={{ color: 'var(--status-warn-text)', marginLeft: 6 }}>
                (Initial draft referenced Page {quoteData.original_page} — auto-corrected)
              </span>
            )}
          </div>
          {quoteData.claim && (
            <div style={{ marginTop: 4, color: 'var(--text-secondary)' }}>
              <strong>Extracted claim:</strong> {quoteData.claim}
            </div>
          )}
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
          <button className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Coverage Card ─────────────────────────────────────────────────────────────
function CoverageSection({ coverageReport }) {
  const [expanded, setExpanded] = useState(false);
  if (!coverageReport) return null;

  const sum = coverageReport.summary || {};
  const scanned = coverageReport.scanned_pages || [];
  const sections = coverageReport.sections || [];
  const emptySections = sections.filter((s) => s.facts_extracted === 0).length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 12 }}>
      {scanned.length > 0 && (
        <div style={{ padding: '8px 12px', background: 'var(--status-warn-bg)', border: '1px solid var(--status-warn-border)', borderRadius: 4, fontSize: 13, color: 'var(--status-warn-text)' }}>
          <strong>Notice:</strong> {scanned.length} scanned page(s) with no text layer detected (Pages: {scanned.join(', ')}).
        </div>
      )}

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'var(--bg-subtle)', border: '1px solid var(--border-light)', padding: '10px 14px', borderRadius: 4, fontSize: 13 }}>
        <div>
          All {sum.total_pages || sections.length * 4} pages read.{' '}
          {emptySections > 0 ? `${emptySections} section(s) returned no facts.` : 'All sections yielded facts.'}
        </div>
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          style={{ background: 'transparent', border: 'none', color: 'var(--accent-primary)', fontSize: 12, cursor: 'pointer', textDecoration: 'underline' }}
        >
          {expanded ? 'Hide section details' : 'Show section details'}
        </button>
      </div>

      {expanded && sections.length > 0 && (
        <div style={{ overflowX: 'auto', border: '1px solid var(--border-light)', borderRadius: 4, background: '#fff' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12, textAlign: 'left' }}>
            <thead>
              <tr style={{ background: 'var(--bg-subtle)', borderBottom: '1px solid var(--border-light)' }}>
                <th style={{ padding: '8px 12px' }}>Section</th>
                <th style={{ padding: '8px 12px' }}>Page Range</th>
                <th style={{ padding: '8px 12px' }}>Extracted</th>
                <th style={{ padding: '8px 12px' }}>Confirmed</th>
                <th style={{ padding: '8px 12px' }}>Unverified</th>
                <th style={{ padding: '8px 12px' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {sections.map((sec, idx) => (
                <tr key={sec.section_id || idx} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '8px 12px' }}>Section {idx + 1}</td>
                  <td style={{ padding: '8px 12px' }}>Pages {sec.page_range?.[0]}–{sec.page_range?.[1]}</td>
                  <td style={{ padding: '8px 12px' }}>{sec.facts_extracted}</td>
                  <td style={{ padding: '8px 12px', color: 'var(--status-done-text)', fontWeight: 600 }}>{sec.facts_verified}</td>
                  <td style={{ padding: '8px 12px', color: sec.facts_unverified > 0 ? 'var(--status-failed-text)' : 'inherit' }}>{sec.facts_unverified}</td>
                  <td style={{ padding: '8px 12px' }}>
                    <span className="fact-badge confirmed" style={{ fontSize: 11 }}>
                      {sec.status === 'ok' ? 'Complete' : sec.status}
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

// ── Dropzone ─────────────────────────────────────────────────────────────────
function Dropzone({ file, setFile }) {
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef(null);

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    const dropped = e.dataTransfer.files[0];
    if (dropped) setFile(dropped);
  };

  const formatSize = (bytes) => {
    if (!bytes) return '';
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  return (
    <div>
      <div
        className={`dropzone-area ${dragOver ? 'drag-over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        onClick={() => inputRef.current?.click()}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.txt,.md"
          style={{ display: 'none' }}
          onChange={(e) => setFile(e.target.files[0])}
        />
        <div style={{ marginBottom: 6, color: 'var(--text-muted)' }}>
          <IconDocument size={28} />
        </div>
        <div className="dropzone-main-text">
          {file ? 'Click to replace document' : 'Drop a document here, or click to browse'}
        </div>
        <div className="dropzone-sub-text">PDF, text, or Markdown file up to 50 MB</div>
      </div>

      {file && (
        <div className="file-selected-badge">
          <div>
            <strong>{file.name}</strong> <span style={{ color: 'var(--text-muted)' }}>({formatSize(file.size)})</span>
          </div>
          <button
            type="button"
            className="btn-text-danger"
            onClick={(e) => {
              e.stopPropagation();
              setFile(null);
            }}
          >
            Remove
          </button>
        </div>
      )}
    </div>
  );
}

// ── PART 3: Live Agent Workflow View (AgentTimeline) ─────────────────────────
function AgentTimeline({ mode, threadData, approving, elapsedSeconds, activityLog = [] }) {
  const status = threadData?.status;
  const isRunning = status === 'running';
  const isAwaiting = status === 'awaiting_approval';
  const isCompleted = status === 'completed';
  const isFailed = status === 'failed';

  const plan = threadData?.plan;
  const subQueries = plan?.sub_queries || [];
  const rawSources = threadData?.raw_sources || [];
  const findings = threadData?.extracted_findings || [];
  const verifiedFacts = (threadData?.verification_report?.length ? threadData.verification_report : threadData?.citation_facts) || [];
  const coverageReport = threadData?.coverage_report;
  const finalReport = threadData?.final_report;

  // Format mm:ss
  const formatTime = (secs) => {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${m}:${s < 10 ? '0' : ''}${s}`;
  };

  // Derive agent states
  let agents = [];

  if (mode === 'research') {
    // 1. Planner
    let pState = 'queued';
    let pSentence = 'Breaking the topic into research questions';
    if (isRunning && !plan) {
      pState = 'working';
      pSentence = 'Formulating research strategy and sub-questions';
    } else if (plan || isAwaiting || isCompleted) {
      pState = 'done';
      pSentence = subQueries.length > 0 ? `Defined ${subQueries.length} research sub-questions` : 'Research strategy planned';
    } else if (isFailed && !plan) {
      pState = 'failed';
      pSentence = 'Failed during topic planning';
    }

    // 2. Researcher
    let rState = 'queued';
    let rSentence = 'Searching sources';
    if (pState === 'done' && isRunning && rawSources.length === 0) {
      rState = 'working';
      rSentence = 'Searching web sources and cross-referencing findings';
    } else if (rawSources.length > 0 || isAwaiting || isCompleted) {
      rState = 'done';
      rSentence = `Gathered ${rawSources.length} relevant sources`;
    } else if (isFailed && pState === 'done') {
      rState = 'failed';
      rSentence = 'Source gathering encountered an error';
    }

    // 3. Fact checker
    let fState = 'queued';
    let fSentence = 'Checking each claim against its source';
    if (rState === 'done' && isRunning && verifiedFacts.length === 0) {
      fState = 'working';
      fSentence = 'Verifying claims against source documents';
    } else if (verifiedFacts.length > 0 || isAwaiting || isCompleted) {
      fState = 'done';
      fSentence = `Verified ${verifiedFacts.length} factual claims`;
    } else if (isFailed && rState === 'done') {
      fState = 'failed';
      fSentence = 'Fact checking halted';
    }

    // 4. Reviewer
    let revState = 'queued';
    let revSentence = 'Waiting for your approval';
    if (isAwaiting) {
      revState = 'working';
      revSentence = 'Paused: review findings and approve to continue';
    } else if (approving || isCompleted) {
      revState = 'done';
      revSentence = 'Findings reviewed and approved';
    }

    // 5. Writer
    let wState = 'queued';
    let wSentence = 'Drafting the report';
    if (approving) {
      wState = 'working';
      wSentence = 'Synthesizing verified claims into report';
    } else if (isCompleted && finalReport) {
      wState = 'done';
      wSentence = 'Final report drafted';
    }

    agents = [
      { id: 'planner', name: 'Planner', state: pState, sentence: pSentence },
      { id: 'researcher', name: 'Researcher', state: rState, sentence: rSentence, subItems: subQueries },
      { id: 'fact_checker', name: 'Fact checker', state: fState, sentence: fSentence },
      { id: 'reviewer', name: 'Reviewer', state: revState, sentence: revSentence },
      { id: 'writer', name: 'Writer', state: wState, sentence: wSentence },
    ];
  } else {
    // Document mode
    const totalSections = coverageReport?.sections?.length || 0;
    const extractedSections = coverageReport?.sections?.filter((s) => s.facts_extracted > 0).length || 0;

    // 1. Reader
    let readState = 'queued';
    let readSentence = 'Reading document sections';
    if (isRunning && !coverageReport && rawSources.length === 0) {
      readState = 'working';
      readSentence = 'Parsing pages and establishing section boundaries';
    } else if (coverageReport || rawSources.length > 0 || isAwaiting || isCompleted) {
      readState = 'done';
      readSentence = coverageReport?.summary?.total_pages
        ? `Read all ${coverageReport.summary.total_pages} pages (${coverageReport.summary.total_sections || totalSections} sections)`
        : 'Document pages read';
    } else if (isFailed && !coverageReport) {
      readState = 'failed';
      readSentence = 'Failed to parse document text';
    }

    // 2. Note taker
    let noteState = 'queued';
    let noteSentence = 'Extracting facts from each section';
    if (readState === 'done' && isRunning && findings.length === 0 && verifiedFacts.length === 0) {
      noteState = 'working';
      noteSentence = totalSections > 0 ? `Extracting facts (processed ${extractedSections} of ${totalSections} sections)` : 'Extracting facts from sections';
    } else if (findings.length > 0 || verifiedFacts.length > 0 || isAwaiting || isCompleted) {
      noteState = 'done';
      noteSentence = `Extracted factual findings across all sections`;
    } else if (isFailed && readState === 'done') {
      noteState = 'failed';
      noteSentence = 'Fact extraction encountered an error';
    }

    // 3. Citation checker
    let citeState = 'queued';
    let citeSentence = 'Confirming quotes match the source pages';
    if (noteState === 'done' && isRunning && !isAwaiting && !isCompleted) {
      citeState = 'working';
      citeSentence = 'Cross-verifying verbatim quotes with 3-pass citation check';
    } else if (verifiedFacts.length > 0 || isAwaiting || isCompleted) {
      citeState = 'done';
      citeSentence = `Confirmed quotes match source pages (${verifiedFacts.length} verified)`;
    } else if (isFailed && noteState === 'done') {
      citeState = 'failed';
      citeSentence = 'Citation verification failed';
    }

    // 4. Reviewer
    let docRevState = 'queued';
    let docRevSentence = 'Waiting for your approval';
    if (isAwaiting) {
      docRevState = 'working';
      docRevSentence = 'Paused: review findings and approve to continue';
    } else if (approving || isCompleted) {
      docRevState = 'done';
      docRevSentence = 'Findings reviewed and approved';
    }

    // 5. Writer
    let docWState = 'queued';
    let docWSentence = 'Drafting the report';
    if (approving) {
      docWState = 'working';
      docWSentence = 'Drafting report with page-level citations';
    } else if (isCompleted && finalReport) {
      docWState = 'done';
      docWSentence = 'Final report drafted';
    }

    agents = [
      { id: 'reader', name: 'Reader', state: readState, sentence: readSentence },
      { id: 'note_taker', name: 'Note taker', state: noteState, sentence: noteSentence },
      { id: 'citation_checker', name: 'Citation checker', state: citeState, sentence: citeSentence },
      { id: 'reviewer', name: 'Reviewer', state: docRevState, sentence: docRevSentence },
      { id: 'writer', name: 'Writer', state: docWState, sentence: docWSentence },
    ];
  }

  return (
    <div className="timeline-card">
      <div className="timeline-header">
        <div className="timeline-title">Agent workflow</div>
        <div className="timeline-elapsed-badge">{formatTime(elapsedSeconds)} elapsed</div>
      </div>

      <div className="agent-rows-container">
        {agents.map((agent) => (
          <div key={agent.id}>
            <div className={`agent-row ${agent.state}`}>
              <div className="agent-row-left">
                <div className="agent-status-icon">
                  {agent.state === 'done' && <div style={{ animation: 'iconPop 0.35s ease' }}><IconCheck /></div>}
                  {agent.state === 'working' && (
                    <div className="working-pulse-container">
                      <div className="working-pulse-ring" />
                      <div className="pulse-dot" />
                    </div>
                  )}
                  {agent.state === 'queued' && <IconQueuedCircle />}
                  {agent.state === 'failed' && <IconFailedCross />}
                </div>
                <div className="agent-name">{agent.name}</div>
                <div className="agent-live-sentence">{agent.sentence}</div>
              </div>
            </div>

            {/* Sub-rows for Researcher questions */}
            {agent.id === 'researcher' && agent.subItems && agent.subItems.length > 0 && (
              <div className="agent-sub-rows">
                {agent.subItems.map((q, idx) => (
                  <div key={idx} className="agent-sub-row">
                    <div className={`sub-row-dot ${agent.state === 'done' ? 'done' : ''}`} />
                    <span>{q}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* What's happening Activity Log */}
      {activityLog.length > 0 && (
        <div className="activity-log-section">
          <div className="activity-log-heading">What's happening</div>
          <div className="activity-log-list">
            {activityLog.slice(-10).map((log, i) => (
              <div key={i} className="activity-log-entry">
                <span className="log-timestamp">[{log.time}]</span>
                <span>{log.message}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── PART 4: Review findings Screen ───────────────────────────────────────────
function ReviewFindingsScreen({
  findings,
  setFindings,
  unverifiedFacts = [],
  onAcceptUnverified,
  reviewerNotes,
  setReviewerNotes,
  onApprove,
  approving,
  coverageReport,
  onOpenQuote,
}) {
  const addFinding = () => {
    const newItem = {
      id: `custom-${Date.now()}`,
      claim: '',
      source_id: 'manual',
      status: 'VERIFIED',
      confidence: 1.0,
      reason: 'Added manually by reviewer',
    };
    setFindings((prev) => [...prev, newItem]);
  };

  const removeFinding = (id) => {
    setFindings((prev) => prev.filter((f) => f.id !== id));
  };

  const updateClaim = (id, val) => {
    setFindings((prev) => prev.map((f) => (f.id === id ? { ...f, claim: val } : f)));
  };

  return (
    <div className="review-findings-view">
      {/* Top Review Heading and Action Bar */}
      <div className="review-header-bar">
        <div className="review-heading-group">
          <h2>Review findings</h2>
          <p>Review the extracted claims and citation references below. Once approved, the team will draft the final briefing.</p>
        </div>
        <button
          className="btn-primary"
          style={{ width: 'auto', padding: '10px 20px', whiteSpace: 'nowrap' }}
          onClick={onApprove}
          disabled={approving || findings.length === 0}
        >
          {approving ? 'Drafting report…' : 'Approve and write report'}
        </button>
      </div>

      {/* Coverage table (if document mode) */}
      {coverageReport && <CoverageSection coverageReport={coverageReport} />}

      {/* Verified Fact Cards */}
      <div className="facts-container">
        {findings.map((f, i) => {
          let badgeText = 'Confirmed';
          let badgeClass = 'confirmed';

          const cStatus = f.citation_status || (['verified', 'verified_page_corrected', 'verified_fuzzy', 'unverified'].includes(f.status) ? f.status : null);
          if (cStatus === 'verified_page_corrected') {
            badgeText = f.page ? `Page ${f.page} (corrected)` : 'Page corrected';
            badgeClass = 'corrected';
          } else if (cStatus === 'verified_fuzzy') {
            badgeText = f.page ? `Page ${f.page} (close match)` : 'Close match';
            badgeClass = 'close-match';
          } else if (cStatus === 'verified') {
            badgeText = f.page ? `Page ${f.page} (confirmed)` : 'Confirmed';
            badgeClass = 'confirmed';
          } else if (f.status === 'WEAK_EVIDENCE') {
            badgeText = 'Close match';
            badgeClass = 'close-match';
          }

          return (
            <div key={f.id || i} className="fact-card">
              <div className="fact-card-header">
                <div style={{ display: 'flex', alignItems: 'center' }}>
                  <span className={`fact-badge ${badgeClass}`}>{badgeText}</span>
                  {f.quote && (
                    <button
                      type="button"
                      className="view-quote-btn"
                      onClick={() =>
                        onOpenQuote({
                          quote: f.quote,
                          claim: f.claim,
                          page: f.page,
                          original_page: f.original_page,
                          status: f.citation_status || 'verified',
                        })
                      }
                    >
                      View quote
                    </button>
                  )}
                </div>
                <button
                  type="button"
                  className="btn-text-danger"
                  onClick={() => removeFinding(f.id)}
                >
                  Delete
                </button>
              </div>

              <textarea
                className="fact-textarea"
                rows={2}
                value={f.claim}
                onChange={(e) => updateClaim(f.id, e.target.value)}
                placeholder="Finding statement…"
              />

              {f.reason && (
                <div style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
                  Verification note: {f.reason}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div>
        <button className="btn-secondary" onClick={addFinding}>
          ＋ Add finding
        </button>
      </div>

      {/* Unverified Facts Quarantine */}
      {unverifiedFacts && unverifiedFacts.length > 0 && (
        <div className="unverified-quarantine">
          <div className="unverified-quarantine-title">
            Unverified facts ({unverifiedFacts.length})
          </div>
          <div className="unverified-quarantine-desc">
            These could not be matched to the document. They are excluded unless you accept them.
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {unverifiedFacts.map((uf, i) => (
              <div
                key={uf.id || i}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '8px 10px',
                  background: '#fff',
                  border: '1px solid var(--border-light)',
                  borderRadius: 4,
                  fontSize: 13,
                }}
              >
                <div>
                  {uf.page ? <strong>Page {uf.page}: </strong> : null}
                  {uf.claim}
                  {uf.quote && (
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', fontStyle: 'italic', marginTop: 2 }}>
                      Cited quote: "{uf.quote}"
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  className="btn-secondary"
                  style={{ fontSize: 12, padding: '4px 8px', whiteSpace: 'nowrap' }}
                  onClick={() => onAcceptUnverified && onAcceptUnverified(uf)}
                >
                  Accept into report
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Reviewer Instructions */}
      <div style={{ marginTop: 4 }}>
        <label className="form-label">
          Notes for the report writer (optional)
        </label>
        <textarea
          className="form-input-text"
          rows={3}
          placeholder="e.g. Prioritize regulatory findings and highlight actionable recommendations."
          value={reviewerNotes}
          onChange={(e) => setReviewerNotes(e.target.value)}
        />
      </div>

      <div>
        <button
          className="btn-primary"
          onClick={onApprove}
          disabled={approving || findings.length === 0}
        >
          {approving ? 'Drafting report…' : 'Approve and write report'}
        </button>
      </div>
    </div>
  );
}

// ── PART 4: Report Screen ────────────────────────────────────────────────────
function ReportScreen({ finalReport, threadId, rawSources = [], onOpenQuote }) {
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
    a.download = `report-${threadId?.slice(0, 8) || 'briefing'}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!finalReport) return null;

  return (
    <div className="report-screen-view">
      <div className="report-action-toolbar">
        <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
          Report drafted from verified findings
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn-secondary" onClick={copyReport}>
            {copied ? 'Copied' : 'Copy markdown'}
          </button>
          <button className="btn-primary" style={{ width: 'auto', padding: '8px 16px' }} onClick={downloadReport}>
            Download report (.md)
          </button>
        </div>
      </div>

      <div
        className="report-reading-column"
        dangerouslySetInnerHTML={{ __html: renderMarkdown(finalReport) }}
      />

      {/* Sources list with page numbers & view quote link */}
      {rawSources.length > 0 && (
        <div className="report-sources-list">
          <h3 style={{ marginBottom: 12 }}>Sources</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13 }}>
            {rawSources.map((s, idx) => (
              <div key={idx} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 12px', background: 'var(--bg-subtle)', borderRadius: 4, border: '1px solid var(--border-light)' }}>
                <div>
                  <strong>{s.title || `Source #${idx + 1}`}</strong>
                  {s.page != null && <span style={{ marginLeft: 8, color: 'var(--text-muted)' }}>(Page {s.page})</span>}
                  {s.url && (
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                      <a href={s.url} target="_blank" rel="noopener noreferrer">{s.url}</a>
                    </div>
                  )}
                </div>
                {s.content && (
                  <button
                    type="button"
                    className="view-quote-btn"
                    onClick={() =>
                      onOpenQuote({
                        quote: s.content.slice(0, 240),
                        page: s.page,
                        claim: s.title,
                        status: 'verified',
                      })
                    }
                  >
                    View quote
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── MAIN APPLICATION ─────────────────────────────────────────────────────────
export default function App() {
  // PART 1: Choice / View state persisted in sessionStorage
  const [view, setView] = useState(() => {
    return sessionStorage.getItem('rm_view') || 'landing';
  });
  const [workspaceMode, setWorkspaceMode] = useState(() => {
    return sessionStorage.getItem('rm_workspace_mode') || 'topic'; // 'topic' | 'document'
  });

  // Sync to sessionStorage
  useEffect(() => {
    sessionStorage.setItem('rm_view', view);
  }, [view]);

  useEffect(() => {
    sessionStorage.setItem('rm_workspace_mode', workspaceMode);
  }, [workspaceMode]);

  // Form input state
  const [topic, setTopic] = useState('');
  const [file, setFile] = useState(null);
  const [docMode, setDocMode] = useState('rag'); // 'rag' = Quick search, 'exhaustive' = Full review
  const [geminiKey, setGeminiKey] = useState('');
  const [tavilyKey, setTavilyKey] = useState('');
  const [showSettings, setShowSettings] = useState(false);

  // Active run & thread state
  const [threadId, setThreadId] = useState(null);
  const [threadData, setThreadData] = useState(null);
  const [threads, setThreads] = useState([]);

  // HITL state
  const [editedFindings, setEditedFindings] = useState([]);
  const [unverifiedList, setUnverifiedList] = useState([]);
  const [reviewerNotes, setReviewerNotes] = useState('');
  const [approving, setApproving] = useState(false);

  // Active view tab in workspace: 'timeline' | 'review' | 'report'
  const [activeTab, setActiveTab] = useState('timeline');
  const [activeQuote, setActiveQuote] = useState(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Elapsed timer & Activity log
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const startTimeRef = useRef(null);
  const pollRef = useRef(null);
  const [activityLog, setActivityLog] = useState([]);

  const addLog = useCallback((message) => {
    const time = new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
    setActivityLog((prev) => [...prev.slice(-9), { time, message }]);
  }, []);

  // Derived state
  const status = threadData?.status;
  const isRunning = status === 'running';
  const isAwaiting = status === 'awaiting_approval';
  const isCompleted = status === 'completed';
  const finalReport = threadData?.final_report;
  const rawSources = threadData?.raw_sources || [];
  const coverageReport = threadData?.coverage_report;

  // Timer: runs only during running or approving
  useEffect(() => {
    let interval = null;
    if (isRunning || approving) {
      if (!startTimeRef.current) startTimeRef.current = Date.now();
      interval = setInterval(() => {
        setElapsedSeconds(Math.floor((Date.now() - startTimeRef.current) / 1000));
      }, 1000);
    } else {
      clearInterval(interval);
    }
    return () => clearInterval(interval);
  }, [isRunning, approving]);

  const extractFindingsFromData = (data) => {
    const all = (data.verification_report?.length ? data.verification_report : data.citation_facts) || [];
    const trusted = all.filter((f) => (f.citation_status || f.status) !== 'unverified');
    const untrusted = data.unverified_facts?.length
      ? data.unverified_facts
      : all.filter((f) => (f.citation_status || f.status) === 'unverified');
    return { trusted, untrusted };
  };

  const pollThread = useCallback(async (id) => {
    try {
      const res = await fetch(`${API}/api/status/${id}`);
      const data = await res.json();
      setThreadData(data);
      setThreads((prev) =>
        prev.map((t) => (t.thread_id === id ? { ...t, status: data.status } : t))
      );

      const { trusted, untrusted } = extractFindingsFromData(data);
      if (data.status === 'awaiting_approval') {
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('review');
        addLog('Checkpoint reached: awaiting your approval of findings');
      } else if (data.status === 'completed') {
        if (trusted.length > 0) setEditedFindings(trusted);
        setActiveTab(data.final_report ? 'report' : 'review');
        addLog('Report drafted and ready for review');
      } else if (data.status === 'failed') {
        addLog(`Run failed: ${data.error || 'Unknown error'}`);
      }

      if (data.status === 'running') {
        pollRef.current = setTimeout(() => pollThread(id), 2500);
      } else {
        clearTimeout(pollRef.current);
      }
    } catch (e) {
      console.error('Polling error', e);
    }
  }, [addLog]);

  // Load threads on mount
  useEffect(() => {
    fetch(`${API}/api/threads`)
      .then((r) => r.json())
      .then((data) => {
        setThreads(Array.isArray(data) ? data : []);
        const params = new URLSearchParams(window.location.search);
        const tid = params.get('thread');
        if (tid) {
          selectThread(tid);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => () => clearTimeout(pollRef.current), []);

  const handleStartWorkspace = (modeChoice) => {
    setWorkspaceMode(modeChoice);
    setView('workspace');
  };

  const handleBackToLanding = () => {
    setView('landing');
  };

  const handleNewAnalysis = () => {
    setThreadId(null);
    setThreadData(null);
    setEditedFindings([]);
    setUnverifiedList([]);
    setReviewerNotes('');
    setTopic('');
    setFile(null);
    setError('');
    setActiveTab('timeline');
    setActivityLog([]);
    clearTimeout(pollRef.current);
  };

  const handleAcceptUnverified = (fact) => {
    const accepted = {
      ...fact,
      status: 'VERIFIED',
      confidence: 0.9,
      reason: 'Verified and accepted manually by reviewer.',
      citation_status: 'verified',
    };
    setEditedFindings((prev) => [...prev, accepted]);
    setUnverifiedList((prev) =>
      prev.filter((f) => (f.id || f.claim) !== (fact.id || fact.claim))
    );
    addLog(`Manually accepted claim from page ${fact.page || '—'}`);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting || isRunning) return;
    if (workspaceMode === 'topic' && !topic.trim()) return;
    if (workspaceMode === 'document' && !file) return;

    if (workspaceMode === 'document' && file && file.size > 50 * 1024 * 1024) {
      setError('File exceeds the 50 MB upload limit. Please select a smaller document.');
      return;
    }

    setError('');
    setSubmitting(true);
    setThreadData(null);
    setEditedFindings([]);
    setUnverifiedList([]);
    setReviewerNotes('');
    setActiveTab('timeline');
    startTimeRef.current = Date.now();
    setElapsedSeconds(0);
    setActivityLog([]);
    clearTimeout(pollRef.current);

    const initialLog = workspaceMode === 'topic'
      ? `Started web research on: "${topic.trim()}"`
      : `Started ${docMode === 'exhaustive' ? 'full review' : 'quick search'} on file: ${file.name}`;
    addLog(initialLog);

    try {
      let res, data;
      if (workspaceMode === 'topic') {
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
        if (geminiKey) form.append('api_key', geminiKey);
        if (tavilyKey) form.append('tavily_api_key', tavilyKey);
        form.append('llm_provider', 'gemini');
        res = await fetch(`${API}/api/start-document`, { method: 'POST', body: form });
      }

      data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      const tid = data.thread_id;
      setThreadId(tid);
      setThreadData(data);
      setThreads((prev) => [
        {
          thread_id: tid,
          status: data.status,
          query_or_filename: workspaceMode === 'topic' ? topic.trim() : file.name,
        },
        ...prev.filter((t) => t.thread_id !== tid),
      ]);

      const { trusted, untrusted } = extractFindingsFromData(data);
      if (data.status === 'awaiting_approval') {
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('review');
        addLog('Checkpoint reached: awaiting your approval');
      } else if (data.status === 'running') {
        pollRef.current = setTimeout(() => pollThread(tid), 2500);
      } else if (data.status === 'completed') {
        if (trusted.length > 0) setEditedFindings(trusted);
        setActiveTab(data.final_report ? 'report' : 'review');
      }
    } catch (err) {
      setError(err.message || 'Unable to connect to the backend server.');
      addLog(`Error: ${err.message || 'Connection failed'}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleApprove = async () => {
    if (approving) return;
    setApproving(true);
    addLog('Findings approved. Writer agent drafting report…');
    setActiveTab('timeline'); // Switch to timeline to see Writer working!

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
      setThreads((prev) =>
        prev.map((t) => (t.thread_id === threadId ? { ...t, status: data.status } : t))
      );
      addLog('Report drafting complete');
      setActiveTab('report');
    } catch (err) {
      setError(err.message || 'Report approval failed.');
      addLog(`Approval error: ${err.message || 'Failed'}`);
    } finally {
      setApproving(false);
    }
  };

  const selectThread = async (tid) => {
    clearTimeout(pollRef.current);
    setThreadId(tid);
    setThreadData(null);
    setEditedFindings([]);
    setUnverifiedList([]);
    setReviewerNotes('');
    setError('');
    setView('workspace');

    try {
      const res = await fetch(`${API}/api/status/${tid}`);
      const data = await res.json();
      setThreadData(data);
      // Auto-detect workspaceMode
      if (data.mode === 'document' || data.doc_mode) {
        setWorkspaceMode('document');
      } else {
        setWorkspaceMode('topic');
      }

      const params = new URLSearchParams(window.location.search);
      const forcedTab = params.get('tab');

      const { trusted, untrusted } = extractFindingsFromData(data);
      if (forcedTab) {
        if (trusted.length > 0) setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab(forcedTab);
      } else if (data.status === 'awaiting_approval') {
        setEditedFindings(trusted);
        setUnverifiedList(untrusted);
        setActiveTab('review');
      } else if (data.status === 'completed') {
        if (trusted.length > 0) setEditedFindings(trusted);
        setActiveTab(data.final_report ? 'report' : 'review');
      } else if (data.status === 'running') {
        setActiveTab('timeline');
        pollRef.current = setTimeout(() => pollThread(tid), 2500);
      }
      addLog(`Loaded analysis record ${tid.slice(0, 8)}`);
    } catch {
      setError('Could not load past run.');
    }
  };

  const workspaceTitle = workspaceMode === 'topic' ? 'Research a topic' : 'Analyze a document';

  return (
    <div>
      {/* Top persistent navigation bar */}
      <header className="site-topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="product-name-link"
            onClick={handleBackToLanding}
            title="Return to home"
          >
            ResearchMind
          </button>

          {view === 'workspace' && (
            <>
              <div className="topbar-divider" />
              <button
                type="button"
                className="btn-nav-action"
                onClick={handleBackToLanding}
                title="Return to the choice screen"
              >
                <IconArrowLeft size={14} />
                <span>Back</span>
              </button>
              <div className="workspace-label-pill">{workspaceTitle}</div>
            </>
          )}
        </div>

        <div className="topbar-right">
          {view === 'workspace' && (
            <button
              type="button"
              className="btn-nav-action"
              onClick={handleNewAnalysis}
            >
              ＋ New analysis
            </button>
          )}
        </div>
      </header>

      {/* Quote Inspector Modal */}
      {activeQuote && (
        <QuoteModal quoteData={activeQuote} onClose={() => setActiveQuote(null)} />
      )}

      {/* ====================================================================
          PART 1: FIRST SCREEN, THE CHOICE
          ==================================================================== */}
      {view === 'landing' ? (
        <main className="landing-screen">
          <div className="landing-header">
            <div className="landing-badge">
              <span className="landing-badge-dot" />
              <span>Multi-Agent Research & Verification</span>
            </div>
            <h1 className="landing-title">ResearchMind</h1>
            <h2 className="landing-tagline">AI research you can sign off on.</h2>
            <p className="landing-subtitle">
              Sourced web briefings and exhaustive document audits. Every factual claim is cross-checked with verifiable citations and paused for your review before publishing.
            </p>
            <div className="landing-feature-strip">
              <span className="feature-pill"><span className="feature-pill-dot green" /> Gather & Extract</span>
              <span className="feature-pill"><span className="feature-pill-dot blue" /> Verify Claims</span>
              <span className="feature-pill"><span className="feature-pill-dot purple" /> Human Sign-off</span>
              <span className="feature-pill"><span className="feature-pill-dot indigo" /> Executive Report</span>
            </div>
          </div>

          <div className="choice-grid">
            {/* Card 1: Research a topic */}
            <div className="choice-card">
              <div className="choice-icon-wrap">
                <IconGlobe size={24} />
              </div>
              <h2 className="choice-card-title">Research a topic</h2>
              <p className="choice-card-desc">
                Search the web and build a sourced briefing. The team gathers sources, checks claims, and waits for your approval before writing.
              </p>
              <button
                type="button"
                className="choice-start-btn"
                onClick={() => handleStartWorkspace('topic')}
              >
                <span>Start</span>
                <IconArrowRight size={16} />
              </button>
            </div>

            {/* Card 2: Analyze a document */}
            <div className="choice-card">
              <div className="choice-icon-wrap">
                <IconDocument size={24} />
              </div>
              <h2 className="choice-card-title">Analyze a document</h2>
              <p className="choice-card-desc">
                Upload a PDF, Word-free text, or Markdown file. Choose Quick search for a fast overview, or Full review to read every page with page references.
              </p>
              <button
                type="button"
                className="choice-start-btn"
                onClick={() => handleStartWorkspace('document')}
              >
                <span>Start</span>
                <IconArrowRight size={16} />
              </button>
            </div>
          </div>
        </main>
      ) : (
        /* ====================================================================
           WORKSPACE: Left Panel (Inputs & History) + Main Panel
           ==================================================================== */
        <main className="workspace-container">
          <div className="workspace-grid">
            {/* Left Panel: Inputs & Run History */}
            <aside className="workspace-left-panel">
              <div className="white-panel">
                <h2 className="panel-section-title">{workspaceTitle}</h2>
                <p className="panel-section-desc">
                  {workspaceMode === 'topic'
                    ? 'Enter an inquiry to deploy web research agents.'
                    : 'Upload a document and select verification depth.'}
                </p>

                <form onSubmit={handleSubmit}>
                  {workspaceMode === 'topic' ? (
                    <div className="form-group">
                      <label className="form-label" htmlFor="topic-input">
                        Research topic
                      </label>
                      <input
                        id="topic-input"
                        className="form-input-text"
                        type="text"
                        placeholder="e.g. Solid-state battery commercialization timeline"
                        value={topic}
                        onChange={(e) => setTopic(e.target.value)}
                        disabled={submitting || isRunning}
                        autoFocus
                      />
                    </div>
                  ) : (
                    <div>
                      <div className="form-group">
                        <label className="form-label">Upload document</label>
                        <Dropzone file={file} setFile={setFile} />
                      </div>

                      <div className="form-group">
                        <label className="form-label">Review mode</label>
                        <div className="mode-option-cards">
                          <label className={`mode-option-card ${docMode === 'rag' ? 'active' : ''}`}>
                            <input
                              type="radio"
                              name="docReviewMode"
                              value="rag"
                              checked={docMode === 'rag'}
                              onChange={() => setDocMode('rag')}
                            />
                            <div>
                              <div className="mode-option-title">Quick search</div>
                              <div className="mode-option-desc">Fast overview of the most relevant sections.</div>
                            </div>
                          </label>

                          <label className={`mode-option-card ${docMode === 'exhaustive' ? 'active' : ''}`}>
                            <input
                              type="radio"
                              name="docReviewMode"
                              value="exhaustive"
                              checked={docMode === 'exhaustive'}
                              onChange={() => setDocMode('exhaustive')}
                            />
                            <div>
                              <div className="mode-option-title">Full review</div>
                              <div className="mode-option-desc">Reads every page and verifies quotes against source text.</div>
                            </div>
                          </label>
                        </div>
                      </div>
                    </div>
                  )}

                  <button
                    className="btn-primary"
                    type="submit"
                    disabled={
                      submitting ||
                      isRunning ||
                      (workspaceMode === 'topic' && !topic.trim()) ||
                      (workspaceMode === 'document' && !file)
                    }
                  >
                    {submitting || isRunning
                      ? 'Running…'
                      : workspaceMode === 'topic'
                      ? 'Start research'
                      : 'Start document review'}
                  </button>

                  {/* Collapsible Settings */}
                  <div className="settings-drawer">
                    <button
                      type="button"
                      className="settings-toggle-btn"
                      onClick={() => setShowSettings((v) => !v)}
                    >
                      <span>{showSettings ? '▲' : '▼'}</span>
                      <span>Settings</span>
                    </button>

                    {showSettings && (
                      <div className="settings-panel-body">
                        <div>
                          <label className="form-label" htmlFor="gemini-key">
                            Gemini API Key
                          </label>
                          <input
                            id="gemini-key"
                            className="form-input-text"
                            type="password"
                            placeholder="Leave blank to use server environment"
                            value={geminiKey}
                            onChange={(e) => setGeminiKey(e.target.value)}
                          />
                        </div>

                        <div>
                          <label className="form-label" htmlFor="tavily-key">
                            Tavily API Key (optional)
                          </label>
                          <input
                            id="tavily-key"
                            className="form-input-text"
                            type="password"
                            placeholder="Optional web search key"
                            value={tavilyKey}
                            onChange={(e) => setTavilyKey(e.target.value)}
                          />
                        </div>
                      </div>
                    )}
                  </div>
                </form>

                {error && (
                  <div style={{ marginTop: 14, padding: '8px 12px', background: 'var(--status-failed-bg)', border: '1px solid var(--status-failed-border)', borderRadius: 4, color: 'var(--status-failed-text)', fontSize: 13 }}>
                    {error}
                  </div>
                )}

                {/* Run History reachable in workspace */}
                <div className="history-section">
                  <div className="history-header">
                    <span>Run history</span>
                    <span>{threads.length}</span>
                  </div>
                  <div className="history-list">
                    {threads.length === 0 ? (
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>No previous runs.</div>
                    ) : (
                      threads.map((t) => (
                        <div
                          key={t.thread_id}
                          className={`history-item-row ${t.thread_id === threadId ? 'active' : ''}`}
                          onClick={() => selectThread(t.thread_id)}
                        >
                          <div className="history-item-title">
                            {t.query_or_filename || `Analysis ${t.thread_id.slice(0, 8)}`}
                          </div>
                          <div className="history-item-meta">
                            <span>
                              {t.status === 'awaiting_approval'
                                ? 'Review required'
                                : t.status === 'completed'
                                ? 'Completed'
                                : t.status === 'running'
                                ? 'Running'
                                : 'Failed'}
                            </span>
                            <span>{t.thread_id.slice(0, 8)}</span>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </aside>

            {/* Main Panel: Agent Timeline, Review Findings, and Report */}
            <section className="workspace-main-panel">
              {/* Tab Navigation if findings or report are available */}
              {(isAwaiting || isCompleted || editedFindings.length > 0 || finalReport) && (
                <div style={{ display: 'flex', gap: 6, borderBottom: '1px solid var(--border-light)', paddingBottom: 6 }}>
                  <button
                    type="button"
                    className={`btn-secondary ${activeTab === 'timeline' ? 'active' : ''}`}
                    style={activeTab === 'timeline' ? { background: 'var(--accent-primary)', color: '#fff', borderColor: 'var(--accent-primary)' } : {}}
                    onClick={() => setActiveTab('timeline')}
                  >
                    Agent timeline
                  </button>
                  <button
                    type="button"
                    className={`btn-secondary ${activeTab === 'review' ? 'active' : ''}`}
                    style={activeTab === 'review' ? { background: 'var(--accent-primary)', color: '#fff', borderColor: 'var(--accent-primary)' } : {}}
                    onClick={() => setActiveTab('review')}
                  >
                    Review findings {editedFindings.length > 0 ? `(${editedFindings.length})` : ''}
                  </button>
                  {finalReport && (
                    <button
                      type="button"
                      className={`btn-secondary ${activeTab === 'report' ? 'active' : ''}`}
                      style={activeTab === 'report' ? { background: 'var(--accent-primary)', color: '#fff', borderColor: 'var(--accent-primary)' } : {}}
                      onClick={() => setActiveTab('report')}
                    >
                      Report
                    </button>
                  )}
                </div>
              )}

              {/* View 1: Agent Timeline (shown while running or on tab select) */}
              {activeTab === 'timeline' && (
                <AgentTimeline
                  mode={workspaceMode === 'topic' ? 'research' : 'document'}
                  threadData={threadData}
                  approving={approving}
                  elapsedSeconds={elapsedSeconds}
                  activityLog={activityLog}
                />
              )}

              {/* View 2: Review Findings */}
              {activeTab === 'review' && (
                <ReviewFindingsScreen
                  findings={editedFindings}
                  setFindings={setEditedFindings}
                  unverifiedFacts={unverifiedList}
                  onAcceptUnverified={handleAcceptUnverified}
                  reviewerNotes={reviewerNotes}
                  setReviewerNotes={setReviewerNotes}
                  onApprove={handleApprove}
                  approving={approving}
                  coverageReport={coverageReport}
                  onOpenQuote={setActiveQuote}
                />
              )}

              {/* View 3: Report Screen */}
              {activeTab === 'report' && finalReport && (
                <ReportScreen
                  finalReport={finalReport}
                  threadId={threadId}
                  rawSources={rawSources}
                  onOpenQuote={setActiveQuote}
                />
              )}

              {/* Empty state if idle and no thread */}
              {!threadData && !isRunning && (
                <div className="white-panel" style={{ textAlign: 'center', padding: '48px 24px' }}>
                  <div style={{ color: 'var(--text-muted)', marginBottom: 8 }}>
                    {workspaceMode === 'topic' ? <IconGlobe size={32} /> : <IconDocument size={32} />}
                  </div>
                  <h3>Ready for analysis</h3>
                  <p style={{ maxWidth: 440, margin: '8px auto 0 auto', fontSize: 13 }}>
                    {workspaceMode === 'topic'
                      ? 'Enter a topic on the left to activate the research agents. You will be able to watch each agent in real time.'
                      : 'Select or drop a document to begin. The agents will parse sections and verify all extracted facts.'}
                  </p>
                </div>
              )}
            </section>
          </div>
        </main>
      )}
    </div>
  );
}

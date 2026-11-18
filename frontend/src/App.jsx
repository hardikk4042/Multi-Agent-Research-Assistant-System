import { useState, useEffect, useRef, useCallback } from 'react';
import { renderMarkdown, formatDate } from './utils.js';

const API = 'http://localhost:8000';

// ── Agents metadata ──────────────────────────────────────────────────────────
const AGENTS = [
  { id: 'orchestrator', name: 'Orchestrator',  icon: '🧠', cls: 'orchestrator', desc: 'Plans research strategy' },
  { id: 'searcher',     name: 'Web Searcher',  icon: '🔍', cls: 'searcher',     desc: 'Searches the web' },
  { id: 'summarizer',   name: 'Summarizer',    icon: '📝', cls: 'summarizer',   desc: 'Synthesises findings' },
  { id: 'factchecker',  name: 'Fact-Checker',  icon: '✅', cls: 'factchecker',  desc: 'Verifies accuracy' },
  { id: 'writer',       name: 'Report Writer', icon: '📄', cls: 'writer',       desc: 'Writes final report' },
];

// Map pipeline_log agent names → AGENTS ids
const LOG_TO_ID = {
  Orchestrator: 'orchestrator',
  WebSearcher:  'searcher',
  Summarizer:   'summarizer',
  FactChecker:  'factchecker',
  ReportWriter: 'writer',
};

// ── Pipeline card ─────────────────────────────────────────────────────────────
function AgentPipelineCard({ agent, agentStatus }) {
  const st = agentStatus[agent.id] || 'idle';
  return (
    <div className={`agent-card ${agent.cls} ${st === 'running' ? 'active' : st === 'done' ? 'done' : ''}`}>
      <div className={`agent-icon ${agent.cls}`}>
        {st === 'running' ? <span className="spin">⚙️</span> : agent.icon}
      </div>
      <div className="agent-name">{agent.name}</div>
      <div className="agent-status-text">
        {st === 'idle'    ? agent.desc    : ''}
        {st === 'running' ? 'Working…'   : ''}
        {st === 'done'    ? '✓ Complete' : ''}
      </div>
    </div>
  );
}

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
          {plan.refined_topic || plan.topic}
        </p>
      </div>

      <div className="plan-grid">
        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(103,232,249,0.12)', color: '#67e8f9' }}>🔍</div>
            <div className="card-title">Sub-Queries ({plan.sub_queries?.length || 0})</div>
          </div>
          <ul className="finding-list">
            {(plan.sub_queries || []).map((q, i) => (
              <li key={i} className="finding-item"><span>→</span> {q}</li>
            ))}
          </ul>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(134,239,172,0.12)', color: '#86efac' }}>🔬</div>
            <div className="card-title">Research Angles</div>
          </div>
          <div className="tag-list" style={{ marginBottom: 16 }}>
            {(plan.research_angles || []).map((a, i) => <span key={i} className="tag">📐 {a}</span>)}
          </div>
          <div className="card-title" style={{ fontSize: '0.82rem', marginBottom: 8 }}>Key Aspects</div>
          <div className="tag-list">
            {(plan.key_aspects || []).map((a, i) => <span key={i} className="tag" style={{ background: 'rgba(6,182,212,0.08)', color: '#67e8f9', borderColor: 'rgba(103,232,249,0.2)' }}>◆ {a}</span>)}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-icon" style={{ background: 'rgba(249,168,212,0.12)', color: '#f9a8d4' }}>📑</div>
          <div className="card-title">Planned Report Sections</div>
        </div>
        <div className="tag-list">
          {(plan.expected_report_sections || []).map((s, i) => (
            <span key={i} className="tag" style={{ background: 'rgba(249,168,212,0.08)', color: '#f9a8d4', borderColor: 'rgba(249,168,212,0.2)' }}>
              {i + 1}. {s}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── Findings tab ──────────────────────────────────────────────────────────────
function FindingsTab({ summary }) {
  if (!summary) return <div className="empty-state"><div className="empty-icon">📝</div><p>No findings yet.</p></div>;
  return (
    <div className="fade-in">
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header">
          <div className="card-icon" style={{ background: 'rgba(134,239,172,0.12)', color: '#86efac' }}>💡</div>
          <div className="card-title">Executive Summary</div>
        </div>
        <p style={{ fontSize: '0.95rem', lineHeight: 1.8 }}>{summary.executive_summary}</p>
      </div>

      <div className="plan-grid">
        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(99,102,241,0.12)', color: '#a5b4fc' }}>📌</div>
            <div className="card-title">Key Findings</div>
          </div>
          <ul className="finding-list">
            {(summary.key_findings || []).map((f, i) => (
              <li key={i} className="finding-item"><span style={{ color: 'var(--accent-primary)', fontWeight: 700 }}>{i + 1}</span>{f}</li>
            ))}
          </ul>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(253,230,138,0.12)', color: '#fde68a' }}>📊</div>
            <div className="card-title">Notable Stats & Quotes</div>
          </div>
          <ul className="finding-list">
            {(summary.notable_quotes_or_stats || []).map((s, i) => (
              <li key={i} className="finding-item" style={{ fontStyle: 'italic', borderLeftColor: '#fde68a' }}>"{s}"</li>
            ))}
          </ul>
          {(!summary.notable_quotes_or_stats?.length) && <p style={{ fontSize: '0.85rem' }}>No specific statistics extracted.</p>}

          <div style={{ marginTop: 20 }}>
            <div className="card-header" style={{ borderBottom: 'none', marginBottom: 8, paddingBottom: 0 }}>
              <div className="card-icon" style={{ background: 'rgba(239,68,68,0.12)', color: '#fca5a5', width: 28, height: 28, fontSize: 13 }}>⚠</div>
              <div className="card-title" style={{ fontSize: '0.85rem' }}>Knowledge Gaps</div>
            </div>
            <ul className="finding-list">
              {(summary.knowledge_gaps || []).map((g, i) => (
                <li key={i} className="finding-item" style={{ borderLeftColor: '#ef4444' }}>{g}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {/* Themes */}
      {summary.themes && Object.keys(summary.themes).length > 0 && (
        <div className="card">
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(6,182,212,0.12)', color: '#67e8f9' }}>🗂️</div>
            <div className="card-title">Research Themes</div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {Object.entries(summary.themes).map(([theme, text], i) => (
              <div key={i} style={{ padding: '14px 18px', background: 'rgba(99,102,241,0.05)', borderRadius: 8, borderLeft: '3px solid var(--accent-primary)' }}>
                <div style={{ fontWeight: 700, color: '#a5b4fc', marginBottom: 6, fontSize: '0.9rem' }}>{theme}</div>
                <p style={{ fontSize: '0.88rem', lineHeight: 1.7, margin: 0 }}>{text}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Fact-check tab ────────────────────────────────────────────────────────────
function FactCheckTab({ factCheck }) {
  if (!factCheck) return <div className="empty-state"><div className="empty-icon">✅</div><p>No fact-check results yet.</p></div>;

  const confidence = factCheck.overall_confidence || 0;
  const circumference = 2 * Math.PI * 42;
  const dashOffset = circumference - (confidence / 100) * circumference;
  const labelClass = confidence >= 70 ? 'high' : confidence >= 45 ? 'medium' : 'low';
  const strokeColor = confidence >= 70 ? '#10b981' : confidence >= 45 ? '#f59e0b' : '#ef4444';

  return (
    <div className="fade-in">
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header">
          <div className="card-icon" style={{ background: 'rgba(16,185,129,0.12)', color: '#10b981' }}>🎯</div>
          <div className="card-title">Confidence Assessment</div>
        </div>
        <div className="confidence-ring">
          <div className="ring-chart">
            <svg viewBox="0 0 100 100" width="100" height="100">
              <circle className="ring-bg" cx="50" cy="50" r="42" />
              <circle
                className="ring-fill"
                cx="50" cy="50" r="42"
                stroke={strokeColor}
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
              />
            </svg>
            <div className="ring-value" style={{ color: strokeColor }}>
              {confidence}
              <span className="ring-label">%</span>
            </div>
          </div>
          <div className="confidence-details">
            <span className={`confidence-label-badge ${labelClass}`}>{factCheck.confidence_label || 'Medium'} Confidence</span>
            <p style={{ fontSize: '0.88rem', lineHeight: 1.7 }}>{factCheck.fact_check_summary}</p>
            <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Reliability Score:</span>
              <span style={{ fontWeight: 800, color: strokeColor, fontSize: '0.95rem' }}>
                {factCheck.reliability_score?.toFixed(1)}/10
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Verified findings */}
      {factCheck.verified_findings?.length > 0 && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="card-header">
            <div className="card-icon" style={{ background: 'rgba(134,239,172,0.12)', color: '#86efac' }}>📋</div>
            <div className="card-title">Verified Findings</div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {factCheck.verified_findings.map((item, i) => {
              const conf = item.confidence || 0;
              const color = conf >= 70 ? '#10b981' : conf >= 45 ? '#f59e0b' : '#ef4444';
              return (
                <div key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: 12, padding: '10px 14px', background: 'rgba(99,102,241,0.05)', borderRadius: 8 }}>
                  <div style={{ minWidth: 44, textAlign: 'center', padding: '2px 8px', borderRadius: 20, background: `${color}20`, color, fontWeight: 800, fontSize: '0.8rem' }}>
                    {conf}%
                  </div>
                  <div>
                    <div style={{ fontSize: '0.88rem', color: 'var(--text-primary)', fontWeight: 600, marginBottom: 4 }}>{item.finding}</div>
                    {item.notes && <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{item.notes}</div>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="bias-grid">
        <div className="bias-card bias">
          <h4>⚠️ Potential Biases</h4>
          <ul>
            {(factCheck.potential_biases || []).map((b, i) => <li key={i}>{b}</li>)}
          </ul>
        </div>
        <div className="bias-card alt">
          <h4>💡 Alternative Perspectives</h4>
          <ul>
            {(factCheck.alternative_perspectives || []).map((p, i) => <li key={i}>{p}</li>)}
          </ul>
        </div>
      </div>
    </div>
  );
}

// ── Sources tab ───────────────────────────────────────────────────────────────
function SourcesTab({ sources }) {
  if (!sources?.length) return <div className="empty-state"><div className="empty-icon">🌐</div><p>No sources collected yet.</p></div>;
  return (
    <div className="fade-in">
      <div className="stat-row" style={{ marginBottom: 20 }}>
        <div className="stat-card"><div className="stat-value">{sources.length}</div><div className="stat-label">Total Sources</div></div>
        <div className="stat-card"><div className="stat-value">{new Set(sources.map(s => new URL(s.url || 'http://x').hostname)).size}</div><div className="stat-label">Unique Domains</div></div>
        <div className="stat-card"><div className="stat-value">Web</div><div className="stat-label">Source Type</div></div>
      </div>
      <div className="sources-grid">
        {sources.map((s, i) => {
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
function ReportTab({ report }) {
  const [copied, setCopied] = useState(false);

  const copyReport = () => {
    navigator.clipboard.writeText(report?.report_markdown || '');
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (!report?.report_markdown) return <div className="empty-state"><div className="empty-icon">📄</div><p>Report not generated yet.</p></div>;

  return (
    <div className="fade-in">
      <div className="report-toolbar">
        <button className="copy-btn" onClick={copyReport} id="copy-report-btn">
          {copied ? '✓ Copied!' : '📋 Copy Markdown'}
        </button>
      </div>
      <div className="report-container">
        <div
          className="report-markdown"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(report.report_markdown) }}
        />
      </div>
    </div>
  );
}

// ── Main App ──────────────────────────────────────────────────────────────────
export default function App() {
  const [topic, setTopic]             = useState('');
  const [openaiKey, setOpenaiKey]     = useState('');
  const [tavilyKey, setTavilyKey]     = useState('');
  const [showKeys, setShowKeys]       = useState(false);
  const [jobs, setJobs]               = useState([]);
  const [activeJobId, setActiveJobId] = useState(null);
  const [jobData, setJobData]         = useState(null);
  const [submitting, setSubmitting]   = useState(false);
  const [error, setError]             = useState('');
  const [activeTab, setActiveTab]     = useState('plan');
  const [agentStatus, setAgentStatus] = useState({});
  const pollRef = useRef(null);

  // Derive result sections
  const plan       = jobData?.result?.plan;
  const summary    = jobData?.result?.summary;
  const factCheck  = jobData?.result?.fact_check;
  const report     = jobData?.result?.report;
  const sources    = jobData?.result?.summary?.sources || [];

  // ── Polling ────────────────────────────────────────────────────────────────
  const pollJob = useCallback(async (jobId) => {
    try {
      const res  = await fetch(`${API}/research/${jobId}`);
      const data = await res.json();
      setJobData(data);

      // Update job list entry
      setJobs(prev => prev.map(j => j.job_id === jobId ? { ...j, status: data.status } : j));

      // Update agent status from pipeline_log
      if (data.result?.pipeline_log) {
        const log = data.result.pipeline_log;
        const st = {};
        log.forEach(entry => {
          const id = LOG_TO_ID[entry.agent];
          if (id) st[id] = entry.status === 'done' ? 'done' : 'running';
        });
        setAgentStatus(st);
      }

      if (data.status === 'running' || data.status === 'pending') {
        // Update running agent status
        if (data.result?.pipeline_log) {
          const lastEntry = [...(data.result.pipeline_log || [])].reverse().find(e => e.status === 'running');
          if (lastEntry) {
            const id = LOG_TO_ID[lastEntry.agent];
            if (id) setAgentStatus(prev => ({ ...prev, [id]: 'running' }));
          }
        }
        pollRef.current = setTimeout(() => pollJob(jobId), 3000);
      } else {
        // Final: mark all done if completed
        if (data.status === 'completed') {
          setAgentStatus({ orchestrator:'done', searcher:'done', summarizer:'done', factchecker:'done', writer:'done' });
        }
        clearTimeout(pollRef.current);
      }
    } catch (e) {
      console.error('Poll error', e);
    }
  }, []);

  // Load jobs list on mount
  useEffect(() => {
    fetch(`${API}/jobs`)
      .then(r => r.json())
      .then(setJobs)
      .catch(() => {});
  }, []);

  // Cleanup polling on unmount
  useEffect(() => () => clearTimeout(pollRef.current), []);

  // ── Submit ─────────────────────────────────────────────────────────────────
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!topic.trim() || submitting) return;
    setError('');
    setSubmitting(true);
    setJobData(null);
    setAgentStatus({});
    setActiveTab('plan');

    try {
      const body = { topic: topic.trim() };
      if (openaiKey) body.openai_api_key = openaiKey;
      if (tavilyKey) body.tavily_api_key = tavilyKey;

      const res  = await fetch(`${API}/research`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json();

      if (!res.ok) throw new Error(data.detail || 'Request failed');

      const newJob = { job_id: data.job_id, topic: topic.trim(), status: 'pending' };
      setJobs(prev => [newJob, ...prev]);
      setActiveJobId(data.job_id);
      setJobData({ job_id: data.job_id, status: 'pending', topic: topic.trim() });

      // Start polling
      clearTimeout(pollRef.current);
      pollRef.current = setTimeout(() => pollJob(data.job_id), 2000);
    } catch (err) {
      setError(err.message || 'Failed to connect to backend. Is it running?');
    } finally {
      setSubmitting(false);
    }
  };

  const selectJob = async (jobId) => {
    clearTimeout(pollRef.current);
    setActiveJobId(jobId);
    setAgentStatus({});
    setActiveTab('plan');
    setJobData(null);
    await pollJob(jobId);
  };

  const isRunning = jobData?.status === 'running' || jobData?.status === 'pending';
  const isDone    = jobData?.status === 'completed';

  const TABS = [
    { id: 'plan',      icon: '🧠', label: 'Research Plan', show: true },
    { id: 'findings',  icon: '📝', label: 'Findings',      show: true },
    { id: 'factcheck', icon: '✅', label: 'Fact-Check',    show: true },
    { id: 'sources',   icon: '🌐', label: `Sources (${sources.length})`, show: true },
    { id: 'report',    icon: '📄', label: 'Full Report',   show: true },
  ];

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
          5-Agent AI System
        </div>
      </header>

      {/* Main */}
      <main className="main">
        {/* Hero */}
        <section className="hero">
          <div className="hero-eyebrow">✨ Powered by GPT-4o · Multi-Agent Pipeline</div>
          <h1>
            Research anything with <span className="gradient-text">5 AI Agents</span>
          </h1>
          <p>
            Our intelligent agents collaborate to search, analyse, verify, and synthesise information
            into a polished research report — automatically.
          </p>

          <div className="agent-pills">
            {AGENTS.map(a => (
              <div key={a.id} className={`agent-pill ${a.cls}`}>
                {a.icon} {a.name}
              </div>
            ))}
          </div>
        </section>

        {/* Search form */}
        <section className="search-section" id="search-section">
          <form onSubmit={handleSubmit}>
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

            {/* API key toggle */}
            <div className="api-keys-section">
              <button type="button" className="api-keys-toggle" onClick={() => setShowKeys(v => !v)}>
                🔑 {showKeys ? 'Hide' : 'Configure'} API Keys {showKeys ? '▲' : '▼'}
              </button>
              {showKeys && (
                <div className="api-keys-fields">
                  <div className="api-key-field">
                    <label htmlFor="openai-key-input">OpenAI API Key</label>
                    <input
                      id="openai-key-input"
                      className="api-key-input"
                      type="password"
                      placeholder="sk-..."
                      value={openaiKey}
                      onChange={e => setOpenaiKey(e.target.value)}
                    />
                  </div>
                  <div className="api-key-field">
                    <label htmlFor="tavily-key-input">Tavily API Key</label>
                    <input
                      id="tavily-key-input"
                      className="api-key-input"
                      type="password"
                      placeholder="tvly-..."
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
        {(jobs.length > 0 || jobData) && (
          <div className="layout-with-sidebar">
            {/* Main content area */}
            <div>
              {/* Pipeline progress */}
              {jobData && (
                <section className="pipeline-section fade-in">
                  <div className="section-title">
                    {isRunning ? '⚙️ Pipeline Running…' : isDone ? '✅ Pipeline Complete' : '❌ Pipeline Failed'}
                  </div>
                  <div className="pipeline-grid">
                    {AGENTS.map(a => <AgentPipelineCard key={a.id} agent={a} agentStatus={agentStatus} />)}
                  </div>

                  {jobData.status === 'failed' && jobData.error && (
                    <div className="error-banner" style={{ marginTop: 16 }}>
                      ❌ {jobData.error}
                    </div>
                  )}
                </section>
              )}

              {/* Results tabs */}
              {isDone && (
                <section className="results-section slide-up">
                  <div className="tabs">
                    {TABS.map(tab => (
                      <button
                        key={tab.id}
                        id={`tab-${tab.id}`}
                        className={`tab-btn ${activeTab === tab.id ? 'active' : ''}`}
                        onClick={() => setActiveTab(tab.id)}
                      >
                        {tab.icon} {tab.label}
                      </button>
                    ))}
                  </div>

                  <div className="tab-content">
                    {activeTab === 'plan'      && <PlanTab plan={plan} />}
                    {activeTab === 'findings'  && <FindingsTab summary={summary} />}
                    {activeTab === 'factcheck' && <FactCheckTab factCheck={factCheck} />}
                    {activeTab === 'sources'   && <SourcesTab sources={sources} />}
                    {activeTab === 'report'    && <ReportTab report={report} />}
                  </div>
                </section>
              )}
            </div>

            {/* Sidebar: previous jobs */}
            <aside className="sidebar">
              <div className="sidebar-title">📚 Recent Research</div>
              {jobs.map(job => (
                <div
                  key={job.job_id}
                  className={`job-item ${job.job_id === activeJobId ? 'active' : ''}`}
                  onClick={() => selectJob(job.job_id)}
                >
                  <div className="job-topic">{job.topic}</div>
                  <div className="job-meta">
                    <span className={`status-dot ${job.status}`} />
                    <span>{job.status}</span>
                  </div>
                </div>
              ))}
            </aside>
          </div>
        )}

        {/* Empty state when no research yet */}
        {jobs.length === 0 && !jobData && (
          <div className="empty-state fade-in">
            <div className="empty-icon">🔬</div>
            <h3 style={{ color: 'var(--text-primary)', marginBottom: 8 }}>Ready to research</h3>
            <p>Enter any topic above and our 5-agent system will get to work.</p>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="footer">
        Built with <span>ResearchMind</span> · Orchestrator → Web Searcher → Summarizer → Fact-Checker → Report Writer
      </footer>
    </div>
  );
}

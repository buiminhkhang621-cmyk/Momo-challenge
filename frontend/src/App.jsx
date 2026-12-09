import React, { useCallback, useEffect, useMemo, useState } from "react";
import { endpoints } from "./api.js";
import IncidentMemoryGraph from "./IncidentMemoryGraph.jsx";
import ReadinessEvidenceReview from "./ReadinessEvidenceReview.jsx";
import LiveMeeting from "./LiveMeeting.jsx";
import CaseLifecycle from "./CaseLifecycle.jsx";
import OperationsCharts from "./OperationsCharts.jsx";

const TODAY = () => new Intl.DateTimeFormat("sv-SE").format(new Date());
const STATUSES = ["TODO", "IN_PROGRESS", "DONE"];
const STATUS_LABELS = { TODO: "To do", IN_PROGRESS: "In progress", DONE: "Done" };
const isResolved = (x) => ["RESOLVED", "CLOSED"].includes(x);
const NEXT_STATUS = { TODO: "IN_PROGRESS", IN_PROGRESS: "DONE", DONE: null };
// Only shorten the label. Keep the full ID for API calls, database relations and links.
function caseLabel(id) {
  const value = String(id || "");
  const match = /^CASE-([a-f0-9]{32})$/i.exec(value);
  return match ? `CASE-${match[1].slice(0, 6).toUpperCase()}…${match[1].slice(-4).toUpperCase()}` : value;
}

const PRIORITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];
const MAX_MEETING_AUDIO_BYTES = 25 * 1024 * 1024;
const SUPPORTED_MEETING_AUDIO = new Set(["wav", "mp3", "m4a", "mp4", "webm", "ogg"]);

// Deadline warning for a task: overdue, or due within 2 days. Done tasks never warn.
function dueState(task, today) {
  if (!task.due_date || task.status === "DONE") return null;
  const diff = Math.round((new Date(task.due_date) - new Date(today)) / 86400000);
  if (Number.isNaN(diff)) return null;
  if (diff < 0) return { kind: "overdue", label: `Overdue ${-diff}d` };
  if (diff <= 2) return { kind: "soon", label: diff === 0 ? "Due today" : `Due in ${diff}d` };
  return null;
}
function Skeleton({ lines = 3, className = "" }) {
  return <div className={`skeleton-block ${className}`} aria-hidden="true">
    {Array.from({ length: lines }, (_, i) => <span key={i} className="skeleton" style={{ width: `${96 - i * 13}%` }} />)}
  </div>;
}

export default function App({ onHome }) {
  const [view, setView] = useState("overview");
  const [drawer, setDrawer] = useState(false);
  const [mode, setMode] = useState("chat");
  const [liveActive, setLiveActive] = useState(false);
  const [cases, setCases] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [attention, setAttention] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [analyticsUnavailable, setAnalyticsUnavailable] = useState(false);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState(null);
  const [taskFilter, setTaskFilter] = useState("ALL");
  const [editingTaskId, setEditingTaskId] = useState(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [chatResults, setChatResults] = useState([]);
  const [meetingText, setMeetingText] = useState("");
  const [meetingFile, setMeetingFile] = useState(null);
  const [meetingDate, setMeetingDate] = useState(TODAY());
  const [proposal, setProposal] = useState(null);
  const [editedCase, setEditedCase] = useState(null);
  const [editedTasks, setEditedTasks] = useState([]);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("Working…");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [casePanel, setCasePanel] = useState({ open: false, loading: false, data: null, error: "" });
  const [loadingData, setLoadingData] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [taskQuery, setTaskQuery] = useState("");
  const [editingAssignee, setEditingAssignee] = useState("");
  const [editingDue, setEditingDue] = useState("");
  const [leaving, setLeaving] = useState(null);
  const [serverStatus, setServerStatus] = useState(null);
  useEffect(() => {
    let active = true;
    const check = () => endpoints.health()
      .then(data => { if (active) setServerStatus(data); })
      .catch(() => { if (active) setServerStatus({ status: "unavailable" }); });
    check();
    const timer = setInterval(check, 60000);
    return () => { active = false; clearInterval(timer); };
  }, []);

  
  const refresh = useCallback(async () => {
    // Analytics is optional and must not block the incident and task lists.
    const analyticsRequest = endpoints.analytics()
      .then(data => {
        if (!Number.isFinite(data?.cases?.total) ||
            !data.cases.by_status || !data.cases.by_priority) {
          throw new Error("Invalid analytics response.");
        }
        setAnalytics(data);
        setAnalyticsUnavailable(false);
      })
      .catch(() => {
        setAnalytics(null);
        setAnalyticsUnavailable(true);
      });

    try {
      const [c, t, a] = await Promise.all([
        endpoints.cases(),
        endpoints.tasks(),
        endpoints.attention(),
      ]);

      setCases(c.items || []);
      setTasks(t.items || []);
      setAttention(a);
      setError("");
      setLoadFailed(false);
    } catch (e) {
      setError(e.message);
      setLoadFailed(true);
    } finally {
      setLoadingData(false);
    }

    await analyticsRequest;
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const analyticsReady = !analyticsUnavailable && !!analytics?.cases;
  const statusCounts = analytics?.cases?.by_status ?? {};
  const priorityCounts = analytics?.cases?.by_priority ?? {};

  const total = analyticsReady ? analytics.cases.total : null;
  const resolved = analyticsReady
    ? (statusCounts.RESOLVED ?? 0) + (statusCounts.CLOSED ?? 0)
    : null;
  const active = analyticsReady
    ? (statusCounts.IN_PROGRESS ?? 0) + (statusCounts.PENDING_VERIFICATION ?? 0)
    : null;
  const open = analyticsReady ? (statusCounts.OPEN ?? 0) : null;

  const byPriority = PRIORITIES.map(p => ({
    p,
    n: analyticsReady ? (priorityCounts[p] ?? 0) : null,
  }));

  const today = TODAY();
  const visibleTasks = useMemo(() => {
    const q = taskQuery.trim().toLowerCase();
    return tasks.filter(t => (taskFilter === "ALL" || t.status === taskFilter)
      && (!q || [t.title, t.assignee, t.case_id].some(v => String(v || "").toLowerCase().includes(q))));
  }, [tasks, taskFilter, taskQuery]);
  const taskCounts = useMemo(() => ({ ALL: tasks.length, ...Object.fromEntries(STATUSES.map(s => [s, tasks.filter(t => t.status === s).length])) }), [tasks]);

  async function run(operation, label = "Working…") {
    if (busy) return;
    setBusyLabel(label);
    setBusy(true); setError(""); setNotice("");
    try { await operation(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  function doSearch(e) {
    e.preventDefault();
    if (!query.trim()) { setSearchResults(null); return; }
    run(async () => { const r = await endpoints.search(query.trim()); setSearchResults(r.items || []); });
  }
  function doChat(e) {
    e.preventDefault();
    const message = chatInput.trim(); if (!message) return;
    run(async () => {
      const result = await endpoints.chat(message);
      setChatResults(prev => [...prev, { question: message, ...result }]);
      setChatInput("");
    });
  }
  function applyMeetingProposal(r) {
    setProposal(r);
    setEditedCase({ title: r.proposed_case?.title || "", description: r.proposed_case?.description || "", category: r.proposed_case?.category || "GENERAL", priority: r.proposed_case?.priority || "MEDIUM" });
    setEditedTasks((r.proposed_tasks || []).filter(t => t.routing_label !== "AI_READ_ONLY").map(t => ({ title: t.title || "", description: t.description || null, assignee: t.assignee || "", due_date: t.due_date || "", source_excerpt: t.source_excerpt || null })));
  }
  function selectMeetingFile(event) {
    const selected = event.target.files?.[0] || null;
    if (!selected) { setMeetingFile(null); return; }
    const extension = selected.name.split(".").pop()?.toLowerCase();
    if (!SUPPORTED_MEETING_AUDIO.has(extension)) {
      setMeetingFile(null);
      event.target.value = "";
      setError("Unsupported format. Use WAV, MP3, M4A, MP4, WebM or OGG.");
      return;
    }
    if (selected.size === 0 || selected.size > MAX_MEETING_AUDIO_BYTES) {
      setMeetingFile(null);
      event.target.value = "";
      setError("Recording must be non-empty and no larger than 25 MB.");
      return;
    }
    setMeetingFile(selected);
    setError("");
  }

  function analyze(e) {
    e.preventDefault();
    const text = meetingText.trim();
    if (!text && !meetingFile) return setError("Nhập transcript hoặc chọn audio.");
    run(async () => {
      const form = new FormData();
      form.set("meeting_date", meetingDate);
      if (text) {
        // Do not upload unused audio; transcript always takes priority.
        form.set("transcript", text);
      } else if (meetingFile) {
        form.set("file", meetingFile);
      }
      applyMeetingProposal(await endpoints.analyze(form));
    }, text ? "Extracting incidents and tasks…" : "Uploading audio and transcribing with Whisper…");
  }
  function handleLiveTranscript(transcript) {
    // Live ASR is read-only. Analyze text using the existing human-review pipeline.
    setMeetingText(transcript);
    setMeetingFile(null);
    setProposal(null);
    setEditedCase(null);
    setEditedTasks([]);
    setMode("meeting");
    run(async () => {
      const form = new FormData();
      form.set("meeting_date", meetingDate);
      form.set("transcript", transcript);
      applyMeetingProposal(await endpoints.analyze(form));
    }, "Analyzing live meeting transcript…");
  }
  function approve() {
    if (busy || !proposal || !editedCase) return;

    run(async () => {
      const source = (
        proposal.transcript || meetingText
      ).trim();

      const reviewedTasks = editedTasks.map(t => ({
        ...t,
        assignee: t.assignee?.trim() || null,
        due_date: t.due_date || null,
      }));

      // Mandatory fields
      if (!editedCase.title.trim() ||
          !editedCase.description.trim() ||
          !source ||
          reviewedTasks.some(t => !t.title.trim())) {
        throw new Error("Missing required Case/Task information.");
      }

      // Readiness is read-only
      const readiness = await endpoints.check({
        title: editedCase.title,
        description: editedCase.description,
        source_content: source,
        tasks: reviewedTasks,
      });

      const missing = readiness.missing_fields || [];

      // Allow incomplete operational information,
      // but require explicit human confirmation.
      if (missing.length > 0) {
        const confirmed = window.confirm(
          `Information needs clarification:\n` +
          missing.join("\n") +
          `\n\nSave this incident anyway?`
        );
        if (!confirmed) return;
      }

      // Only this request writes to SQL
      const result = await endpoints.approve({
        actor: "Demo reviewer",
        reviewed_case: editedCase,
        reviewed_tasks: reviewedTasks,
        source_type: "MEETING",
        source_content: source,
      });

      setNotice(`Saved ${caseLabel(result.case.case_id)}`);
      setProposal(null);
      setEditedCase(null);
      setEditedTasks([]);
      setSearchResults(null);

      await refresh();
    });
  }
  function changeTaskStatus(task, status) {
    if (NEXT_STATUS[task.status] !== status) {
      setError("Invalid status transition. Please follow To do → In progress → Done.");
      return;
    }
    run(async () => { await endpoints.status(task.task_id, status); await refresh(); });
  }
  function startEditTask(task) {
    setEditingTaskId(task.task_id);
    setEditingTitle(task.title || "");
    setEditingAssignee(task.assignee || "");
    setEditingDue(task.due_date || "");
  }
  function saveTask(taskId) {
    const title = editingTitle.trim();
    if (!title || title.length > 250) {
      setError("Task title must contain 1–250 characters.");
      return;
    }
    // Only send fields that have a value: the backend treats missing fields as "unchanged".
    const changes = { title };
    if (editingAssignee.trim()) changes.assignee = editingAssignee.trim();
    if (editingDue) changes.due_date = editingDue;
    run(async () => {
      await endpoints.updateTask(taskId, changes);
      setEditingTaskId(null);
      setEditingTitle("");
      await refresh();
    });
  }
  function openAI(selected = "chat") { setMode(selected); setDrawer(true); setError(""); }
  function closeAI() {
    if (liveActive) {
      setError("End the live meeting before closing the assistant.");
      return;
    }
    setLeaving("ai");
    setTimeout(() => { setDrawer(false); setLeaving(null); }, 170);
  }
  function closeCase() {
    setLeaving("case");
    setTimeout(() => { setCasePanel({ open: false, loading: false, data: null, error: "" }); setLeaving(null); }, 170);
  }
  useEffect(() => {
    if (!drawer && !casePanel.open) return undefined;
    const handleEscape = (event) => {
      if (event.key === "Escape") { if (!liveActive) setDrawer(false); setCasePanel({ open: false, loading: false, data: null, error: "" }); }
    };
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [drawer, casePanel.open, liveActive]);

  async function openCase(caseId) {
    if (!caseId) return;
    setDrawer(false);
    setCasePanel({ open: true, loading: true, data: null, error: "" });
    try {
      const data = await endpoints.caseDetail(caseId);
      setCasePanel({ open: true, loading: false, data, error: "" });
    } catch (err) {
      setCasePanel({ open: true, loading: false, data: null, error: err.message });
    }
  }

async function reloadCaseDetail(caseId) {
  const updated = await endpoints.caseDetail(caseId);

  setCasePanel(previous =>
    previous.open && previous.data?.case_id === caseId
      ? { ...previous, data: updated }
      : previous
  );

  await refresh();
}

  return <div className="shell">
    <aside className="side">
      <button className="brand-side" type="button" onClick={onHome} title="Back to Get Started" aria-label="Back to FlowOps welcome">
        <img src="/flowops-logo.png" alt="" width="36" height="36" />
        <span>FLOWOPS</span>
      </button>
      <div className="side-label">WORKSPACE</div>
      <div className="side-links" aria-label="Main navigation">
        <button className={view === "overview" ? "nav active" : "nav"} onClick={() => setView("overview")}>Overview</button>
        <button className={view === "tasks" ? "nav active" : "nav"} onClick={() => setView("tasks")}>Task board</button>
      </div>
    </aside>
    <main className="main">
      <div className="notice" role="status">
        Backend: {serverStatus ? serverStatus.status === "ok" ? "online" : "unavailable; retry shortly" : "connecting"}.
        {serverStatus?.demo_mode && " Public demo: fictional data only. Search and preview proposals; saving changes and audio uploads are disabled. Run locally for the full workflow."}
      </div>
      {error && <div role="alert" className="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}
      {notice && <div role="status" className="notice">{notice}</div>}
      {view === "overview" ? <>
        <section className="search-hero" aria-label="Find incidents">
          <img className="hero-logo" src="/flowops-logo.png" alt="FlowOps logo" width="76" height="76" />
          <h1 className="product-wordmark">FLOWOPS</h1>
          <p>Find an issue. Track what happens next.</p>
          <form className="search" onSubmit={doSearch} role="search">
            <input aria-label="Search incidents" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search incident, machine or batch code" />
            <button disabled={busy} type="submit">Search ↗</button>
          </form>
        </section>
        <div className="overview-grid">
          <section className="attention"><div className="eyebrow">NEEDS ATTENTION / NEXT 48H</div>
            {loadingData ? <Skeleton lines={4} /> : <>
              <div className="attention-lead"><strong>{attention?.summary?.overdue_count ?? "—"}</strong><span>overdue tasks</span></div>
              <div className="attention-row"><span>Due within 48 hours</span><strong>{attention?.summary?.due_soon_count ?? "—"}</strong></div>
              <div className="attention-row"><span>Missing a deadline</span><strong>{attention?.summary?.missing_deadline_count ?? "—"}</strong></div>
              {[...(attention?.overdue || []), ...(attention?.due_soon || [])].slice(0, 4).map(t => {
                const late = t.days_overdue !== undefined;
                return <button type="button" key={t.task_id} className={`attention-item ${late ? "overdue" : "soon"}`} onClick={() => openCase(t.case_id)} title={t.title}>
                  <span className="attention-item-title">{t.title}</span>
                  <span className={`badge ${late ? "overdue" : "soon"}`}>{late ? `${t.days_overdue}d overdue` : t.days_left === 0 ? "Due today" : `${t.days_left}d left`}</span>
                </button>;
              })}
              {attention && !attention.overdue?.length && !attention.due_soon?.length && <p className="helper">Nothing is overdue or due in the next 48 hours.</p>}
            </>}
          </section>
          <section className="hero"><div className="eyebrow">INCIDENTS ON RECORD</div>
            {analyticsUnavailable && <div className="state-card" role="status"><strong>Analytics unavailable</strong><p>Aggregate statistics could not be loaded. Incident and task records remain available if their requests succeed.</p><button type="button" className="btn" onClick={refresh}>Retry ↻</button></div>}
            <div className="metric"><strong>{total === null ? "—" : total}</strong><span>total</span></div>
            <div className="statusbar" aria-label={`${resolved === null ? "—" : resolved} resolved, ${active === null ? "—" : active} active, ${open === null ? "—" : open} open`}>
              {total !== null && total > 0 && <><div className="seg resolved" style={{ width: `${(resolved ?? 0) / total * 100}%` }}/><div className="seg active" style={{ width: `${(active ?? 0) / total * 100}%` }}/><div className="seg open" style={{ width: `${(open ?? 0) / total * 100}%` }}/></>}
            </div>
            <div className="legend"><span><i className="dot resolved"/>Resolved {resolved === null ? "—" : resolved}</span><span><i className="dot active"/>Active {active === null ? "—" : active}</span><span><i className="dot open"/>Open {open === null ? "—" : open}</span></div>
            <div className="eyebrow chart-title">BY PRIORITY</div>
            <div className="bars" role="img" aria-label={byPriority.map(x => `${x.p} ${x.n === null ? "—" : x.n}`).join(", ")}>
              {byPriority.map(({ p, n }) => <div className="bar-row" key={p}><span>{p}</span><div className="bar-track"><div className="bar-fill" style={{ width: `${total > 0 && n !== null ? (n / total) * 100 : 0}%` }} /></div><strong>{n === null ? "—" : n}</strong></div>)}
            </div>
          </section>
        </div>
        {analyticsReady && <OperationsCharts data={analytics} />}
        <section className="records"><div className="section-title"><h2>Incident register</h2><div><button className="text-btn" onClick={() => openAI("live")}>● Live meeting</button><button className="text-btn" onClick={() => openAI("meeting")}>+ Add meeting</button></div></div>
          <div className="table-wrap"><table><thead><tr><th>Incident</th><th>Status</th><th>Priority</th><th>Reference</th></tr></thead>
            <tbody>{(searchResults ?? cases).map(c => <tr key={c.case_id}><td className="strong">{c.title}</td><td>{c.status?.replaceAll("_", " ")}</td><td>{c.priority}</td><td className="mono"><button className="case-link" type="button" onClick={() => openCase(c.case_id)} title={c.case_id} aria-label={`Open ${c.case_id}`}>{caseLabel(c.case_id)}</button></td></tr>)}</tbody></table>
            {loadingData && <Skeleton lines={5} className="table-skel" />}
            {!loadingData && loadFailed && cases.length === 0 && <div className="state-card" role="alert"><strong>Couldn't load incidents</strong><p>Check that the backend is running, then try again.</p><button className="btn" onClick={() => { setLoadingData(true); refresh(); }}>Retry ↻</button></div>}
            {!loadingData && !loadFailed && (searchResults ?? cases).length === 0 && <div className="state-card"><strong>{searchResults ? "No matching incidents" : "No incidents yet"}</strong><p>{searchResults ? "Try a machine name, batch code or different keywords." : "Add meeting notes and approve a proposal to create the first incident."}</p>{searchResults ? <button className="btn" onClick={() => { setSearchResults(null); setQuery(""); }}>Clear search</button> : <button className="btn primary" onClick={() => openAI("meeting")}>+ Add meeting</button>}</div>}
          </div>
        </section>
      </> : <>
        <div className="section-title heading"><h1>Task board</h1><button className="text-btn" onClick={refresh}>Refresh ↻</button></div>
        <input className="task-search" type="search" aria-label="Search tasks" placeholder="Search task, assignee or case" value={taskQuery} onChange={e => setTaskQuery(e.target.value)} />
        <div className="tabs" role="group" aria-label="Filter tasks">{["ALL", ...STATUSES].map(s => <button key={s} className={taskFilter === s ? "tab selected" : "tab"} onClick={() => setTaskFilter(s)}>{s === "ALL" ? "All" : STATUS_LABELS[s]} <span className="tab-count">{taskCounts[s]}</span></button>)}</div>
        <div className="table-wrap"><table className="task-table"><thead><tr><th>Task</th><th>Assigned</th><th>Due</th><th>Case</th><th>Status</th></tr></thead><tbody>
          {visibleTasks.map(t => <tr key={t.task_id}>
            <td className="strong task-cell">
              {editingTaskId === t.task_id ? (
                <div className="task-inline-editor">
                  <input aria-label="Edit task title" autoFocus maxLength={250} value={editingTitle}
                    onChange={e => setEditingTitle(e.target.value)}
                    onKeyDown={e => { if (e.key === "Enter") saveTask(t.task_id); if (e.key === "Escape") setEditingTaskId(null); }} />
                  <div className="task-edit-extra">
                    <input aria-label="Assignee" placeholder="Assignee" value={editingAssignee} onChange={e => setEditingAssignee(e.target.value)} />
                    <input aria-label="Due date" type="date" value={editingDue} onChange={e => setEditingDue(e.target.value)} />
                  </div>
                  <button type="button" disabled={busy} onClick={() => saveTask(t.task_id)}>Save</button>
                  <button type="button" disabled={busy} onClick={() => setEditingTaskId(null)}>Cancel</button>
                </div>
              ) : (
                <div className="task-title-wrap">
                  <span className="task-title" title={t.title}>{t.title}</span>
                  <button className="task-edit-button" type="button" disabled={busy}
                    aria-label={`Edit title for ${t.title}`} onClick={() => startEditTask(t)}>Edit</button>
                </div>
              )}
            </td>
            <td>{t.assignee || "Unassigned"}</td>
            <td className="mono">{t.due_date || "—"}{(() => { const d = dueState(t, today); return d ? <span className={`badge ${d.kind}`}>{d.label}</span> : null; })()}</td>
            <td className="mono"><button className="case-link" type="button" title={t.case_id}
              aria-label={`Open ${t.case_id}`} onClick={() => openCase(t.case_id)}>{caseLabel(t.case_id)}</button></td>
            <td><select aria-label={`Status for ${t.title}`} disabled={busy || !NEXT_STATUS[t.status]}
                value={t.status} onChange={e => changeTaskStatus(t, e.target.value)}>
              <option value={t.status}>{STATUS_LABELS[t.status]}</option>
              {NEXT_STATUS[t.status] && <option value={NEXT_STATUS[t.status]}>{STATUS_LABELS[NEXT_STATUS[t.status]]}</option>}
            </select></td>
          </tr>)}
        </tbody></table>{loadingData && <Skeleton lines={5} className="table-skel" />}
          {!loadingData && loadFailed && tasks.length === 0 && <div className="state-card" role="alert"><strong>Couldn't load tasks</strong><p>Check that the backend is running, then try again.</p><button className="btn" onClick={() => { setLoadingData(true); refresh(); }}>Retry ↻</button></div>}
          {!loadingData && !loadFailed && visibleTasks.length === 0 && <div className="state-card"><strong>{tasks.length === 0 ? "No tasks yet" : "No tasks match"}</strong><p>{tasks.length === 0 ? "Tasks appear here after you approve a meeting proposal." : "Change the filter or search to see more tasks."}</p>{tasks.length > 0 && <button className="btn" onClick={() => { setTaskFilter("ALL"); setTaskQuery(""); }}>Reset filters</button>}</div>}</div>
      </>}
    </main>
    {drawer && <><button className={`scrim${leaving === "ai" ? " leaving" : ""}`} aria-label="Close assistant" onClick={closeAI}/><aside className={`drawer${leaving === "ai" ? " leaving" : ""}`} role="dialog" aria-modal="true" aria-label="FlowOps assistant">
      <header className="drawer-head"><div><div className="eyebrow">FLOWOPS / ASSISTANT</div><h2>AI workspace</h2></div><button className="close" aria-label="Close" onClick={closeAI}>×</button></header>
      <div className="tabs"><button disabled={liveActive} className={mode === "chat" ? "tab selected" : "tab"} onClick={() => setMode("chat")}>Search & ask</button><button disabled={liveActive} className={mode === "meeting" ? "tab selected" : "tab"} onClick={() => setMode("meeting")}>Meeting intake</button><button className={mode === "live" ? "tab selected" : "tab"} onClick={() => setMode("live")}>Live meeting</button></div>
      <div className="drawer-body">{mode === "chat" ? <>
        <p className="helper">Find previous incidents and outstanding work. Answers use saved records.</p>
        {chatResults.length === 0 && !busy && <div className="chips">{["Which issues came up with machine A?", "Which tasks are overdue?", "Show unresolved incidents"].map(q => <button key={q} type="button" className="chip" onClick={() => setChatInput(q)}>{q}</button>)}</div>}
        {chatResults.map((r, i) => <div className="chat-result" key={i}><div className="eyebrow">YOU ASKED</div><p>{r.question}</p><div className="eyebrow">FLOWOPS</div><p>{r.answer}</p>{(r.citations || []).map((c, j) => <div className="source" key={j}>{c.case_id ? <button type="button" className="case-link" onClick={() => openCase(c.case_id)} title={c.case_id} aria-label={`Open ${c.case_id}`}>{caseLabel(c.case_id)}</button> : <span>{c.title || "Reference"}</span>}{c.title && <p>{c.title}</p>}{(c.sources || []).map((s, k) => <p key={s.source_id || k}>Source {s.source_id || ""}: {s.excerpt}</p>)}</div>)}</div>)}        <form className="chat-form" onSubmit={doChat}><textarea aria-label="Ask about incidents" value={chatInput} onChange={e => setChatInput(e.target.value)} placeholder="Which issues came up with machine A?" rows={3}/><button className="btn primary" disabled={busy || !chatInput.trim()}>Search records ↗</button></form>
      </> : mode === "live" ? <LiveMeeting onComplete={handleLiveTranscript} onActiveChange={setLiveActive} disabled={busy} /> : <>
        <p className="helper">Paste meeting notes or attach audio. Nothing is saved before approval.</p>
        <form onSubmit={analyze} className="intake-form"><label>Meeting date<input type="date" value={meetingDate} onChange={e => setMeetingDate(e.target.value)} required/></label>
          <label>Meeting transcript<textarea rows={6} placeholder="Machine A is vibrating. Lan will inspect it on Friday..." value={meetingText} onChange={e => setMeetingText(e.target.value)}/></label>
          <label>Recording (optional)<input type="file" accept=".wav,.mp3,.m4a,.mp4,.webm,.ogg" onChange={selectMeetingFile}/></label>
          <p className="helper">WAV, MP3, M4A, MP4, WebM or OGG · max 25 MB. Use recordings only with participants' consent.</p>
          {meetingFile && <p className="helper">Selected: {meetingFile.name} ({(meetingFile.size / 1024 / 1024).toFixed(1)} MB)</p>}
          {meetingFile && meetingText.trim() && <p className="helper" role="status">You provided both text and audio. The typed transcript takes priority; this audio will NOT be uploaded or transcribed.</p>}
          <button className="btn primary" type="submit" disabled={busy}>Analyze meeting ↗</button>
        </form>

{proposal && (
  <section className="review" aria-label="Analysis provenance">
    <div className="eyebrow">ANALYSIS / PROVENANCE</div>
    <p className="helper">ASR: {proposal.asr_provider || "not reported"} · Case engine: {proposal.extraction_engines?.case || "not reported"} · Task engine: {proposal.extraction_engines?.tasks || "not reported"}</p>
    {Object.values(proposal.extraction_engines || {}).some(engine => String(engine).toLowerCase().includes("offline")) &&
      <p className="helper" role="status">Offline extraction was used for at least one proposal. Review carefully; this is not a confirmed Gemini result.</p>}
    {(proposal.analysis_warnings || []).filter(w => !String(w).includes("AI chỉ đề xuất")).slice(0, 3).map((warning, i) => (
      <p className="helper" role="status" key={i}>{warning}</p>
    ))}
  </section>
)}

{proposal?.ai_completed?.length > 0 && (
  <section className="review">
    <div className="eyebrow">AI COMPLETED TASKS</div>

    {proposal.ai_completed.map((item, i) => (
      <div className="chat-result" key={i}>
        <strong>
          {item.tool === "SEARCH_CASES"
            ? "Incident Search"
            : item.tool === "MEETING_RECAP"
              ? "Meeting Recap"
              : item.task_title || "AI Task"}
        </strong>

        <p>Status: {item.status}</p>

        {item.status === "FAILED" && (
          <p className="helper">
            {item.reason || "Task execution failed."}
          </p>
        )}

        {item.tool === "SEARCH_CASES" &&
          item.status === "COMPLETED" && (
          <div>
            {(item.output?.results || []).length === 0 && (
              <p>No related incidents found.</p>
            )}

            {(item.output?.results || []).map(hit => (
              <div className="source" key={hit.case_id}>
                <button
                  type="button"
                  className="case-link"
                  onClick={() => openCase(hit.case_id)}
                  title={hit.case_id}
                  aria-label={`Open ${hit.case_id}`}
                >
                  {caseLabel(hit.case_id)}
                </button>

                <p>{hit.title}</p>
                <small>{hit.excerpt}</small>
              </div>
            ))}
          </div>
        )}

        {item.tool === "MEETING_RECAP" &&
          item.status === "COMPLETED" && (
          <div className="source">
            <strong>Action items</strong>

            {(item.output?.action_items || []).map((task, index) => (<p key={index}>{index + 1}. {task.title}{" — "}{task.assignee || "Unassigned"}{" · "}{task.due_date || "No deadline"}</p>))}<p className="helper">Draft based on meeting notes.</p></div>)}</div>))}</section>)}
        {proposal && <IncidentMemoryGraph proposal={proposal} draftTitle={editedCase?.title} onOpenCase={openCase} caseLabel={caseLabel} />}
        {proposal && editedCase && <ReadinessEvidenceReview
          proposal={proposal}
          editedCase={editedCase}
          editedTasks={editedTasks}
          onCaseChange={(changes) => setEditedCase((previous) => ({ ...previous, ...changes }))}
          onTaskChange={(index, changes) => setEditedTasks((previous) => previous.map((task, i) => i === index ? { ...task, ...changes } : task))}
          onApprove={approve}
          busy={busy}
        />}
      </>}
      </div>
      {busy && <div role="status" className="loading"><span className="spinner" aria-hidden="true" />{busyLabel}</div>}
      {error && <div role="alert" className="drawer-error">{error}</div>}
    </aside></>}
    {casePanel.open && <>
      <button className={`scrim${leaving === "case" ? " leaving" : ""}`} aria-label="Close case details" onClick={closeCase}/>
      <aside className={`drawer case-drawer${leaving === "case" ? " leaving" : ""}`} role="dialog" aria-modal="true" aria-label="Case details">
        <header className="drawer-head"><div><div className="eyebrow">INCIDENT / SOURCE RECORD</div><h2>{casePanel.data?.case_id ? caseLabel(casePanel.data.case_id) : "Case details"}</h2></div><button className="close" aria-label="Close case details" onClick={closeCase}>×</button></header>
        <div className="drawer-body">
          {casePanel.loading && <p role="status">Loading case...</p>}
          {casePanel.error && <p role="alert">{casePanel.error}</p>}
          {casePanel.data && (
          <CaseLifecycle
            data={casePanel.data}
            onUpdated={() =>
              reloadCaseDetail(casePanel.data.case_id)
            }
          />
        )}
        </div>
      </aside>
    </>}
  </div>;
}

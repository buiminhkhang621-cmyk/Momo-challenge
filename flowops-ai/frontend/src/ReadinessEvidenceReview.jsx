import React, { useEffect, useMemo, useState } from "react";
import { endpoints } from "./api.js";
import "./readiness-evidence.css";

/* Same literal-text comparison used by backend approval for excerpt_verified.
   This checks quotation provenance, NOT the factual truth of an AI-suggested task. */
export function excerptMatchesTranscript(transcript, excerpt) {
  const normalize = (value) => String(value || "").trim().replace(/\s+/g, " ");
  const original = normalize(transcript);
  const quote = normalize(excerpt);
  return Boolean(original && quote && original.includes(quote));
}

function missingForTask(fields, index, name) {
  return fields.includes(`tasks[${index}].${name}`);
}

function EvidenceState({ excerpt, transcript }) {
  const cleanExcerpt = String(excerpt || "").trim();
  const verified = excerptMatchesTranscript(transcript, cleanExcerpt);
  return (
    <div className={verified ? "re-evidence re-verified" : "re-evidence re-unverified"}>
      <div className="re-evidence-head">
        <span className="re-kicker">SOURCE EVIDENCE</span>
        <span className={verified ? "re-pill re-good" : "re-pill re-warn"}>
          {verified ? "Verbatim match" : cleanExcerpt ? "Quote not found in transcript" : "No quote provided"}
        </span>
      </div>
      {cleanExcerpt && <blockquote>{cleanExcerpt}</blockquote>}
      <p className="re-hint">
        {verified
          ? "The quoted text appears in this meeting transcript. Verify that it supports the task."
          : cleanExcerpt
            ? "This quote was not found verbatim. Correct the quote or verify the source before approval."
            : "Add an exact quote from the transcript if this task has an identifiable source."}
      </p>
    </div>
  );
}

/**
 * Read-only readiness check, editable AI suggestions, transparent source quotes.
 * No database writes; the parent owns the existing approve() flow.
 */
export default function ReadinessEvidenceReview({
  proposal,
  editedCase,
  editedTasks,
  onCaseChange,
  onTaskChange,
  onApprove,
  busy,
}) {
  const [readiness, setReadiness] = useState(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState("");
  const transcript = String(proposal?.transcript || "");

  useEffect(() => {
    if (!proposal || !editedCase) return;
    let active = true;
    setChecking(true);
    setReadiness(null); // never display a stale READY result after editing
    setCheckError("");
    const handle = setTimeout(() => {
      endpoints.check({
        title: editedCase.title,
        description: editedCase.description,
        source_content: transcript,
        tasks: editedTasks.map((task) => ({
          title: task.title,
          assignee: task.assignee?.trim() || null,
          due_date: task.due_date || null,
        })),
      })
        .then((response) => { if (active) setReadiness(response); })
        .catch((error) => {
          if (active) setCheckError(error.message || "Readiness check failed");
        })
        .finally(() => { if (active) setChecking(false); });
    }, 350);
    return () => { active = false; clearTimeout(handle); };
  }, [proposal, editedCase, editedTasks, transcript]);

  const missing = readiness?.missing_fields || [];
  const sourceIsMissing = !transcript.trim();
  const needsAttention = editedTasks.filter((task) => !task.assignee?.trim() || !task.due_date).length;
  const allQuotesMatched = editedTasks.every(
    (task) => !task.source_excerpt || excerptMatchesTranscript(transcript, task.source_excerpt)
  );
  const hasRequiredFields = Boolean(
    editedCase?.title?.trim() && editedCase?.description?.trim() && !sourceIsMissing &&
    editedTasks.every((task) => task.title?.trim() && task.title.trim().length <= 250)
  );

  const label = useMemo(() => {
    if (checking) return "Checking...";
    if (checkError) return "Check unavailable";
    if (readiness?.ready_for_approval) return "Ready for review";
    return "Needs clarification";
  }, [checking, checkError, readiness]);

  return (
    <section className="review re-panel" aria-label="Readiness and source evidence review">
      <div className="re-header">
        <div>
          <div className="eyebrow">HUMAN REVIEW / AI READINESS</div>
          <h3>Confirm before saving</h3>
          <p className="re-hint">AI proposals are drafts. Fields and source quotes can be corrected before approval.</p>
        </div>
        <span className={`re-pill ${readiness?.ready_for_approval && !checking ? "re-good" : "re-warn"}`} aria-live="polite">{label}</span>
      </div>

      <div className="re-summary" aria-label="Readiness overview">
        <div><strong>{editedTasks.length}</strong><span>Human tasks</span></div>
        <div><strong>{needsAttention}</strong><span>Missing owner/date</span></div>
        <div><strong>{editedTasks.filter(task => excerptMatchesTranscript(transcript, task.source_excerpt)).length}</strong><span>Matched quotes</span></div>
      </div>

      {checkError && <p role="alert" className="re-alert">Readiness API error: {checkError}. Approval still performs a separate readiness check.</p>}
      {!checking && !checkError && missing.length > 0 && (
        <div className="re-alert" role="status">
          <strong>Before assigning work, clarify:</strong>
          <ul>
            {missing.map((field) => <li key={field}>{field.startsWith("tasks[") ? field.replace(/^tasks\[(\d+)\]/, (_m, i) => `Task ${Number(i) + 1}`) : field}</li>)}
          </ul>
          <small>Missing owner or date does not automatically block saving; the reviewer must explicitly confirm.</small>
        </div>
      )}

      <div className="re-block">
        <h4>Proposed incident</h4>
        <label className="re-field">Title
          <input value={editedCase.title} maxLength={250} onChange={(e) => onCaseChange({ title: e.target.value })} aria-invalid={!editedCase.title?.trim()}/>
        </label>
        <label className="re-field">Description
          <textarea value={editedCase.description} rows={3} onChange={(e) => onCaseChange({ description: e.target.value })} aria-invalid={!editedCase.description?.trim()}/>
        </label>
        <p className="re-hint">Category: {editedCase.category} · Priority: {editedCase.priority}</p>
      </div>

      <div className="re-block">
        <div className="re-section-head"><h4>Human-assigned tasks</h4><span className="re-hint">{editedTasks.length} proposals</span></div>
        {editedTasks.length === 0 && <p className="re-hint">No human task was proposed. Review whether the incident should be saved without actions.</p>}
        {editedTasks.map((task, index) => {
          const assigneeMissing = missingForTask(missing, index, "assignee") || !task.assignee?.trim();
          const dateMissing = missingForTask(missing, index, "due_date") || !task.due_date;
          return (
            <article className="re-task" key={index}>
              <div className="re-task-head">
                <span className="re-task-index">TASK {String(index + 1).padStart(2, "0")}</span>
                {assigneeMissing || dateMissing ? <span className="re-pill re-warn">Needs clarification</span> : <span className="re-pill re-good">Fields complete</span>}
              </div>
              <label className="re-field">Action
                <input aria-label={`Task ${index + 1} title`} maxLength={250} value={task.title || ""} aria-invalid={!task.title?.trim()} onChange={(e) => onTaskChange(index, { title: e.target.value })}/>
              </label>
              <div className="re-two-fields">
                <label className="re-field">Owner
                  <input aria-label={`Task ${index + 1} assignee`} placeholder="Who will do it?" value={task.assignee || ""} aria-invalid={assigneeMissing} onChange={(e) => onTaskChange(index, { assignee: e.target.value })}/>
                  {assigneeMissing && <small className="re-field-warning">Who is responsible for this task?</small>}
                </label>
                <label className="re-field">Deadline
                  <input aria-label={`Task ${index + 1} due date`} type="date" value={task.due_date || ""} aria-invalid={dateMissing} onChange={(e) => onTaskChange(index, { due_date: e.target.value })}/>
                  {dateMissing && <small className="re-field-warning">When should it be completed?</small>}
                </label>
              </div>
              <details className="re-source-details" open={Boolean(task.source_excerpt)}>
                <summary>Evidence and original quote</summary>
                <EvidenceState excerpt={task.source_excerpt} transcript={transcript}/>
                <label className="re-field">Exact source quote (optional)
                  <textarea aria-label={`Task ${index + 1} source excerpt`} rows={2} maxLength={500} value={task.source_excerpt || ""} onChange={(e) => onTaskChange(index, { source_excerpt: e.target.value })}/>
                </label>
              </details>
            </article>
          );
        })}
      </div>

      <details className="re-transcript">
        <summary>View original meeting transcript ({proposal?.transcript_segments?.length || 0} segments)</summary>
        <pre>{transcript || "No transcript available."}</pre>
      </details>

      {!allQuotesMatched && <p className="re-hint">One or more source quotes are not verbatim matches. They will not be marked verified in the audit log.</p>}
      <button className="btn primary full" type="button" disabled={busy || !hasRequiredFields} onClick={onApprove}>
        {busy ? "Saving..." : "Approve & save"}
      </button>
      <p className="re-hint">The readiness check is read-only. The Case and tasks are written only after approval.</p>
    </section>
  );
}


import React, { useState } from "react";
import { endpoints, apiFileUrl } from "./api.js";
import "./operations.css";

const CASE_STATES = [
  "OPEN",
  "IN_PROGRESS",
  "PENDING_VERIFICATION",
  "RESOLVED",
  "CLOSED",
];

const NAME = {
  OPEN: "Detected",
  IN_PROGRESS: "In progress",
  PENDING_VERIFICATION: "Pending verification",
  RESOLVED: "Resolved",
  CLOSED: "Closed",
};

const NEXT_TASK = {
  TODO: "IN_PROGRESS",
  IN_PROGRESS: "DONE",
};

const niceDate = value =>
  value ? new Date(value).toLocaleString() : "—";

export default function CaseLifecycle({ data, onUpdated }) {
  const [actor, setActor] = useState("Demo reviewer");
  const [evidenceNote, setEvidenceNote] = useState("");
  const [evidenceFile, setEvidenceFile] = useState(null);
  const [summary, setSummary] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const tasks = data.tasks || [];
  const evidences = data.evidences || [];
  const events = data.events || [];
  const current = CASE_STATES.indexOf(data.status);

  const allDone =
    tasks.length > 0 &&
    tasks.every(t => t.status === "DONE");

  const isTerminal = ["RESOLVED", "CLOSED"].includes(data.status);

  async function execute(action, successMessage) {
    setBusy(true);
    setError("");
    setMessage("");

    try {
      if (!actor.trim()) {
        throw new Error("Please enter a reviewer name.");
      }

      await action();
      await onUpdated();
      setMessage(successMessage);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const changeStatus = (status, confirmed = false) =>
    execute(
      () => endpoints.caseStatus(
        data.case_id,
        status,
        actor.trim(),
        confirmed
      ),
      `Case moved to ${status.replaceAll("_", " ")}.`
    );

  function submitEvidence(e) {
    e.preventDefault();

    if (!evidenceNote.trim() && !evidenceFile) {
      setError("Enter a factual note or attach an image.");
      return;
    }

    const form = new FormData();
    form.set("uploaded_by", actor.trim());

    if (evidenceNote.trim()) {
      form.set("note", evidenceNote.trim());
    }

    if (evidenceFile) {
      form.set("file", evidenceFile);
    }

    execute(async () => {
      await endpoints.addEvidence(data.case_id, form);
      setEvidenceNote("");
      setEvidenceFile(null);
      e.target.reset();
    }, "Evidence saved.");
  }

  function submitResolve(e) {
    e.preventDefault();

    if (!summary.trim()) {
      setError("Write a verified resolution summary.");
      return;
    }

    if (!window.confirm("Verify resolution for this case?")) {
      return;
    }

    execute(async () => {
      await endpoints.resolveCase(data.case_id, {
        verified_by: actor.trim(),
        resolution_summary: summary.trim(),
        close_case: false,
      });

      setSummary("");
    }, "Case resolved. You can close it after final review.");
  }

  return (
    <div className="case-operations">
      <h3>{data.title}</h3>
      <p>{data.description}</p>

      <div className="case-meta">
        {data.status.replaceAll("_", " ")} · {data.priority}
      </div>

      <h3>Incident lifecycle</h3>

      <ol className="ops-lifecycle">
        {CASE_STATES.map((s, i) => (
          <li key={s} className={i <= current ? "reached" : ""}>
            <span className="ops-step">
              {i < current ? "✓" : i + 1}
            </span>
            <span>{NAME[s]}</span>
          </li>
        ))}
      </ol>

      <label className="ops-label">
        Reviewer / actor
        <input
          value={actor}
          maxLength={120}
          onChange={e => setActor(e.target.value)}
        />
      </label>

      {error && (
        <p role="alert" className="ops-error">{error}</p>
      )}

      {message && (
        <p role="status" className="ops-success">{message}</p>
      )}

      <h3>Assigned tasks ({tasks.length})</h3>

      {tasks.length === 0 ? (
        <p className="helper">No tasks assigned.</p>
      ) : tasks.map(t => (
        <div className="ops-task" key={t.task_id}>
          <strong>{t.title}</strong>

          <small>
            {t.assignee || "Unassigned"}
            {" · "}
            {t.due_date || "No due date"}
            {" · "}
            {t.status}
          </small>

          {!isTerminal && NEXT_TASK[t.status] && (
            <button
              type="button"
              disabled={busy}
              className="btn"
              onClick={() => execute(
                () => endpoints.status(
                  t.task_id,
                  NEXT_TASK[t.status]
                ),
                "Task updated."
              )}
            >
              {t.status === "TODO" ? "Start task" : "Mark done"}
            </button>
          )}
        </div>
      ))}

      <h3>Verification evidence ({evidences.length})</h3>

      {evidences.map(ev => (
        <div className="case-source" key={ev.evidence_id}>
          <div className="eyebrow">
            {ev.uploaded_by || "Reviewer"}
            {" · "}
            {niceDate(ev.created_at)}
          </div>

          <p>{ev.note || "Image attachment"}</p>

          {ev.file_url && (
            <a
              href={apiFileUrl(ev.file_url)}
              target="_blank"
              rel="noreferrer"
            >
              View image evidence
            </a>
          )}
        </div>
      ))}

      {!isTerminal && (
        <form className="ops-form" onSubmit={submitEvidence}>
          <label className="ops-label">
            Evidence note (record only verified observations)
            <textarea
              rows={3}
              value={evidenceNote}
              onChange={e => setEvidenceNote(e.target.value)}
            />
          </label>

          <label className="ops-label">
            Optional photo (JPG, PNG, WEBP)
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp"
              onChange={e =>
                setEvidenceFile(e.target.files?.[0] || null)
              }
            />
          </label>

          <button
            className="btn"
            type="submit"
            disabled={busy}
          >
            Add evidence
          </button>
        </form>
      )}

      <h3>Next action</h3>

      {data.status === "OPEN" && (
        <>
          <p className="helper">
            Start the case after tasks are assigned.
          </p>

          <button
            className="btn primary"
            disabled={busy || !tasks.length}
            onClick={() => changeStatus("IN_PROGRESS")}
          >
            Start case
          </button>
        </>
      )}

      {data.status === "IN_PROGRESS" && (
        <>
          <p className="helper">
            All tasks must be DONE before verification.
          </p>

          <button
            className="btn primary"
            disabled={busy || !allDone}
            onClick={() =>
              changeStatus("PENDING_VERIFICATION")
            }
          >
            Request verification
          </button>
        </>
      )}

      {data.status === "PENDING_VERIFICATION" && (
        <form className="ops-form" onSubmit={submitResolve}>
          <p className="helper">
            Resolution requires all tasks DONE and at least
            one evidence record.
          </p>

          <label className="ops-label">
            Verified resolution summary
            <textarea
              rows={4}
              maxLength={10000}
              value={summary}
              onChange={e => setSummary(e.target.value)}
              required
            />
          </label>

          <button
            className="btn primary"
            disabled={
              busy ||
              !allDone ||
              evidences.length === 0
            }
          >
            Verify & resolve
          </button>
        </form>
      )}

      {data.status === "RESOLVED" && (
        <>
          <p className="helper">
            Resolution has been verified. Closing is final.
          </p>

          <button
            className="btn primary"
            disabled={busy}
            onClick={() => {
              if (window.confirm(
                "Close this resolved case permanently?"
              )) {
                changeStatus("CLOSED", true);
              }
            }}
          >
            Close case
          </button>
        </>
      )}

      {data.status === "CLOSED" && (
        <p className="helper">
          This case is closed and read-only.
        </p>
      )}

      {data.resolution && (
        <div className="ops-resolution">
          <div className="eyebrow">VERIFIED RESOLUTION</div>

          <p>{data.resolution.resolution_summary}</p>

          <small>
            Verified by {data.resolution.verified_by}
            {" · "}
            {niceDate(data.resolution.verified_at)}
          </small>
        </div>
      )}

      <h3>Case history ({events.length})</h3>

      {events.length ? (
        <ol className="ops-events">
          {events.map(ev => (
            <li key={ev.event_id}>
              <strong>
                {ev.action?.replaceAll("_", " ")}
              </strong>

              <small>
                {ev.actor} · {niceDate(ev.timestamp)}
              </small>

              {ev.details?.from && (
                <small>
                  {ev.details.from} → {ev.details.to}
                </small>
              )}
            </li>
          ))}
        </ol>
      ) : (
        <p className="helper">No recorded events.</p>
      )}

      <h3>Meeting sources</h3>

      {(data.sources || []).length ? (
        data.sources.map(source => (
          <details
            className="case-source"
            key={source.source_id}
          >
            <summary>
              {source.source_type} / {source.source_id}
            </summary>

            <p>
              {source.content ||
                source.excerpt ||
                "Source text unavailable"}
            </p>
          </details>
        ))
      ) : (
        <p className="helper">No source attached.</p>
      )}
    </div>
  );
}

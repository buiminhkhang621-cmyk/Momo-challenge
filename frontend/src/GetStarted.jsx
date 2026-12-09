import React from "react";

/** Lightweight entry page. The preview is intentionally illustrative, not connected to user data. */
export default function GetStarted({ onStart }) {
  return (
    <div className="welcome-screen">
      <header className="welcome-top">
        <div className="welcome-brand">
          <img src="/flowops-logo.png" width="48" height="48" alt="FlowOps logo" />
          <strong>FLOWOPS</strong>
        </div>
      </header>

      <main className="welcome-main" id="main-content">
        <section className="welcome-copy">
          <span className="welcome-kicker rise" style={{ "--d": "0ms" }}>ONE WORKSPACE FOR THE THINGS YOUR TEAM DECIDES</span>
          <h1 aria-label="From meeting notes to action.">
            <span className="reveal-line" aria-hidden="true"><span style={{ "--d": "80ms" }}>From meeting</span></span>
            <span className="reveal-line" aria-hidden="true"><span style={{ "--d": "220ms" }}>notes to <em>action.</em></span></span>
          </h1>
          <p className="rise" style={{ "--d": "420ms" }}>
            Record the issue. Find what happened before. Keep each task connected
            to its original meeting.
          </p>
          <button className="btn primary welcome-cta rise" style={{ "--d": "540ms" }} onClick={onStart}>
            Get started <span aria-hidden="true">↗</span>
          </button>
          <span className="welcome-note">No account needed for this demo.</span>
        </section>

        <section className="welcome-visual" aria-label="Illustrative meeting-to-action example">
          <div className="halftone" aria-hidden="true" />
          <div className="workflow-preview">
            <div className="preview-head">
              <span>01 / WORKFLOW</span>
              <span>ILLUSTRATIVE EXAMPLE</span>
            </div>
            <div className="preview-step">
              <span className="step-index">01</span>
              <div>
                <span className="preview-label">MEETING NOTE</span>
                <p>“Packaging machine A is vibrating. Lan will inspect it tomorrow.”</p>
              </div>
            </div>
            <div className="preview-flow-line" aria-hidden="true" />
            <div className="preview-step">
              <span className="step-index">02</span>
              <div>
                <span className="preview-label">AI EXTRACTS</span>
                <p><strong>Machine A vibration</strong><br />Assigned: Lan · Deadline: Needs confirmation</p>
              </div>
            </div>
            <div className="preview-flow-line" aria-hidden="true" />
            <div className="preview-step">
              <span className="step-index">03</span>
              <div>
                <span className="preview-label">HUMAN REVIEW</span>
                <p>Approve the new incident and track progress in the task board.</p>
              </div>
            </div>
          </div>
        </section>
      </main>
      <footer className="welcome-footer"><span>FLOWOPS / MEETING INCIDENT ASSISTANT</span><span>CAPTURE · TRACE · FOLLOW UP</span></footer>
    </div>
  );
}

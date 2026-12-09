import React from "react";
import "./incident-memory.css";

/**
 * Preview-only graph. Related cases come from the backend's persisted retrieval.
 * A suggested edge is not proof that the root cause is identical.
 */
export default function IncidentMemoryGraph({ proposal, draftTitle, onOpenCase, caseLabel }) {
  const related = Array.isArray(proposal?.similar_existing_cases)
    ? proposal.similar_existing_cases.filter((item) => item?.case_id)
    : [];
  const currentTitle = (draftTitle || proposal?.proposed_case?.title || "New incident").trim();

  return (
    <section className="im-panel" aria-label="Incident memory graph">
      <div className="im-panel-heading">
        <div>
          <div className="eyebrow">OPERATIONAL MEMORY / PRE-SAVE REVIEW</div>
          <h3>Incident memory</h3>
        </div>
        <span className="im-count">{related.length} possible match{related.length === 1 ? "" : "es"}</span>
      </div>
      <p className="im-explainer">
        Review earlier incidents and their original records before approving a new one.
        Connections below are retrieval suggestions, not confirmed duplicates.
      </p>

      <div className="im-graph">
        <article className="im-node im-current">
          <div className="im-node-kicker">
            <span className="im-node-dot" aria-hidden="true" />
            <span>THIS MEETING / PROPOSED CASE</span>
            <span className="im-tag">DRAFT</span>
          </div>
          <h4>{currentTitle}</h4>
          <p>Not saved. Your approval is required.</p>
        </article>

        {related.length > 0 ? (
          <>
            <div className="im-connector" aria-hidden="true" />
            <p className="im-connection-label">POTENTIAL RELATIONSHIP — HUMAN REVIEW REQUIRED</p>
            <div className="im-related-grid">
              {related.map((hit) => {
                const evidence = hit.sources?.find(
                  (source) => source?.source_id && source?.excerpt
                );
                // A hit may have matched the Case overview rather than a Source.
                // Never manufacture a citation or imply that one exists.
                const sourceText = evidence?.excerpt || null;
                return (
                  <article className="im-node im-related" key={hit.case_id}>
                    <div className="im-node-kicker">
                      <span className="im-node-dot" aria-hidden="true" />
                      <span>EXISTING RECORD</span>
                    </div>
                    <button
                      type="button"
                      className="im-case-link"
                      onClick={() => onOpenCase(hit.case_id)}
                      title={hit.case_id}
                      aria-label={`Open saved incident ${hit.case_id}`}
                    >
                      {caseLabel(hit.case_id)} ↗
                    </button>
                    <h4>{hit.title || "Untitled incident"}</h4>
                    <p className="im-status">{String(hit.status || "Unknown").replaceAll("_", " ")}</p>
                    {sourceText ? (
                      <div className="im-evidence">
                        <span>EVIDENCE · SOURCE {evidence.source_id}</span>
                        <p>{sourceText}</p>
                      </div>
                    ) : (
                      <p className="im-no-evidence">
                        Related record found, but no directly matching source excerpt is available.
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          </>
        ) : (
          <div className="im-empty">
            No related saved incidents found. This does not prove that the incident is new.
          </div>
        )}
      </div>
    </section>
  );
}

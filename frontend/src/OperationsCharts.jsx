
import React from "react";
import "./operations.css";

export default function OperationsCharts({ data }) {
  if (!data) return null;

  const counts = data.tasks?.by_status || {};
  const total = data.tasks?.total || 0;
  const done = counts.DONE || 0;
  const inProgress = counts.IN_PROGRESS || 0;
  const todo = counts.TODO || 0;

  const percent = n => total ? (n / total) * 100 : 0;

  const weeks = data.incident_trend || [];
  const max = Math.max(1, ...weeks.map(w => w.count));

  return (
    <section className="ops-grid" aria-label="Operations analytics">
      <article className="ops-card">
        <div className="eyebrow">TASK COMPLETION</div>

        <div className="ops-metric">
          <strong>{total ? Math.round(percent(done)) : 0}%</strong>
          <span>{done} of {total} completed</span>
        </div>

        <div
          className="ops-progress"
          role="img"
          aria-label={`${todo} to do, ${inProgress} in progress, ${done} done`}
        >
          <span
            className="ops-progress-done"
            style={{ width: `${percent(done)}%` }}
          />
          <span
            className="ops-progress-active"
            style={{ width: `${percent(inProgress)}%` }}
          />
          <span
            className="ops-progress-todo"
            style={{ width: `${percent(todo)}%` }}
          />
        </div>

        <div className="ops-legend">
          <span>To do <b>{todo}</b></span>
          <span>In progress <b>{inProgress}</b></span>
          <span>Done <b>{done}</b></span>
        </div>
      </article>

      <article className="ops-card">
        <div className="eyebrow">INCIDENTS / LAST 6 WEEKS</div>

        <div
          className="ops-trend"
          role="img"
          aria-label={weeks.map(
            w => `${w.label}: ${w.count} cases`
          ).join(", ")}
        >
          {weeks.map(w => (
            <div className="ops-week" key={w.week_start}>
              <b>{w.count}</b>

              <div className="ops-week-track">
                <div
                  className="ops-week-fill"
                  style={{ height: `${(w.count / max) * 100}%` }}
                />
              </div>

              <span>{w.label}</span>
            </div>
          ))}
        </div>

        <p className="ops-helper">
          New cases grouped by creation week (UTC).
        </p>
      </article>
    </section>
  );
}

import React from "react";

function formatAcres(val) {
  const num = Number(val ?? 0);
  if (Number.isNaN(num)) return "0.00";
  return num.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function AreaAbstractTableCard({
  tableData,
  fallbackTitle,
  badgeLabel,
  badgeVariant,
  emptyMessage,
}) {
  const months = tableData?.months || [];
  const rows = tableData?.rows || [];
  const title = tableData?.title || fallbackTitle;
  const formulaSummary = tableData?.formula_summary || null;

  return (
    <div
      className={`dashboard-table-card cane-abstract-card ${
        badgeVariant === "calculated" ? "cane-calculated-card" : ""
      }`}
    >
      <div className="dashboard-table-card-header">
        <div className="cane-table-header-left">
          <span className="cane-section-title">{title}</span>
          {badgeLabel && (
            <span
              className={`cane-table-badge ${
                badgeVariant === "calculated"
                  ? "cane-table-badge-calc"
                  : "cane-table-badge-db"
              }`}
            >
              {badgeLabel}
            </span>
          )}
        </div>
        {months.length > 0 && (
          <span className="dashboard-table-count">
            {months[0].label} – {months[months.length - 1].label}
          </span>
        )}
      </div>

      {formulaSummary && (
        <div className="cane-calculated-formula-bar">
          <span className="cane-formula-label">Formula:</span> {formulaSummary}
        </div>
      )}

      {months.length > 0 && rows.length > 0 ? (
        <div className="cane-abstract-scroll">
          <table className="cane-review-table cane-abstract-table">
            <thead>
              <tr>
                <th className="sticky-metric-col">Particulars</th>
                {months.map((m) => (
                  <th key={m.period} className="num-col">
                    {m.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const isClosing = row.key === "closing";
                const isPlotOver = row.key === "plot_over_harvested";
                return (
                  <tr
                    key={row.key}
                    className={
                      isClosing
                        ? "abstract-row-closing"
                        : isPlotOver
                          ? "abstract-row-deduction"
                          : ""
                    }
                  >
                    <td className="sticky-metric-col metric-label-cell">
                      {row.label}
                    </td>
                    {(row.values || []).map((val, idx) => (
                      <td
                        key={`${row.key}-${months[idx]?.period || idx}`}
                        className="num-col"
                      >
                        {formatAcres(val)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="cane-table-empty-state">
          {emptyMessage || "No records available for the selected filters."}
        </div>
      )}
    </div>
  );
}

export default function DashboardCaneReviewTables({
  areaAbstract,
  calculatedAreaAbstract,
  registrationProgress,
}) {
  if (!areaAbstract && !calculatedAreaAbstract && !registrationProgress) {
    return null;
  }

  const progressTables = registrationProgress?.tables || [];
  const hasAbstractData =
    (areaAbstract?.months?.length || 0) > 0 ||
    (calculatedAreaAbstract?.months?.length || 0) > 0;
  const footnote =
    areaAbstract?.footnote || calculatedAreaAbstract?.footnote || null;

  return (
    <div className="cane-review-tables-wrap">
      {hasAbstractData && (
        <>
          {/* 1. Database-Driven Area Abstract in Acres Table */}
          <AreaAbstractTableCard
            tableData={areaAbstract}
            fallbackTitle="Area Abstract in Acres"
            badgeLabel="Database"
            badgeVariant="database"
            emptyMessage="No database Area Abstract records available for the selected filters."
          />

          {/* 2. Formula-Based Calculated Table (immediately below Area Abstract) */}
          <AreaAbstractTableCard
            tableData={calculatedAreaAbstract}
            fallbackTitle="Calculated Table"
            badgeLabel="Formula-Based"
            badgeVariant="calculated"
            emptyMessage="No calculated Area Abstract records available for the selected filters."
          />
        </>
      )}

      {registrationProgress && progressTables.length > 0 && (
        <div className="cane-progress-grid">
          {progressTables.map((tbl) => (
            <div
              key={tbl.key}
              className="dashboard-table-card cane-progress-card"
            >
              <div className="dashboard-table-card-header">
                <span className="cane-section-title">{tbl.title}</span>
                {registrationProgress.fy_label && (
                  <span className="dashboard-table-count">
                    {registrationProgress.fy_label}
                  </span>
                )}
              </div>

              <div className="cane-progress-scroll">
                <table className="cane-review-table cane-progress-table">
                  <thead>
                    <tr>
                      <th className="month-col">Month</th>
                      <th className="num-col">Target</th>
                      <th className="num-col">Registration</th>
                      <th className="num-col">Achieved %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(tbl.rows || []).map((r) => (
                      <tr key={`${tbl.key}-${r.period}`}>
                        <td className="month-col">{r.label}</td>
                        <td className="num-col">{formatAcres(r.target)}</td>
                        <td className="num-col">{formatAcres(r.registration)}</td>
                        <td className="num-col">{formatAcres(r.achieved_pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                  {tbl.total && (
                    <tfoot>
                      <tr className="progress-total-row">
                        <td className="month-col">{tbl.total.label}</td>
                        <td className="num-col">{formatAcres(tbl.total.target)}</td>
                        <td className="num-col">
                          {formatAcres(tbl.total.registration)}
                        </td>
                        <td className="num-col">
                          {formatAcres(tbl.total.achieved_pct)}
                        </td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            </div>
          ))}
        </div>
      )}

      {footnote && <div className="cane-review-footnote">{footnote}</div>}
    </div>
  );
}

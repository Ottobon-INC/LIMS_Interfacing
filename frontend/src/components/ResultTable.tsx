import React from "react";
import { FlagBadge } from "./FlagBadge";

interface Result {
  test_code: string;
  value: number | null;
  unit: string | null;
  reference_range_low: number | null;
  reference_range_high: number | null;
  flag: string | null;
}

interface ResultTableProps {
  results: Result[];
}

/**
 * Full result table for a single sample — all analytes with values, units, ranges, and flags.
 */
export const ResultTable: React.FC<ResultTableProps> = ({ results }) => {
  if (results.length === 0) {
    return (
      <div className="empty-state">
        <h3>No results found</h3>
        <p>No analyte results are associated with this sample.</p>
      </div>
    );
  }

  const flaggedCount = results.filter(r => r.flag && r.flag !== "").length;

  return (
    <div>
      {/* Summary row */}
      {flaggedCount > 0 && (
        <div
          style={{
            background: "rgba(249, 115, 22, 0.08)",
            border: "1px solid rgba(249, 115, 22, 0.2)",
            borderRadius: "var(--radius-sm)",
            padding: "0.625rem 1rem",
            marginBottom: "1rem",
            fontSize: "0.875rem",
            color: "var(--flag-high)",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
          }}
        >
          ⚠ {flaggedCount} flagged result{flaggedCount > 1 ? "s" : ""} require attention
        </div>
      )}

      <div className="table-wrapper">
        <table>
          <thead>
            <tr>
              <th>Test</th>
              <th>Value</th>
              <th>Unit</th>
              <th>Reference Range</th>
              <th>Flag</th>
            </tr>
          </thead>
          <tbody>
            {results.map((result, i) => {
              const isAbnormal = result.flag && result.flag !== "";
              const isCritical = result.flag === "HH" || result.flag === "LL";

              return (
                <tr
                  key={i}
                  style={{
                    background: isCritical
                      ? "rgba(239, 68, 68, 0.04)"
                      : isAbnormal
                      ? "rgba(249, 115, 22, 0.03)"
                      : undefined,
                  }}
                >
                  {/* Test code */}
                  <td>
                    <span
                      className="font-mono font-semibold"
                      style={{ color: "var(--accent-cyan)", fontSize: "0.875rem" }}
                    >
                      {result.test_code}
                    </span>
                  </td>

                  {/* Value */}
                  <td>
                    <span
                      className="font-mono"
                      style={{
                        fontSize: "1rem",
                        fontWeight: 600,
                        color: isCritical
                          ? "var(--flag-critical)"
                          : isAbnormal
                          ? "var(--flag-high)"
                          : "var(--text-primary)",
                      }}
                    >
                      {result.value !== null ? result.value.toFixed(2) : "—"}
                    </span>
                  </td>

                  {/* Unit */}
                  <td>
                    <span className="text-muted font-mono" style={{ fontSize: "0.8125rem" }}>
                      {result.unit || "—"}
                    </span>
                  </td>

                  {/* Reference range */}
                  <td>
                    <span className="font-mono" style={{ color: "var(--text-muted)", fontSize: "0.8125rem" }}>
                      {result.reference_range_low !== null && result.reference_range_high !== null
                        ? `${result.reference_range_low} – ${result.reference_range_high}`
                        : "—"}
                    </span>
                  </td>

                  {/* Flag */}
                  <td>
                    <FlagBadge flag={result.flag} showNormal={false} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};

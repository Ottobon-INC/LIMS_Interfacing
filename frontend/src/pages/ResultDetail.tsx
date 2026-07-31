import React, { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { API_BASE } from "../lib/api";
import { ResultTable } from "../components/ResultTable";
import { FlagBadge } from "../components/FlagBadge";

interface Result {
  id: string;
  test_code: string;
  value: number | null;
  unit: string | null;
  reference_range_low: number | null;
  reference_range_high: number | null;
  flag: string | null;
}

interface SampleDetail {
  id: string;
  analyzer_id: string;
  sample_id: string;
  patient_id: string | null;
  order_id: string | null;
  sample_type: string | null;
  collected_at: string | null;
  received_at: string;
  raw_message_id: string | null;
  results: Result[];
}

/**
 * Result detail page — shows all analyte results for a single sample.
 */
export const ResultDetail: React.FC = () => {
  const { sampleId } = useParams<{ sampleId: string }>();
  const navigate = useNavigate();
  const [sample, setSample] = useState<SampleDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!sampleId) return;

    fetch(`${API_BASE}/samples/${sampleId}/results`)
      .then(res => {
        if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
        return res.json();
      })
      .then(data => setSample(data))
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  }, [sampleId]);

  if (loading) {
    return (
      <div className="loading-state">
        <div className="spinner" />
        <span>Loading results...</span>
      </div>
    );
  }

  if (error || !sample) {
    return (
      <div className="card" style={{ maxWidth: 480, margin: "2rem auto" }}>
        <h3 style={{ color: "var(--accent-red)" }}>Failed to load sample</h3>
        <p style={{ marginTop: "0.5rem" }}>{error || "Sample not found"}</p>
        <button className="btn btn-ghost" style={{ marginTop: "1rem" }} onClick={() => navigate(-1)}>
          ← Back
        </button>
      </div>
    );
  }

  const criticalResults = sample.results.filter(r => r.flag === "HH" || r.flag === "LL");
  const flaggedResults  = sample.results.filter(r => r.flag && r.flag !== "" && r.flag !== "HH" && r.flag !== "LL");

  return (
    <div>
      {/* Back nav */}
      <button
        className="btn btn-ghost"
        style={{ marginBottom: "1.5rem", fontSize: "0.8125rem" }}
        onClick={() => navigate(-1)}
      >
        ← Back to Samples
      </button>

      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="page-title" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
            {sample.sample_id}
          </h1>
          <p className="page-subtitle">
            {sample.results.length} analyte{sample.results.length !== 1 ? "s" : ""} measured
            {sample.patient_id && ` · Patient ${sample.patient_id}`}
          </p>
        </div>

        {/* Critical flag banner */}
        {criticalResults.length > 0 && (
          <div
            style={{
              background: "rgba(239, 68, 68, 0.1)",
              border: "1px solid rgba(239, 68, 68, 0.3)",
              borderRadius: "var(--radius-sm)",
              padding: "0.625rem 1rem",
              color: "var(--flag-critical)",
              fontSize: "0.875rem",
              fontWeight: 600,
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
              animation: "critical-pulse 1.5s ease-in-out infinite",
            }}
          >
            🚨 {criticalResults.length} critical value{criticalResults.length > 1 ? "s" : ""}:{" "}
            {criticalResults.map(r => r.test_code).join(", ")}
          </div>
        )}
      </div>

      {/* Sample metadata */}
      <div className="card" style={{ marginBottom: "1.5rem", padding: "1.25rem" }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))",
            gap: "1rem",
          }}
        >
          <MetaField label="Sample ID"   value={sample.sample_id} mono />
          <MetaField label="Patient ID"  value={sample.patient_id || "—"} />
          <MetaField label="Order ID"    value={sample.order_id || "—"} />
          <MetaField label="Sample Type" value={sample.sample_type || "—"} />
          <MetaField
            label="Collected"
            value={sample.collected_at ? new Date(sample.collected_at).toLocaleString() : "—"}
          />
          <MetaField label="Received"    value={new Date(sample.received_at).toLocaleString()} />
          <MetaField label="Analyzer ID" value={sample.analyzer_id.slice(0, 8) + "…"} mono />
          {sample.raw_message_id && (
            <MetaField label="Trace ID" value={sample.raw_message_id.slice(0, 8) + "…"} mono />
          )}
        </div>
      </div>

      {/* Results table */}
      <h2 style={{ fontSize: "0.75rem", fontWeight: 600, color: "var(--text-secondary)", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "1rem" }}>
        Analyte Results
      </h2>
      <ResultTable results={sample.results} />

      {/* Flag summary */}
      {(criticalResults.length > 0 || flaggedResults.length > 0) && (
        <div className="card" style={{ marginTop: "1.5rem", padding: "1.25rem" }}>
          <h3 style={{ color: "var(--text-secondary)", marginBottom: "0.75rem", textTransform: "uppercase", letterSpacing: "0.05em", fontSize: "0.75rem" }}>
            Flag Summary
          </h3>
          <div className="flex" style={{ gap: "0.5rem", flexWrap: "wrap" }}>
            {[...criticalResults, ...flaggedResults].map(r => (
              <div key={r.test_code} className="flex items-center gap-2" style={{ padding: "0.375rem 0.75rem", background: "rgba(255,255,255,0.03)", borderRadius: "var(--radius-sm)", border: "1px solid var(--border)" }}>
                <span className="font-mono" style={{ color: "var(--accent-cyan)", fontSize: "0.875rem" }}>{r.test_code}</span>
                <span className="font-mono" style={{ fontWeight: 600, fontSize: "0.875rem" }}>{r.value?.toFixed(2)}</span>
                <FlagBadge flag={r.flag} />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

const MetaField = ({ label, value, mono }: { label: string; value: string; mono?: boolean }) => (
  <div>
    <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "0.25rem" }}>
      {label}
    </div>
    <div
      style={{
        color: "var(--text-primary)",
        fontSize: "0.875rem",
        fontFamily: mono ? "'JetBrains Mono', monospace" : "inherit",
        fontWeight: 500,
      }}
    >
      {value}
    </div>
  </div>
);

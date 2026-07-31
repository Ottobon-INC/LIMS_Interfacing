import React, { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { API_BASE } from "../lib/api";

interface Sample {
  id: string;
  sample_id: string;
  patient_id: string | null;
  order_id: string | null;
  sample_type: string | null;
  collected_at: string | null;
  received_at: string;
  analyzer_id: string;
}

/**
 * Samples list page with date/analyzer/patient filters + API polling.
 */
export const Samples: React.FC = () => {
  const navigate = useNavigate();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [analyzerId, setAnalyzerId] = useState("");
  const [patientId,  setPatientId]  = useState("");
  const [fromDate,   setFromDate]   = useState("");
  const [toDate,     setToDate]     = useState("");

  const fetchSamples = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (analyzerId.trim()) params.append("analyzer_id", analyzerId.trim());
      if (patientId.trim())  params.append("patient_id", patientId.trim());
      if (fromDate)          params.append("from_date", new Date(fromDate).toISOString());
      if (toDate)            params.append("to_date", new Date(toDate).toISOString());
      params.append("limit", "100");

      const res = await fetch(`${API_BASE}/samples/?${params.toString()}`);
      if (res.ok) {
        setSamples(await res.json());
      }
    } catch (e) {
      console.error("Failed to fetch samples", e);
    }
    setLoading(false);
  }, [analyzerId, patientId, fromDate, toDate]);

  useEffect(() => {
    fetchSamples();

    // Poll for new samples
    const intervalId = setInterval(() => {
      fetchSamples();
    }, 3000);

    return () => clearInterval(intervalId);
  }, [fetchSamples]);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Samples</h1>
          <p className="page-subtitle">{samples.length} result{samples.length !== 1 ? "s" : ""} — most recent first</p>
        </div>
        <button className="btn btn-ghost" onClick={fetchSamples}>↺ Refresh</button>
      </div>

      {/* Filters */}
      <div className="card" style={{ marginBottom: "1.5rem", padding: "1.25rem" }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr 1fr 1fr auto",
            gap: "0.75rem",
            alignItems: "end",
          }}
        >
          <div>
            <label style={{ display: "block", fontSize: "0.75rem", color: "var(--text-muted)", marginBottom: "0.35rem" }}>
              Analyzer ID
            </label>
            <input
              placeholder="Filter by analyzer UUID..."
              value={analyzerId}
              onChange={e => setAnalyzerId(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>
          <div>
            <label style={{ display: "block", fontSize: "0.75rem", color: "var(--text-muted)", marginBottom: "0.35rem" }}>
              Patient ID
            </label>
            <input
              placeholder="Filter by patient ID..."
              value={patientId}
              onChange={e => setPatientId(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>
          <div>
            <label style={{ display: "block", fontSize: "0.75rem", color: "var(--text-muted)", marginBottom: "0.35rem" }}>
              From Date
            </label>
            <input type="datetime-local" value={fromDate} onChange={e => setFromDate(e.target.value)} style={{ width: "100%" }} />
          </div>
          <div>
            <label style={{ display: "block", fontSize: "0.75rem", color: "var(--text-muted)", marginBottom: "0.35rem" }}>
              To Date
            </label>
            <input type="datetime-local" value={toDate} onChange={e => setToDate(e.target.value)} style={{ width: "100%" }} />
          </div>
          <div>
            <button className="btn btn-primary" onClick={fetchSamples}>
              Filter
            </button>
          </div>
        </div>
      </div>

      {/* Table */}
      {loading ? (
        <div className="loading-state"><div className="spinner" /></div>
      ) : samples.length === 0 ? (
        <div className="card empty-state">
          <h3>No samples found</h3>
          <p>Try adjusting your filters, or run the mock simulator to generate test data.</p>
        </div>
      ) : (
        <div className="table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Sample ID</th>
                <th>Patient ID</th>
                <th>Order ID</th>
                <th>Sample Type</th>
                <th>Received At</th>
                <th>Analyzer</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {samples.map(sample => (
                <tr key={sample.id} onClick={() => navigate(`/samples/${sample.id}`)}>
                  <td className="font-mono" style={{ color: "var(--accent-cyan)" }}>{sample.sample_id}</td>
                  <td>{sample.patient_id || <span className="text-muted">—</span>}</td>
                  <td className="text-muted">{sample.order_id || "—"}</td>
                  <td className="text-muted">{sample.sample_type || "—"}</td>
                  <td className="text-muted" style={{ whiteSpace: "nowrap" }}>
                    {new Date(sample.received_at).toLocaleString()}
                  </td>
                  <td className="font-mono text-muted" style={{ fontSize: "0.75rem" }}>
                    {sample.analyzer_id.slice(0, 8)}…
                  </td>
                  <td>
                    <span style={{ color: "var(--accent-blue)", fontSize: "0.8125rem" }}>View →</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

import { BrowserRouter, Routes, Route, NavLink } from "react-router-dom";
import { Dashboard }    from "./pages/Dashboard";
import { Samples }      from "./pages/Samples";
import { ResultDetail } from "./pages/ResultDetail";
import "./index.css";

const NAV_ITEMS = [
  { path: "/",        label: "Dashboard",  icon: "◈" },
  { path: "/samples", label: "Samples",    icon: "⊟" },
];

function App() {
  return (
    <BrowserRouter>
      <div className="app-shell">
        {/* Top bar */}
        <header className="topbar">
          <div className="topbar-logo">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M9 3H5a2 2 0 0 0-2 2v4m6-6h10a2 2 0 0 1 2 2v4M9 3v18m0 0h10a2 2 0 0 0 2-2V9M9 21H5a2 2 0 0 1-2-2V9m0 0h18"/>
            </svg>
            <span>Lab Analyzer Platform</span>
          </div>
          <span className="topbar-subtitle" style={{ marginLeft: "auto" }}>
            Middleware v1.0
          </span>
        </header>

        {/* Sidebar */}
        <nav className="sidebar">
          <div className="sidebar-nav">
            {NAV_ITEMS.map(item => (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === "/"}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              >
                <span style={{ fontSize: "1rem", lineHeight: 1 }}>{item.icon}</span>
                {item.label}
              </NavLink>
            ))}

            <div
              style={{
                height: 1,
                background: "var(--border)",
                margin: "0.75rem 0",
              }}
            />

            <div style={{ padding: "0.5rem 0.875rem" }}>
              <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "0.5rem" }}>
                API Docs
              </div>
              <a
                href="http://localhost:8000/docs"
                target="_blank"
                rel="noopener noreferrer"
                className="nav-item"
                style={{ fontSize: "0.8125rem" }}
              >
                <span>↗</span> Swagger UI
              </a>
            </div>
          </div>
        </nav>

        {/* Main content */}
        <main className="main-content">
          <Routes>
            <Route path="/"                  element={<Dashboard />} />
            <Route path="/samples"           element={<Samples />} />
            <Route path="/samples/:sampleId" element={<ResultDetail />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;

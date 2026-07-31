# Lab Analyzer Integration Platform

A standalone, vendor-agnostic middleware platform that connects hematology/biochemistry/immunoassay lab analyzers over TCP/IP, parses their protocols, and exposes normalized results via REST API + real-time dashboard.

---

## Architecture

```
Lab Analyzer (Meril CelQuant Edge / any vendor)
       │  TCP/IP (client or server mode, per config)
       ▼
Analyzer Listener Service (analyzer_listener_service/)
  ├── Async TCP connection manager (per analyzer, independent)
  ├── Protocol Adapter (ASTM E1394 | HL7 MLLP | Raw Capture)
  ├── Normalizer → Supabase (raw_messages → samples → results)
  └── Exponential backoff reconnect

FastAPI REST API (api_service/)
  ├── GET/POST /analyzers — manage analyzers
  ├── GET /samples — query results
  └── GET /raw-messages — protocol debugging

React Frontend (frontend/)
  └── Live dashboard via Supabase Realtime
```

---

## Quick Start (Local Dev / Testing without hardware)

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in your Supabase URL, anon key, service role key, and DB connection string
```

### 3. Run the Supabase SQL migration

In the Supabase dashboard or via `psql`, run:
```
supabase/migrations/001_initial_schema.sql
```

### 4. Start the API (with inline listener for dev)

```bash
# With inline listener (development — runs both in one process)
ENABLE_INLINE_LISTENER=true uvicorn api_service.main:app --reload

# Or run separately (production pattern):
# Terminal 1:
python -m analyzer_listener_service.main

# Terminal 2:
uvicorn api_service.main:app --reload
```

API docs available at: http://localhost:8000/docs

### 5. Run the mock simulator (no hardware needed)

```bash
# ASTM E1394 mode (default — most likely for CelQuant Edge)
python mock_analyzer_simulator.py --protocol astm

# HL7 MLLP mode
python mock_analyzer_simulator.py --protocol hl7

# Continuous: send every 5 seconds indefinitely
python mock_analyzer_simulator.py --protocol astm --interval 5 --repeat 0

# Send 10 samples and stop
python mock_analyzer_simulator.py --protocol astm --repeat 10
```

The simulator acts as a TCP **server** on `127.0.0.1:5800`, waiting for the middleware to connect as a client. This matches the CelQuant Edge's architecture.

Make sure your `config.yaml` has the analyzer configured to connect to `127.0.0.1:5800` for local testing.

### 6. Start the frontend

```bash
cd frontend
cp .env.example .env
# Fill in VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY
npm install
npm run dev
# Frontend runs at http://localhost:5173
```

---

## Configuration

### `config.yaml` — Analyzer runtime config

```yaml
analyzers:
  - id: "..."                          # must match the `analyzers` table row
    name: "Meril CelQuant Edge - Lab 1"
    ip_address: "10.0.0.25"
    port: 5800
    connection_mode: "client"          # middleware connects TO the analyzer
    protocol_type: "raw"               # start in capture mode on new devices
    baud_rate: 4800
    lab_id: "..."
    enabled: true
```

### Protocol types
| Value | Behavior |
|---|---|
| `raw` | Logs all bytes, no parsing — use for unconfirmed devices |
| `astm` | ASTM E1394 / LIS01-A2 full implementation |
| `hl7` | HL7 v2.x MLLP — currently stubbed |

### Connection modes
| Value | Meaning |
|---|---|
| `client` | Middleware connects TO the analyzer (most common) |
| `server` | Middleware listens; analyzer dials in |

---

## API Reference

| Method | Path | Description |
|---|---|---|
| `POST` | `/analyzers` | Register a new analyzer |
| `GET` | `/analyzers` | List all analyzers + live status |
| `GET` | `/analyzers/{id}/status` | Single analyzer health |
| `POST` | `/analyzers/{id}/reconnect` | Force reconnect |
| `GET` | `/samples` | List samples (filter: `analyzer_id`, `patient_id`, date range) |
| `GET` | `/samples/{id}/results` | Full results for a sample |
| `GET` | `/raw-messages/{analyzer_id}` | Raw frame dump for debugging |
| `GET` | `/health` | Service health check |

Full interactive docs: http://localhost:8000/docs

---

## On-Site Lab Verification Checklist

> Use this checklist when you arrive at the client lab for the first time.
> The software is deployed before you leave the office. These steps confirm assumptions on-site.

### Step 1 — Confirm connection direction
- [ ] Note the analyzer's IP and port from its network settings screen
- [ ] On the CelQuant Edge: `Menu → Setup → Network` → record IP, port, DHCP setting
- [ ] Confirm whether the analyzer **listens** (middleware connects as client) or **dials out** (middleware listens as server)
- [ ] Update `connection_mode` in `config.yaml` if different from current setting

### Step 2 — Raw frame capture (protocol identification)
- [ ] Deploy with `protocol_type: "raw"` (default for new devices)
- [ ] Connect the middleware server to the lab network
- [ ] Trigger a sample run on the analyzer
- [ ] Check raw frames via API: `GET /raw-messages/{analyzer_id}`
- [ ] Also retrieve the `.bin` capture file from `raw_captures/` directory
- [ ] Open in hex editor and look for:
  - `0x05` (ENQ) — indicates **ASTM E1394**
  - `0x0B` (VT) followed by `HL7` text — indicates **HL7 MLLP**
  - `STX...ETX` structure — confirms ASTM framing
- [ ] Update `protocol_type` in `config.yaml` to `astm` or `hl7` accordingly
- [ ] Restart the listener service

### Step 3 — Confirm ASTM adapter (if ASTM confirmed)
- [ ] Run a sample, check `GET /samples` — confirm sample appears
- [ ] Check `GET /samples/{id}/results` — confirm all analyte values are populated
- [ ] Verify test codes match expected CBC panel: WBC, RBC, HGB, HCT, MCV, MCH, MCHC, PLT, LYM, MON, NEU, EOS, BAS, RDW, MPV
- [ ] Confirm units match lab's reference ranges
- [ ] Run a sample you know has a flagged value — confirm flag (H/L/HH/LL) appears in results

### Step 4 — Multi-analyzer setup
- [ ] If lab has multiple analyzers, add each to `config.yaml` with a unique `id`
- [ ] Verify each analyzer row in the `analyzers` DB table has the correct `lab_id`
- [ ] Confirm the dashboard shows all analyzers as online

### Step 5 — Functional sign-off
- [ ] Dashboard shows correct analyzer status (Online/Offline)
- [ ] New samples appear in the live feed without page refresh (Supabase Realtime working)
- [ ] Result flags display correctly on abnormal values
- [ ] Raw message log is populating (compliance audit trail working)

---

## File Structure

```
lab-analyzer-platform/
├── analyzer_listener_service/    # Async TCP listener + reconnect
│   ├── connection_manager.py    # Core: per-analyzer socket management
│   ├── reconnect.py             # Exponential backoff reconnect
│   ├── dispatcher.py            # Routes raw bytes → correct adapter
│   └── main.py                  # Standalone service entry point
│
├── adapters/                    # Protocol adapters (pluggable)
│   ├── base_adapter.py          # Abstract interface all adapters implement
│   ├── astm_adapter.py          # Full ASTM E1394 / LIS01-A2
│   ├── hl7_adapter.py           # HL7 v2.x MLLP (stub)
│   └── raw_adapter.py           # Passthrough capture mode
│
├── normalizer/                  # Adapter output → DB writer
│   ├── schema.py                # Pydantic canonical models
│   └── normalizer.py            # Persist raw_messages + samples + results
│
├── api_service/                 # FastAPI REST API
│   ├── main.py                  # App entry point + lifespan
│   ├── db.py                    # asyncpg pool + supabase client
│   └── routers/                 # analyzers / samples / raw_messages
│
├── supabase/migrations/         # SQL schema migration
├── frontend/                    # React (Vite) dashboard
├── mock_analyzer_simulator.py   # ASTM + HL7 simulator for local testing
├── config.yaml                  # Analyzer runtime configuration
└── .env.example                 # Environment variable template
```

---

## Adding a New Analyzer Model

1. Add a row to the `analyzers` table (or via `POST /analyzers`)
2. Add its config to `config.yaml` with `protocol_type: "raw"` and `enabled: true`
3. Restart the listener — it will auto-connect and begin capture mode
4. Follow the on-site verification checklist above
5. Switch `protocol_type` to `astm` or `hl7` once confirmed
6. If the device uses a non-standard protocol, implement a new adapter class:
   - Extend `BaseAdapter` in `adapters/your_adapter.py`
   - Register it in `AdapterFactory._registry` in `adapters/__init__.py`
   - Set `protocol_type: "your_protocol"` in config

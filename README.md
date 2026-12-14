# KiwiPulse: Retail Distribution & Partner Activation Engine

**KiwiPulse** is a production-grade Python 3.11+ retail distribution, partner activation, and customer-first underwriting automation system tailored for **Kiwi General Insurance** (Business Development – Retail Partnerships).

---

## Business Impact for Kiwi General Insurance

| Strategic Pillar | Operational Challenge | KiwiPulse Automation & Impact |
| :--- | :--- | :--- |
| **Market Expansion** | Dealership & POSP prospecting without granular PIN-code vehicle demand visibility | DuckDB OLAP scores **10,000 policy & territory records** across 12 Indian cities by **Opportunity Gap Score (0–100)** to pinpoint unserved high-registration PIN codes |
| **Partner SLA Onboarding** | Newly onboarded dealers/POSPs stall post-KYC without issuing Policy #1 | Pydantic v2 + SQLite engine automatically flags **Critical Dormancy Risk** (`>7 days` pre-first policy) and **At Risk** (`<3 policies` in 30 days) for immediate BD intervention |
| **Customer-Based Underwriting** | Asset-centric motor quotes underprice high-risk vehicles and overlook loyal safe drivers | Behavioral & lifecycle scoring (90% weight on claim-free history, mileage, family protection & loyalty) identifies **Platinum Customer-First** buyers for **Zero-Dep + Family Health Top-Up** cross-sell |
| **Localized Channel Activation** | Generic English scripts underperform at Tier-1/Tier-2/3 dealership and POSP counters | Gemini Co-Pilot (with deterministic fallback) generates **5-language WhatsApp pitches** (English, Hindi, Bengali, Marathi, Tamil), **7-day activation plans**, and **counter objection handlers** |
| **Executive Readiness** | Manual MIS compilation & static interview decks | One-click **Weekly Leadership MIS (Markdown)** + **2-Page A4 Print-Ready Interview Brief PDF** embedded with scannable QR codes and live DB metrics |

---

## System Architecture

```mermaid
flowchart LR
    A["Partner & Policy Ingestion<br/>(Pydantic v2: PAN, PIN, SLA)"] --> B["Operational Store<br/>SQLite (data/kiwipulse.db)"]
    A --> C["Analytical OLAP Store<br/>DuckDB (data/analytics.duckdb)"]
    B --> D["Dormancy SLA Tracker<br/>(Critical / At Risk / Healthy)"]
    C --> E["White-Space Gap Engine<br/>(Opportunity Score 0-100)"]
    A --> F["Customer-First Scorer<br/>(Behavioral & Cross-Sell Engine)"]
    D --> G["4-Tab Streamlit + Plotly<br/>Executive Dashboard (app.py)"]
    E --> G
    F --> G
    G --> H["Gemini AI Co-Pilot<br/>(5-Language Pitch & MIS)"]
    G --> I["ReportLab + QR Exporter<br/>(2-Page A4 Brief PDF)"]
```

---

## Project Structure

```text
KiwiPlus/
├── data/
│   ├── kiwipulse.db             # Seeded SQLite operational DB (150 Pan-India partners)
│   └── analytics.duckdb         # Seeded DuckDB OLAP DB (10,000 territory/policy rows)
├── src/
│   ├── __init__.py
│   ├── models.py                # Pydantic v2 schemas, SLA rules, Customer-First scorer
│   ├── database.py              # OperationalDB (SQLite) & AnalyticsDB (DuckDB)
│   ├── seed_data.py             # Idempotent Pan-India synthetic dataset generator
│   ├── ai_copilot.py            # Gemini API integration + deterministic fallback
│   └── export_handout.py        # 2-page A4 PDF + QR brief & Weekly MIS exporter
├── tests/
│   └── test_core.py             # Pytest unit & integration suite
├── app.py                       # 4-tab Streamlit + Plotly executive cockpit
├── Dockerfile                   # Container image for cloud deployment
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Setup & Execution

### 1. Local Python Setup

```bash
# Install dependencies (Python 3.11+)
pip install -r requirements.txt

# (Optional) Re-seed SQLite & DuckDB databases idempotently
python -m src.seed_data

# Run unit & integration tests
pytest -v

# Launch the 4-tab Streamlit dashboard
streamlit run app.py
```

### 2. Generate the 2-Page Interview Brief PDF

```bash
python -m src.export_handout
# Outputs: KiwiPulse_Interview_Brief.pdf
```

### 3. Optional Gemini API Configuration

Set `GEMINI_API_KEY` in your environment or paste it into the Streamlit sidebar to switch from KiwiPulse's deterministic rule-based co-pilot to live `google-genai` (`gemini-2.5-flash`) generation:

```bash
export GEMINI_API_KEY="your-api-key"
```

### 4. Docker Deployment

```bash
docker build -t kiwipulse:latest .
docker run -p 8501:8501 -e GEMINI_API_KEY="" kiwipulse:latest
```

---

## Dashboard Previews (Screenshots Placeholders)

- `docs/screenshots/tab1_whitespace_explorer.png` — *Tab 1: Territory & White-Space Explorer (Demand vs. Partner Coverage Bubble Chart + Top 15 PIN Targets)*
- `docs/screenshots/tab2_sla_onboarding.png` — *Tab 2: Automated Partner Onboarding Funnel, SLA Watchlist & Live PAN/PIN Registration Form*
- `docs/screenshots/tab3_customer_first_scorer.png` — *Tab 3: Customer-First Underwriting Gauge, Bundle Recommender & Segment Mix*
- `docs/screenshots/tab4_ai_copilot_mis.png` — *Tab 4: 5-Language AI Partner Activation Co-Pilot & Weekly Leadership MIS Export*

# Urban Infrastructure Intelligence (CivicIntel)
## Comprehensive Progress, Architecture & Capabilities Report

> **Document Version:** 1.0.0  
> **Target Audience:** Engineering Team, Evaluators, and LLM Engineering Collaborators (ChatGPT / Claude)  
> **Status:** Stages 0 through 12 Completed & Verified; Ready for Stages 13–15  
> **Repository:** `Urban Infrastructure Intelligence for Bengaluru (CivicIntel)`

---

## 1. Executive Summary & Project Mission

**CivicIntel** is an issue-centric urban infrastructure intelligence, reporting, and lifecycle accountability platform developed for municipal governance (modeled on the Greater Bengaluru Municipal Governance structure). 

### The Core Problem in Municipal Governance
Traditional municipal grievance portals (e.g., standard municipal ticketing systems) suffer from three fatal structural flaws:
1. **Ticket Inflation & Duplication:** When ten citizens report the same deep pothole at a major intersection, traditional portals generate ten independent tickets. This overwhelms field engineers, dilutes municipal accountability, and distorts budget allocation.
2. **Unilateral Officer Closure:** Field contractors or municipal engineers can unilaterally mark tickets "Resolved" without physical ground inspection, leaving unverified and substandard repairs with no citizen recourse.
3. **Perverse Gamification:** Municipal portals often deploy simplistic "zonal scorecards" or "officer leaderboards" with raw percentage averages. This creates perverse incentives to prematurely close easy tickets and ignore complex infrastructure failures. Small sample sizes ($n < 20$) lead to wild, misleading percentage swings (e.g., 100% or 0%).

### CivicIntel's Architectural Paradigm
CivicIntel replaces traditional ticketing with an **Issue-Centric Governance Model**:
- **Observations vs. Issues:** Citizen reports are treated as *ground observations*. Spatial proximity clustering links multiple observations of the same physical defect into a single canonical **Issue**.
- **Auditable Citizen Verification:** When an officer marks a repair complete, the issue transitions into `resolved_pending_verification`. The original citizen must either confirm or dispute the closure. Disputing the repair immediately transitions the ticket to `reopened` and penalizes the zone's Citizen Reopen Rate.
- **Statistical Rigor & Fair Metrics:** The platform enforces strict ethical analytics: **zero composite rankings**, **no officer leaderboards**, **Wilson 95% Score Confidence Intervals** for small sample sizes, and **Spiegelhalter Binomial Funnel Plots** comparing zone performance against citywide averages.

---

## 2. Technology Stack & Infrastructure

| Layer | Technologies & Libraries | Architectural Purpose |
| :--- | :--- | :--- |
| **Backend Engine** | Python 3.11/3.12, **FastAPI**, Pydantic v2, Starlette | Asynchronous REST API, high-throughput request validation, modular dependency injection |
| **Database & GIS** | **PostgreSQL 16 + PostGIS 3.4** (`postgis/postgis:16-3.4`), GeoAlchemy2, SQLAlchemy 2.0, Psycopg | High-performance spatial indexing (`GiST`), geodetic distance (`ST_DWithin`), point-in-polygon containment (`ST_Contains`), ACID transactions |
| **Schema Evolution** | **Alembic** | Single authoritative database migration chain (`alembic/versions/b9c814892740_initial_schema.py`) |
| **AI / Machine Learning** | Pure-Python **TF-IDF Vectorizer + Centroid Cosine Classifier**, Pillow (PIL) | Instant in-process text classification for category prediction, EXIF metadata stripping, perceptual hashing (`dHash`) |
| **Spatial Reference Oracle** | Pure-Python Ray-Casting (`IGeoService`) | Dual-layer geospatial validation: PostGIS handles live queries, while an in-memory ray-casting oracle serves as a mathematical test oracle |
| **Frontend Application** | **React 18**, **TypeScript**, **Vite**, Leaflet / React-Leaflet, Lucide Icons | Responsive single-page application, custom dark glassmorphic design system, interactive SVG funnel plots, dynamic map layers |
| **Containerization** | **Docker Compose v2** (`api`, `db`, `web`) | Multi-service orchestration, isolated PostgreSQL test container, volume-mounted hot-reloading |
| **Test Suite** | **Pytest**, FastAPI TestClient, GeoPy, Shapely | Automated unit and integration tests covering spatial queries, SLA clocks, priority formulas, and Wilson interval mathematics |

---

## 3. Stages Completed & Functional Capabilities (Stages 0–12)

The project has strictly executed according to the engineering plan up through Stage 12:

```
[Stages 0-2] Core Setup, Schema & Seeding (PostGIS + Alembic)
     │
[Stages 3-5] Auth, RBAC, Report Intake & Citizen Map Picker
     │
[Stages 6-7] Staff Map & In-Process TF-IDF Text Classifier
     │
[Stages 8-9] Issue Lifecycle Engine & PostGIS Spatial Deduplication
     │
[Stages 10-11] Priority Engine, SLA Clocks & Officer Queue with Verification Loop
     │
[Stage 12] Zone Comparison Analytics, Wilson Confidence Intervals & Funnel Plots
     │
  [READY FOR STAGES 13, 14 & 15] ──> Image ML, Hardening & IoT Telemetry
```

### Stage 0 & 1: Project Setup & Docker Compose Orchestration
- Multi-container architecture configured via `docker-compose.yml`:
  - `db`: PostgreSQL 16 with PostGIS 3.4 extension, healthchecks, and isolated volume persistence.
  - `api`: FastAPI application with hot-reloading and mounted upload volumes.
  - `web`: Vite development server with polling watcher (`usePolling: true`) for seamless file sync on Windows hosts.

### Stage 2: Database Schema, Migrations & Realistic Seeding
- **Alembic Single Schema Path:** Fully reproducible schema migration in `alembic/versions/b9c814892740_initial_schema.py`.
- **Deterministic Pilot Seeding (`seed/load.py`):**
  - Seeded with fixed random seed (`random.seed(42)`).
  - Configures **6 Pilot Study Zones in Greater Bengaluru**: Koramangala, Indiranagar, HSR Layout, Whitefield, Jayanagar, and Malleshwaram.
  - Creates 4 municipal departments: Road Infrastructure (`dept-roads`), Solid Waste Management (`dept-swm`), Stormwater Drainage (`dept-drainage`), and Electrical & Streetlighting (`dept-electrical`).
  - Creates 6 standard categories with differentiated SLA hours (e.g., Pothole: 24h ack / 72h resolve; Streetlight: 12h ack / 24h resolve; Open Garbage: 6h ack / 12h resolve).
  - Populates zone-scoped demo personas: Citizens, Officers, and Zone Heads for all 6 zones, plus a global Admin.
  - Populates realistic multi-report issues with planted operational variations (e.g., Koramangala multi-report potholes, Indiranagar disputed closures, HSR Layout stormwater flooding).

### Stage 3: Authentication & Role-Based Access Control (RBAC)
- JWT-based authentication (`backend/app/core/security.py`) using bcrypt password hashing.
- Four distinct hierarchical roles:
  1. `citizen`: Report defects, track personal reports, verify or dispute repairs.
  2. `officer`: Department and zone-scoped; view operations queue, acknowledge tickets, begin work, resolve with evidence.
  3. `zone_head`: Oversee zonal performance, review aggregated backlog and reopen rates.
  4. `admin`: Global configuration, audit logs, and system monitoring.
- Quick persona switching drawer in the UI (`PersonaDrawer.tsx`) enabling instant evaluation across roles without manual logout/login.

### Stage 4 & 5: Citizen Report Intake, Map Picker & Spatial Boundary Check
- **Map Coordinate Selection (`ReportForm.tsx` & `CityMap.tsx`):** Interactive Leaflet pin dropping with visual boundary checks.
- **Point-in-Polygon Verification:** Pure Python and native PostGIS ray-casting validates whether coordinates fall within pilot polygons. Submissions outside the pilot zone boundaries are safely rejected with descriptive spatial feedback.
- **Secure Image Ingestion Pipeline (`storage.py`):** Strips EXIF metadata (clearing GPS coordinates from file metadata to protect citizen privacy) before writing to `/uploads/`. Validates file size ($\le 10\text{ MB}$) and MIME types (`image/jpeg`, `image/png`, `image/webp`).

### Stage 6 & 7: Staff Visualization & In-Process NLP Text Classifier
- **AI Text Classifier (`backend/app/ml/text_classifier.py`):**
  - Lightweight, pure-Python TF-IDF Vectorizer with centroid cosine similarity.
  - Trained on domain-specific municipal complaints including colloquial terms and local Bengaluru romanized vocabulary (e.g., *gundi*, *kachra*, *khalasa*).
  - Evaluated with conservative thresholding ($\ge 0.50$ confidence required; otherwise returns `None` to prevent erroneous categorization).
  - Endpoint: `POST /api/v1/reports/suggest-category`. Suggestion chips appear interactively in the citizen form as the user types.

### Stage 8 & 9: Canonical Issue Lifecycle & Geospatial Deduplication Engine
- **Spatial Clustering & Deduplication (`backend/app/services/linking.py`):**
  - Uses PostGIS geodetic query (`ST_DWithin` with 25-meter radius buffer) and matching category IDs to find existing open issues.
  - If a matching defect exists, the incoming report is linked as a corroborating observation (`status = "linked"`), automatically incrementing the issue's `report_count`.
  - If no match exists, a new canonical `Issue` is created.
- **State Machine Transitions:**
  $$\text{new} \longrightarrow \text{acknowledged} \longrightarrow \text{in\_progress} \longrightarrow \text{resolved\_pending\_verification} \longrightarrow \begin{cases} \text{closed\_verified} & (\text{Citizen confirms}) \\ \text{reopened} & (\text{Citizen disputes}) \end{cases}$$
- Immutable transition audit logging in the `issue_status_history` table.

### Stage 10: Multi-Factor Explainable Priority Scoring Engine
- **Priority Formula (`backend/app/services/priority.py`):**
  $$\text{Priority Score} = 100 \times \big(0.30 \cdot S + 0.20 \cdot E + 0.20 \cdot C + 0.15 \cdot R + 0.15 \cdot A\big)$$
  - $S$ (**Severity**): Normalized category hazard weight ($0.0 - 1.0$).
  - $E$ (**Exposure**): Arterial vs. residential roadway impact ($0.0 - 1.0$).
  - $C$ (**Citizen Corroboration**): Logarithmic scaling based on deduplicated observation count:
    $$C = \min\left(1.0, \frac{\ln(\text{count})}{\ln(5)}\right)$$
  - $R$ (**Recurrence / Disputed History**): Penalizes defects previously marked resolved but reopened by citizens ($0.5$ for 1 reopen, $1.0$ for $\ge 2$).
  - $A$ (**Age vs. SLA**): Ratio of elapsed time to the category's legally mandated SLA resolution window.
- **Transparent Breakdown:** Every issue card displays a *"Why this score?"* modal explaining the exact mathematical contribution of each term.

### Stage 11: Officer Operations Queue & Citizen Verification Loop
- **Officer Dashboard (`OfficerQueue.tsx`):**
  - Scoped by zone and department.
  - Sorting by priority score, SLA urgency, and age.
  - Transition actions: *Acknowledge Issue*, *Start Work*, and *Mark Resolved* (with mandatory resolution notes).
  - Ground photo evidence thumbnails with a click-to-enlarge Lightbox viewer.
- **Citizen Verification & Dispute Loop (`CitizenReports.tsx`):**
  - Citizens view personal report cards showing visual lifecycle steppers.
  - When an issue is resolved by municipal crews, the citizen receives an interactive verification prompt:
    - **"Confirm Fix"** $\rightarrow$ Transitions ticket to `closed_verified`, collects star rating (1–5) and feedback comment.
    - **"Not Fixed (Dispute)"** $\rightarrow$ Transitions ticket to `reopened`, logs citizen dispute explanation, and increments `reopen_count`.

### Stage 12: Analytics, Fair Metrics & Statistical Rigor
- **Strict Compliance with Agent Rules:** Absolutely **zero composite scores**, **no officer leaderboards**, and **no gamified zone rankings**.
- **Wilson 95% Score Confidence Interval (`compute_wilson_interval`):**
  - For small sample sizes ($n < 20$), raw percentages (e.g., 100% or 0%) are statistically deceptive. The backend calculates true mathematical Wilson score bounds ($z = 1.96$):
    $$w = \frac{\hat{p} + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}$$
  - Any zone with $n < 20$ is explicitly flagged with `insufficient_data = true` and displays an amber warning badge.
- **Spiegelhalter Binomial Funnel Plots (`ZoneComparisonView.tsx`):**
  - Computes $\pm 1.96\text{ SE}$ binomial control limits centered on the citywide average rate:
    $$\text{Control Limits} = P_{\text{city}} \pm 1.96 \sqrt{\frac{P_{\text{city}}(1 - P_{\text{city}})}{n}}$$
  - Classifies zone performance into statistical control flags: `above_band`, `within_band`, or `below_band`.
  - Rendered using responsive inline SVG curves plotting Verified Fix Rate, Citizen Reopen Rate, and SLA Compliance Rate against sample size $n$.
- **Stratified Resolution Times & Backlog Age Bucketing:**
  - Reports median acknowledgement hours and median resolution hours stratified by severity band (`low`, `medium`, `high`).
  - Backlog categorized into aging bands: `<24h`, `24h–72h`, and `>72h`.

---

## 4. Current Platform Capabilities Matrix

| User Persona | Accessible Features & Capabilities |
| :--- | :--- |
| **Citizen** | - File geolocated reports with interactive map pin dropping.<br>- View real-time AI category recommendation chips.<br>- Upload ground evidence photos with automatic EXIF GPS scrubbing.<br>- Track report lifecycle in real-time (*Linked*, *Acknowledged*, *In Progress*, *Resolved*).<br>- Exercise citizen verification rights (Approve closure or dispute & reopen).<br>- Provide post-resolution star ratings and qualitative comments. |
| **Municipal Officer** | - Filter operations queue by assigned department and pilot zone.<br>- Inspect multi-report issue clusters and view linked citizen photos via Lightbox.<br>- View explainable priority breakdowns ($S, E, C, R, A$).<br>- Manage workflow state: Acknowledge $\rightarrow$ Start Work $\rightarrow$ Mark Resolved.<br>- Submit audit-logged resolution descriptions. |
| **Zone Head / Exec** | - Monitor aggregate zone health without deceptive rankings.<br>- Inspect median acknowledgement and resolution durations stratified by severity.<br>- Track backlog distribution across `<24h`, `24–72h`, and `>72h` age bands.<br>- Track citizen dispute rates and Wilson 95% confidence intervals.<br>- Filter out low-sample noise ($n < 20$ insufficient data warnings). |
| **System Admin** | - Switch between all personas via the Persona Drawer for evaluation.<br>- View global citywide maps with all 6 pilot zones rendered as colored GeoJSON boundaries.<br>- Inspect full audit trails in `issue_status_history` and `feedbacks`.<br>- Inspect API health at `/api/v1/health`. |

---

## 5. Database Schema & API Reference

### Core Database Entities

```
┌─────────────┐       ┌──────────────┐       ┌─────────────────┐
│    Zone     │◄──────│     User     │◄──────│     Report      │
└─────────────┘       └──────────────┘       └────────┬────────┘
       ▲                     ▲                        │
       │                     │                        ▼
┌──────┴──────┐       ┌──────┴───────┐       ┌─────────────────┐
│ Department  │◄──────│    Issue     │◄──────│   Attachment    │
└─────────────┘       └──────┬───────┘       └─────────────────┘
       ▲                     │
       │                     ▼
┌──────┴──────┐       ┌──────────────┐
│  Category   │       │   Feedback   │
└─────────────┘       └──────────────┘
```

1. **`users`**: ID, email, password_hash, full_name, role (`citizen`, `officer`, `zone_head`, `admin`), zone_id, department_id, is_demo.
2. **`zones`**: ID, name, corporation, description, `geom` (PostGIS MultiPolygon, 4326), `geom_geojson`, is_demo.
3. **`departments`**: ID, name, code, description.
4. **`categories`**: ID, name, code, department_id, default_severity, default_exposure, sla_ack_hours, sla_resolve_hours.
5. **`issues`**: ID, category_id, department_id, zone_id, status, `location` (PostGIS Point, 4326), latitude, longitude, severity_score, priority_score, priority_breakdown (JSON), ack_due_at, resolve_due_at, acknowledged_at, resolved_at, verified_at, closed_at, reopen_count, report_count, is_synthetic.
6. **`reports`**: ID, reporter_id, issue_id, category_user_id, category_pred_id, pred_confidence, description, `location` (PostGIS Point, 4326), latitude, longitude, zone_id, status (`submitted`, `linked`, `rejected`), is_synthetic, created_at.
7. **`attachments`**: ID, report_id, filename, storage_path, file_size, mime_type, dhash, created_at.
8. **`feedbacks`**: ID, issue_id, reporter_id, verdict (`fixed`, `not_fixed`), rating (1–5), comment, created_at.
9. **`issue_status_history`**: ID, issue_id, old_status, new_status, changed_by_user_id, note, created_at.

### Key API Endpoints Catalog

- **System Health:**
  - `GET /api/v1/health` — Service readiness, PostGIS connectivity, classifier status.
- **Authentication:**
  - `POST /api/v1/auth/login` — OAuth2 form login returning JWT bearer token.
  - `GET /api/v1/auth/me` — Retrieve profile of currently authenticated user.
- **Reporting & Classification:**
  - `POST /api/v1/reports` — Multipart submission with description, coordinates, category, and file upload.
  - `GET /api/v1/reports/mine` — Retrieve all reports submitted by the logged-in citizen.
  - `POST /api/v1/reports/suggest-category` — Real-time NLP category suggestion chip.
- **Issue Operations:**
  - `GET /api/v1/issues` — Filterable operations queue (by zone, department, status, priority).
  - `POST /api/v1/issues/{id}/transition` — Transition issue state (`acknowledge`, `start_work`, `resolve`).
  - `POST /api/v1/issues/{id}/verify` — Citizen approval or dispute (`fixed` vs. `not_fixed`).
- **Analytics & Zone Comparison:**
  - `GET /api/v1/analytics/summary` — Aggregate citywide counters and department breakdowns.
  - `GET /api/v1/analytics/zone-comparison` — Stage 12 comparison endpoint: Wilson CIs, funnel control flags, stratified resolution times, and backlog age bands.
  - `GET /api/v1/analytics/demo-personas` — Helper endpoint powering the Persona Switcher.

---

## 6. Blueprint for Next Stages (Stages 13, 14 & 15)

This section provides the concrete architectural roadmap for subsequent engineering steps (e.g., for ChatGPT or future development iterations):

### Stage 13 — Computer Vision Image Model & Public Works Module
- **Objective:** Integrate an automated road damage detection model (YOLOv8 / RDD2020) and a municipal public works notification module.
- **Requirements & Specifications:**
  1. **Detector Model Packaging:**
     - Wrap inference behind an environment flag: `ENABLE_IMAGE_MODEL=false` by default.
     - Model absence or inference timeout must **never** block report submission (strict defensive fallback).
     - Store bounding boxes, detected classes (e.g., `D00` longitudinal crack, `D40` pothole), and confidence in `ml_predictions` table.
     - Calculate defect severity from the largest bounding box area ratio relative to image size. Feed into priority formula only when `severity_source = "image"`.
  2. **Public Works Coordination Module:**
     - Create `public_works` table: `id`, `title`, `agency` (e.g., BWSSB, BESCOM, Metro Rail), `description`, `geom` (MultiPolygon or LineString), `start_date`, `expected_end_date`, `status`.
     - Spatial Proximity Alert: When a citizen submits a defect report within 100 meters of an active public works project, trigger an in-app advisory notice informing the user that the road is under scheduled utility excavation.
     - Frontend layer in `CityMap.tsx` displaying active public works corridors.

### Stage 14 — Hardening, Deployment & Scale Verification
- **Objective:** Production-grade security audit, rate limiting, and database stress validation.
- **Requirements & Specifications:**
  1. **Security & Input Hardening:**
     - Implement API rate limiting using `slowapi` (e.g., 60 requests/minute for reporting endpoints).
     - Security response headers: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`.
     - Exhaustive authorization matrix test checking every role against every endpoint.
  2. **Synthetic Load Stress Test (5,000 Records):**
     - Script to generate 5,000 synthetic reports and cluster into issues across Bengaluru.
     - Verify database query plans (`EXPLAIN ANALYZE`) for spatial index scans on `idx_issues_location` and `idx_reports_location`.
     - Confirm all list endpoints respond within $< 150\text{ ms}$ under load.

### Stage 15 (Stretch / Hardware) — Physical IoT Sensor Telemetry
- **Objective:** Ingest telemetry from physical or simulated ESP32 ultrasonic water-logging nodes.
- **Requirements & Specifications:**
  1. **Device Authentication:** Hashed API keys (`device_key_hash`) per registered sensor node.
  2. **Ingest Endpoint:** `POST /api/v1/sensor-observations` receiving water depth (cm), timestamp, and device ID.
  3. **Auto-Issue Creation:** If water depth exceeds configured flood threshold (e.g., $> 15\text{ cm}$), automatically create or link a Stormwater Drainage issue with `severity_source = "sensor"` and top priority score.
  4. **Firmware:** ESP32 C++ sketch in `hardware/` directory with zero committed secrets.

---

## 7. Context & Prompting Template for ChatGPT / Future Agents

When continuing work on this project using ChatGPT or other LLMs, copy and paste the following context snippet:

```text
You are continuing development on the "Urban Infrastructure Intelligence (CivicIntel)" project.
Here is the current system state:
- Tech Stack: FastAPI, PostgreSQL 16 + PostGIS, SQLAlchemy 2.0, Alembic, React (Vite) + TypeScript.
- Completed: Stages 0 to 12 are fully implemented and tested with Pytest.
  - PostGIS spatial deduplication (25m buffer) is active.
  - State machine: new -> acknowledged -> in_progress -> resolved_pending_verification -> closed_verified / reopened.
  - Multi-factor priority score: P = 100 * (0.30*S + 0.20*E + 0.20*C + 0.15*R + 0.15*A).
  - Stage 12 Analytics: Wilson 95% Confidence Intervals, Spiegelhalter Funnel Plots, No composite scores/rankings, and n < 20 insufficient data safeguards.
- Next Task: [Specify Stage 13 (Image Model / Public Works), Stage 14 (Hardening), or Stage 15 (IoT Sensor)]
- Critical Constraint (docs/AGENT_RULES.md): Maintain backward compatibility, keep API contracts stable, validate all input, and never introduce gamified scorecards or officer leaderboards.
```

---

*Report prepared and validated against repository commit history and test suites.*

# Voice-AI-Agent

Shramii simulates Hindi and English calls for a Delhi appliance repair team. A dispatcher can run the ten scheduled calls, type customer replies, review uncertain cases and print each technician’s confirmed jobs.

[Three-minute demo](evidence/demo.mp4) · [Agent flow](docs/flow.md) · [Integration design](docs/integration.pdf) · [Eight case results](evidence/results.md) · [Local tracing](#local-tracing) · [Training pairs](data/training.jsonl)

## What the demo does

A fresh run starts with ten reservations, four waitlisted customers and three technicians. The two empty positions are available for moves. Only newly released positions trigger waitlist offers. On the recorded run, five original visits were confirmed, one was cancelled and four stayed under review. Two replacements brought the final schedule to **seven confirmed jobs**.

The extractor uses real Delhi Metro station names in two scripts, and the knowledge base includes Samsung India washer error codes. Customers and bookings are fictional. The simulated shop charges ₹250 for inspection and refers questions about total repair costs to a human. See [data sources and editing instructions](data/SOURCES.md). No calls or messages are sent.

## Start the app with Docker

Install Python 3.12, Docker Desktop or Docker Engine with Compose v2.20.2 or later, and Ollama. Start Docker and Ollama, then open a terminal in the project directory.

### Windows with PowerShell and uv

The services command creates `.env` from the example on first use and preserves an existing configuration. The launcher installs Python dependencies in the project directory.

```powershell
ollama pull qwen2.5:3b
.\services.ps1 up
.\start.ps1 test
.\start.ps1 batch
.\start.ps1 serve
```

### Standard Python setup

```bash
python -m venv .venv
# On PowerShell activate with .\.venv\Scripts\Activate.ps1
# On macOS or Linux activate with source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
docker compose up -d --wait
ollama pull qwen2.5:3b
python -m pytest -q -rs
python -m shramii batch
python -m shramii serve
```

Open [the dashboard](http://127.0.0.1:8000). Stop the server with Ctrl+C.

A full model-assisted batch can take a few minutes on CPU. The agent retries a timeout or invalid output once, then places the visit under review. To use both real databases without Ollama, skip the model download and set `EXTRACTOR=rules` in `.env` before running a batch. A separate SQLite mode is available for offline development by omitting the database configuration. A failed PostgreSQL connection never switches to SQLite.

## Reviewer walkthrough

1. Use **Reset batch** to start tomorrow’s schedule in Asia/Kolkata. Check **Also clear simulated opt-outs** only for a completely fresh fixture. An ordinary reset retains contact suppression. Reset replaces the active simulation and retains the outbox history.
2. Select **V01** and press **1**. Ask `जाँच का शुल्क कितना है?` and check the source `PRICE-01`. Reply `फ्रिज ठंडा नहीं कर रहा है। राजीव चौक के पास, सुबह 10 से 12 बजे।`. Expand **Extracted JSON**.
3. Press **2** on **V04**. In **Waitlist**, W01 cannot take the morning visit. W02 holds the offer. Press **1** and enter `AC is leaking, near Rajouri Garden, 10 to 12`. The job now belongs to W02.
4. Select **Run batch** for untouched calls. The batch leaves partially entered conversations to the dispatcher. Open **Review queue** and inspect the urgent report on V06, the unknown price on V07 and the opt-out on V08. A reviewer name and reason are required to cancel or reopen a held case. Only resume after a human has resolved the issue.
5. Open **Schedule**, filter a technician and print. Only confirmed visits appear. Replay V05 separately after a fresh reset to test a full window. Press **3**, enter `Washer leaking, near Mandi House, 10 to 12`, then accept or reject the proposed alternative.

### Text console

```bash
python -m shramii reset --fresh
python -m shramii call V01
python -m shramii batch
python -m shramii show --tech T2
python -m shramii review V06 --decision resume --reviewer Neha --reason "Safety follow-up completed"
python -m shramii show
```

The Windows launcher accepts the same arguments in place of `python -m shramii`. Use Enter for silence or `/pause` to leave a live case held. Type `yes` or `हाँ` to accept an offered move. A timeout on a waitlist offer expires it and advances to the next compatible customer. The simulator represents timeouts as input events.

## PostgreSQL and MongoDB

The [Compose file](compose.yaml) starts PostgreSQL 17 and MongoDB 8 in separate containers with named volumes. On Windows, use the commands below to check health, filter the schedule and deliver any pending audit records.

```powershell
.\services.ps1 status
.\start.ps1 show --tech T2
.\start.ps1 audit
```

Windows clients connect to `127.0.0.1:55432` for PostgreSQL and `127.0.0.1:57017` for MongoDB. The Compose credentials are for local use. Use dedicated databases. Stop the app before using `.\services.ps1 stop` or `docker compose stop`. The volumes retain the data.

The query commands below assume a Docker CLI connected to the engine. On the original Windows development machine, `services.ps1` can also start a separately provisioned Linux VM. That setup needs internet access and several minutes to boot. A fresh clone uses Docker Compose directly.

**PostgreSQL** holds identities, permissions, technicians, visits, waiting-list availability, call events, reviews, schedule and an outbox. The [schema](schema.sql) enforces one position per visit and one owner per date, technician and window. Every event has a unique ID. A run-level writer lock serializes the small batch, including the detail call. The application records the input before routing and commits the decision, reservation and audit payload together. Only after commit can an acknowledgement reach the UI. Duplicate event IDs return the original result. A reused ID with different text or a stale revision is rejected. Moves release the previous slot and reserve a new one in the same transaction.

**MongoDB** holds variable-length call snapshots, structured extraction, source IDs and decision history, keyed by event ID. Snapshot documents include the visit and run IDs. If delivery fails, SQL retains pending audit events. The next turn or `audit` retries idempotent upserts. An outbox is also available in SQLite-only mode. The SQL review list is authoritative for currently open cases. A past handoff remains in the audit history after resolution.

Run the SQL query in the PostgreSQL container with `docker compose exec postgres psql -U shramii -d shramii`. Check the table with `\d schedule`. The active date is frozen when a batch starts.

```sql
SELECT technician_id, slot_id, visit_id
FROM schedule
WHERE service_date = (SELECT service_date FROM dispatch WHERE singleton = 1)
  AND status = 'confirmed'
ORDER BY technician_id, slot_id;

SELECT run_id, service_date FROM dispatch;
```

Start the Mongo shell with `docker compose exec mongo mongosh shramii`. To isolate a batch, include the run ID from SQL in the query filter.

```javascript
db.calls.findOne({visit_id: "V06", handoff: true})
db.calls.find({handoff: true}, {visit_id: 1, reason: 1, _id: 0})
```

## Graph, retrieval and evidence

- [graph.py](shramii/graph.py) connects permission, calling, FAQ, detail, decision and handoff nodes with LangGraph. Every turn reloads the durable state for the same visit. Invalid keys get one retry. Silence, uncertainty and urgent issues cannot confirm a visit.
- [language.py](shramii/language.py) uses a LangChain prompt, local ChatOllama and strict Pydantic output. The local extractors normalize known landmarks and time ranges. A model cannot independently change a reservation or opt a customer out. The small bilingual [knowledge base](data/knowledge.json) uses phrase retrieval with a source ID and a fixed answer in the matching language. Unsupported prices or missing evidence cause a handoff.
- [store.py](shramii/store.py) implements transactions, availability checks, replay protection, first-compatible waitlist ordering, audit replay and reconciliation.
- The [narrated video](evidence/demo.mp4) uses captured simulator screens and local synthesized narration. The walkthrough uses the rule-based extractor with both Docker databases and explains how to reproduce the two tracing scenarios.
- The [integration design](docs/integration.pdf) is a single proposed implementation page. The simulator has no live booking connector, telephony or production authentication.

## Local tracing

With Ollama running and `EXTRACTOR=ollama` set in `.env`, run these commands in the Python environment.

```bash
python -m shramii traces
python -m scripts.trace_report
```

Open `evidence/traces.html` locally. The viewer shows a successful Hindi confirmation and a second call that times out twice, holds the booking and recovers after review. LangChain callbacks save the LangSmith run trees as `evidence/trace-success.json` and `evidence/trace-failed.json`. Git ignores the reports. No LangSmith account or upload is needed.

## Verification

```bash
python -m pytest -q -rs
python -m scripts.evidence
```

The [recorded suite](evidence/tests.txt) has **24 passing tests and zero skips**. It covers the eight assignment cases, language equivalence, training records, slot collisions, repeated events, offer expiry, human review, outages and the live database pair. [Case transcripts](evidence/cases.json) show the replies and decisions.

The [database run](evidence/batch.json) used PostgreSQL 17.12 and MongoDB 8.0.40 in Docker. The integration test compares every SQL event ID with its MongoDB document ID, checks all four handoffs and verifies that retrying delivery creates no duplicates. One separate unit test uses mongomock to inject an outage. The [Ollama batch](evidence/ollama.json) records another run on the same two services. [Container query output](evidence/docker.txt) shows server versions, image IDs, confirmed jobs and MongoDB handoffs.

The live test and evidence generator read `TEST_DATABASE_URL` and `TEST_MONGODB_URI` from `.env`. Each run creates unique test databases and drops only those databases on exit. The Compose user can create databases. Missing test URLs cause the integration test to skip. Running the evidence generator requires both services and overwrites the case and batch reports. Use `.\start.ps1 evidence` on Windows to rebuild them.

The ten [JSONL examples](data/training.jsonl) contain five Hindi and five English samples. No training is required.

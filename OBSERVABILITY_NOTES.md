# Observability — What We Did and Why

A companion to `DOCKER_NOTES.md`, focused on the logs/traces/metrics half of this
project. Written for someone new to observability. Grounded in the actual files here.

---

## 0. The problem observability solves

Once your app is more than one process, "is it working?" gets hard to answer. A slow
request might be slow in the API, in Postgres, in Redis, or in the call to Reddit.
Logs alone tell you *what happened*; they don't tell you *how one request flowed
through all the services*, or *how the system behaves over time*.

Observability answers those with **three pillars**, and we wired up all three:

| Pillar | Question it answers | Our tool |
|---|---|---|
| **Logs** | What happened, in detail, at this moment? | **Loki** |
| **Traces** | What path did *this one request* take, and where did time go? | **Tempo** |
| **Metrics** | How is the system behaving over time, in aggregate? | **Prometheus** |

All three are viewed in one place: **Grafana**. A collector, **Alloy**, ships logs
and traces to their stores.

---

## 1. The cast (what each container does)

| Service | Role | Port |
|---|---|---|
| **Alloy** | Collector/agent. Reads container logs and receives traces, forwards them on | 4317/4318/12345 |
| **Loki** | Log database. Stores and indexes log lines | 3100 |
| **Tempo** | Trace database. Stores and searches distributed traces | 3200 |
| **Prometheus** | Metrics database. *Pulls* numbers from the app on a timer | 9090 |
| **Grafana** | The UI. Queries all three and correlates them | 3000 |

Think of Alloy as the **delivery driver**, Loki/Tempo/Prometheus as three
**warehouses** (one per data type), and Grafana as the **storefront** where you
browse all of it.

---

## 2. Pillar 1 — Logs (→ Loki)

### What we changed in the app
Plain `print()` logs are unstructured text — hard to filter and impossible to link to
a trace. So `app/src/logging_conf.py` emits **one-line JSON** per log, like:

```json
{"timestamp":"2026-06-21T07:17:39Z","level":"INFO","logger":"uvicorn.access",
 "message":"GET /health/deep 200","trace_id":"e824d78...","span_id":"a1b2c3..."}
```

The two fields that matter most are `trace_id` and `span_id`. The formatter pulls
them from the currently-active OpenTelemetry span. **This is the glue** that later
lets a log line link to its trace.

### How the logs reach Loki
We did **not** make the app talk to Loki directly. Instead:

1. The app writes JSON logs to **stdout** (standard Docker practice).
2. **Alloy** discovers running containers via the Docker socket
   (`/var/run/docker.sock`, bind-mounted in `docker-compose.yml`) and reads their
   stdout logs.
3. Alloy pushes them to **Loki** at `http://loki:3100/loki/api/v1/push`, tagging each
   with the container name as a label.

**Why a collector instead of the app pushing logs itself?** It keeps logging concerns
out of the app, works for *every* container (even Postgres/Redis) for free, and means
the app doesn't break if Loki is down. This is the standard "agent scrapes stdout"
pattern.

### How we verified it
```bash
curl -G "http://localhost:3100/loki/api/v1/query_range" \
  --data-urlencode 'query={container=~".*api.*"}'
```
Loki uses **LogQL** (think SQL-for-logs). `{container="..."}` selects a stream;
`|= "trace_id"` filters to lines containing that text. We saw real JSON log lines
come back — proof the pipeline worked.

---

## 3. Pillar 2 — Traces (→ Tempo)

### What a trace is
A **trace** follows one request across the whole system. It's a tree of **spans**,
where each span is one unit of work with a start/end time. For a single
`GET /health/deep` you might see:

```
span: GET /health/deep            (12 ms)   <- root span, created by FastAPI
 ├─ span: SELECT 1 (postgres)     (3 ms)    <- created by the psycopg instrumentor
 └─ span: PING (redis)            (1 ms)    <- created by the redis instrumentor
```

Now you can *see* where time went, instead of guessing.

### What we changed in the app
`app/src/telemetry.py` sets up OpenTelemetry (OTel — the vendor-neutral standard for
traces/metrics):

- Creates a `TracerProvider` tagged with `service.name = "reddit-trend-api"` (so
  Tempo knows who sent the trace).
- Adds an **OTLP gRPC exporter** pointing at `OTEL_EXPORTER_OTLP_ENDPOINT`
  (`http://alloy:4317`) — i.e. it sends spans to Alloy.
- **Auto-instruments** FastAPI, psycopg, redis, and `requests` (used by PRAW). This is
  the key: we wrote almost no tracing code. The instrumentation libraries wrap those
  frameworks and create spans automatically for every request, query, and HTTP call.

### How traces reach Tempo
1. App exports spans (OTLP/gRPC) → **Alloy** (`otelcol.receiver.otlp` on `:4317`).
2. Alloy forwards them → **Tempo** (`tempo:4317`).
3. Tempo stores them, searchable by trace ID, service, duration, etc.

Alloy sits in the middle for the same reason as with logs: one collection point,
app stays decoupled from the backend.

### How we verified it
```bash
curl -G "http://localhost:3200/api/search" \
  --data-urlencode 'q={ .service.name="reddit-trend-api" }'
```
Tempo uses **TraceQL** (`{ .service.name="..." }`). It returned trace IDs with
`rootServiceName: reddit-trend-api` — proof spans made it through Alloy into Tempo.

---

## 4. Pillar 3 — Metrics (→ Prometheus)

### Push vs. pull — the key difference
Logs and traces are **pushed** out of the app. Metrics work the opposite way:
**Prometheus pulls** them. The app just exposes a `/metrics` endpoint with current
numbers; Prometheus scrapes it every 15s and stores the time series.

### What we changed in the app
One line in `app/src/main.py`:
```python
Instrumentator().instrument(app).expose(app)
```
`prometheus-fastapi-instrumentator` adds a `/metrics` endpoint and automatically
tracks request counts, latencies (as histograms), and in-progress requests — labeled
by HTTP method, path, and status.

### How Prometheus collects them
`observability/prometheus/prometheus.yml` tells it where to scrape:
```yaml
scrape_configs:
  - job_name: api
    static_configs:
      - targets: ["api:8000"]   # pull http://api:8000/metrics every 15s
```

### How we verified it
```bash
curl "http://localhost:9090/api/v1/targets?state=active"     # is "api" UP?
curl "http://localhost:9090/api/v1/query?query=http_requests_total"
```
Prometheus uses **PromQL**. The target showed `up`, and `http_requests_total` had real
per-endpoint counts (e.g. `/health` = 40) — proof scraping worked.

**Why pull?** Prometheus controls timing, automatically knows when a target is *down*
(scrape fails), and a brief app blip doesn't lose metrics — it just scrapes again.

---

## 5. The payoff — correlation in Grafana

Three separate data stores would be only mildly useful. The real power is **jumping
between them about the same request**. We configured that in
`observability/grafana/provisioning/datasources/datasources.yml`:

- **Loki → Tempo** (a *derived field*): Grafana reads the `trace_id` out of each JSON
  log line and turns it into a clickable link to the Tempo trace.
- **Tempo → Loki** (`tracesToLogsV2`): from a trace, jump to the logs emitted during
  it.

So the workflow becomes:

```
See a spike in Prometheus (metrics)         "p95 latency jumped at 14:03"
        │  click into the time range
        ▼
Find slow traces in Tempo (traces)          "this request took 1.8s — in the Reddit call"
        │  click the trace_id
        ▼
Read the exact logs for it in Loki (logs)   "401 Unauthorized from Reddit"
```

That metrics → traces → logs drill-down is the entire point of the three pillars, and
we verified the linking field end-to-end: app logs carried a `trace_id`, and the same
ID existed as a trace in Tempo.

---

## 6. Why OpenTelemetry + Grafana stack specifically

- **OpenTelemetry (OTel)** is a vendor-neutral standard. We instrument *once*; if we
  later swap Tempo for another trace backend, the app code doesn't change — only the
  exporter endpoint does. No lock-in.
- **The Grafana "LGTM" stack** (Loki, Grafana, Tempo, Mimir/Prometheus) is fully open
  source and free, runs locally in Docker, and is built to correlate the three pillars
  out of the box.

---

## 7. Data flow, all together

```
                         ┌──────── app (api + worker) ────────┐
                         │ writes JSON logs to stdout          │
                         │ exports OTLP spans  ───────────┐    │
                         │ exposes /metrics  ◄──────────┐ │    │
                         └──────────────────────────────┼─┼────┘
                                                         │ │
   docker.sock (reads container stdout)                 │ │
            │                                            │ │
            ▼                                            │ │
        ┌───────┐  logs   ┌──────┐                       │ │
        │ Alloy │ ───────►│ Loki │                       │ │
        │       │ traces  ├──────┤◄──────────────────────┘ │
        │       │ ───────►│Tempo │                         │
        └───────┘         └──────┘                         │
                                    scrape /metrics every 15s
        ┌────────────┐  ◄──────────────────────────────────┘
        │ Prometheus │
        └────────────┘
              ▲   ▲   ▲
              │   │   │   queries all three + correlates
        ┌─────┴───┴───┴─────┐
        │      Grafana       │  ── you, at http://localhost:3000
        └────────────────────┘
```

---

## 8. Query-language cheat-sheet

| Store | Language | Example |
|---|---|---|
| Loki | **LogQL** | `{container="project1-api-1"} \|= "error"` |
| Tempo | **TraceQL** | `{ .service.name="reddit-trend-api" && duration > 500ms }` |
| Prometheus | **PromQL** | `rate(http_requests_total[5m])` |

## 9. Term cheat-sheet

| Term | Meaning |
|---|---|
| Span | One timed unit of work (a DB query, an HTTP call) |
| Trace | A tree of spans for one request; identified by a `trace_id` |
| Instrumentation | Code that auto-creates spans/metrics for a framework |
| OTLP | OpenTelemetry's wire protocol for sending traces/metrics |
| Exporter | The app-side piece that sends telemetry to a collector/backend |
| Collector (Alloy) | Receives/scrapes telemetry and forwards it to backends |
| Scrape (pull) | Prometheus fetching `/metrics` on a schedule |
| Label | Key/value attached to logs/metrics for filtering (`container=...`) |
| Derived field | A Grafana rule that turns log text (a `trace_id`) into a link |
| Correlation | Jumping between metrics ↔ traces ↔ logs for the same request |
```

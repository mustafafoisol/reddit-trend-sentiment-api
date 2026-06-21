# Docker — What We Did and Why

A reference for this project, written for someone new to Docker. It explains every
Docker concept we used, grounded in the actual files in this repo.

---

## 0. The core problem Docker solves

Our app isn't just Python. To run, it needs: a specific Python version, Postgres,
Redis, Loki, Tempo, Prometheus, Grafana, and Alloy — **9 programs** that must all be
installed, configured, started in the right order, and able to talk to each other.

Installing all of that directly on Windows would be painful, version-fragile, and
hard to reproduce on another machine. Docker fixes this by packaging each program
(plus its exact dependencies) into an isolated, portable unit. The whole stack
becomes one command: `docker compose up`.

Two ideas underpin everything:

- **Image** = a frozen, read-only template (an app + its dependencies). Like a class.
- **Container** = a running instance of an image. Like an object. You can start many
  containers from one image (we run *two* — `api` and `worker` — from a single image).

---

## 1. The Dockerfile — building OUR image

Postgres, Redis, Grafana, etc. are official images we just download. But our Python
app is **ours**, so we describe how to build its image in `app/Dockerfile`:

```dockerfile
FROM python:3.12-slim          # start from a tiny official Python image
ENV PYTHONUNBUFFERED=1         # so logs appear live, not buffered
WORKDIR /app                   # work inside /app in the container
COPY requirements.txt .        # copy deps list FIRST...
RUN pip install -r requirements.txt   # ...and install them
COPY src/ ./src/               # then copy our source code
COPY tests/ ./tests/
EXPOSE 8000                    # document the port the app listens on
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Why copy `requirements.txt` before the source code?** Docker builds images in
*layers* and caches each one. Dependencies change rarely; source code changes
constantly. By installing deps in their own layer first, editing a `.py` file only
rebuilds the fast last layers — not the slow `pip install`. This ordering saved us
time on every rebuild.

**Why `--host 0.0.0.0`?** Inside a container, `127.0.0.1` means "only this container."
To accept traffic from outside (other containers or your browser) the server must
bind to `0.0.0.0`.

**`CMD`** is the default command when the container starts — here, launch the API.

---

## 2. docker-compose.yml — orchestrating the 9 services

Running 9 containers by hand (`docker run ...` nine times, with all the right flags,
in the right order) is error-prone. `docker-compose.yml` declares the whole system
once, and `docker compose up` brings it all up. Each entry under `services:` is one
container. Below are the concepts it gave us.

### 2a. Build vs. pull
```yaml
  api:
    build: ./app          # BUILD our image from app/Dockerfile
  postgres:
    image: postgres:16-alpine   # PULL a ready-made image from Docker Hub
```
We build our own code; we reuse official images for everything else. The `-alpine`
tag means a stripped-down, smaller Linux base — faster downloads, less disk.

### 2b. Networking — services find each other by name
We never hardcoded an IP address. Compose puts all services on one private network
where the **service name is the hostname**. That's why our config says:

```yaml
    environment:
      POSTGRES_HOST: postgres            # the hostname IS the service name
      REDIS_URL: redis://redis:6379/0
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4317
```

The API reaches the database at `postgres`, the cache at `redis`, the collector at
`alloy`. No IPs, no fragile config — Docker's internal DNS resolves the names.

**Necessary because** a distributed app is useless if the parts can't address each
other reliably. Container IPs change on restart; service names don't.

### 2c. Ports — exposing containers to YOUR machine
```yaml
    ports:
      - "8000:8000"    # hostPort:containerPort
```
`HOST:CONTAINER`. This is what lets your browser hit `localhost:8000` (api),
`localhost:3000` (Grafana), `localhost:9090` (Prometheus). Services talk to each
other *inside* the network without needing a published port; we only publish the
ones a human needs to reach.

### 2d. Volumes — making data survive
Containers are disposable; their internal filesystem vanishes when removed. To keep
data, we mount **volumes**. We used two kinds:

```yaml
  postgres:
    volumes:
      - pgdata:/var/lib/postgresql/data     # NAMED VOLUME (managed by Docker)
  loki:
    volumes:
      - ./observability/loki/loki.yaml:/etc/loki/loki.yaml:ro   # BIND MOUNT
```

- **Named volume** (`pgdata:...`): Docker-managed storage for *data we generate*
  (database rows, Grafana settings, trace/log history). Survives `docker compose down`.
- **Bind mount** (`./path:/path:ro`): maps a file/folder from *your repo* into the
  container — used for *config we wrote* (Loki/Tempo/Prometheus/Alloy/Grafana configs).
  `:ro` = read-only, so the container can't alter our source config.

**Necessary because** without `pgdata`, every restart would wipe your tracked
subreddits and trends. Without bind mounts, we'd have to rebuild an image every time
we tweaked a config line.

### 2e. Startup order — depends_on + healthchecks
The API needs the database *ready*, not just *started*. Postgres takes a second or
two to accept connections. So:

```yaml
  postgres:
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
  api:
    depends_on:
      postgres:
        condition: service_healthy   # wait until postgres is actually READY
```

A **healthcheck** is a command Docker runs repeatedly; the container is only
"healthy" when it passes. `depends_on ... condition: service_healthy` makes the API
wait for that. Our own `api` healthcheck hits `/health`, which is how `docker
compose ps` could show `(healthy)`.

**Necessary because** without it, the API would start, try to connect to a
not-yet-ready database, and crash on boot — a classic race condition.

### 2f. Configuration via environment — env_file + environment
```yaml
    env_file: .env          # secrets/config from a gitignored file
    environment:
      POSTGRES_HOST: postgres   # values set right here
```
`.env` holds things that change per environment or must stay secret (Reddit
credentials, DB password) and is **git-ignored**. `environment:` sets fixed,
non-secret values inline. The app reads them all via `os.getenv(...)` in
`app/src/config.py`.

**Necessary because** the same image must run on your machine and anyone else's
without code changes — config comes from the outside, not baked into the image.

### 2g. One image, two roles — the api/worker pattern
```yaml
  api:
    build: ./app
    image: project1-app
  worker:
    build: ./app
    image: project1-app
    command: ["python", "-m", "src.worker"]   # OVERRIDE the default CMD
```
Both services use the **same built image** (`project1-app`). `api` uses the
Dockerfile's default `CMD` (uvicorn); `worker` overrides `command:` to run the poller
instead. Same code, two running shapes.

**Necessary because** the web server (answers requests) and the poller (fetches
Reddit on a timer) are different jobs but share all the same code. Building one image
and running it two ways is cleaner than maintaining two images.

### 2h. restart policy
```yaml
  worker:
    restart: unless-stopped   # if it crashes, Docker restarts it
```
Keeps the background poller resilient without us babysitting it.

---

## 3. The commands we actually used

| Command | What it did |
|---|---|
| `docker compose config -q` | Validate the YAML before building |
| `docker compose build api` | Build our image (run pip, surface dep errors early) |
| `docker compose run --rm --no-deps api python -m pytest tests/` | Run tests in a throwaway container |
| `docker compose up -d` | Start the whole stack in the background (`-d` = detached) |
| `docker compose ps` | List services + health status |
| `docker compose logs -f worker` | Stream a service's logs |
| `docker compose down` | Stop & remove containers (keeps named volumes) |
| `docker compose down -v` | Also delete the volumes (full reset) |

**Why we built and tested before `up`:** catching a bad dependency pin or an import
error in a 5-second build/test is far cheaper than discovering it after launching 9
containers. We verified each layer (build → tests → import → endpoints → backends)
so a failure pointed at exactly one cause.

---

## 4. How the pieces connect (the payoff)

```
Your browser ──:8000──> [api] ──network name "postgres"──> [postgres] (named volume: data persists)
                          │   ──network name "redis"─────> [redis]
                          │   emits OTLP traces + JSON logs
[worker] (same image) ────┘            │
                                       ▼
                         [alloy]  (reads container logs via docker.sock,
                                   receives OTLP traces on :4317)
                            │  logs ──> [loki]      traces ──> [tempo]
                            │
   [prometheus] ──scrapes :8000/metrics──> [api]
                            │
   Your browser ──:3000──> [grafana] ──> reads Loki + Tempo + Prometheus
```

Every Docker concept above exists to make this diagram *just work* with one command:
isolated images so versions don't clash, a shared network so names resolve, volumes
so data and config persist, healthchecks so startup is ordered, and env config so
nothing secret is hardcoded.

---

## 5. Mental model cheat-sheet

| Term | One-line meaning |
|---|---|
| Image | Frozen template (app + dependencies) |
| Container | A running instance of an image |
| Dockerfile | Recipe to build an image |
| `docker compose` | Run/define many containers together |
| Service | One container definition in compose |
| Named volume | Docker-managed persistent data store |
| Bind mount | A host file/folder mapped into a container |
| Network | Private LAN where service names = hostnames |
| Port mapping | Expose a container port to your machine |
| Healthcheck | Probe that marks a container ready/healthy |
| `depends_on` | Start ordering between services |
```

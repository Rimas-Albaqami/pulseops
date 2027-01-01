# Architecture

## Parts

| Part | Job | If it stops |
|---|---|---|
| `web` | Serves the app and forwards `/api` | Nobody can look, checks continue |
| `api` | Accounts, monitors, incidents, statistics | Same |
| `worker` | Runs checks, opens incidents, sends alerts | No checks. The API notices and the app warns |
| `db` | Everything that must survive a restart | Worker and API wait and continue when it is back |

The API and the worker are the same code and image with different commands.

## The life of a check

```mermaid
sequenceDiagram
  participant W as Worker
  participant D as PostgreSQL
  participant S as Service
  participant M as Mail server
  W->>D: take due monitors (FOR UPDATE SKIP LOCKED), book the next check
  W->>S: GET /health, to the address that was checked
  S-->>W: 503
  W->>D: one transaction: check + incident + event + email
  W->>D: next waiting email?
  W->>M: send
  W->>D: mark as sent
```

## When is it an incident?

```mermaid
stateDiagram-v2
  Healthy --> Slow: N slow checks in a row
  Healthy --> Down: N failed checks in a row
  Slow --> Down: N failed checks in a row
  Slow --> Healthy: M good checks in a row
  Down --> Healthy: M good checks in a row
```

N and M are set per monitor (both 2 by default). The start is the **first** bad check and the end is the **first** good
one, so waiting for confirmation does not change the recorded length.

## Database

```mermaid
erDiagram
  users ||--o{ monitors : owns
  users ||--o{ refresh_tokens : has
  users ||--o{ emails : receives
  monitors ||--o{ checks : has
  monitors ||--o{ incidents : has
  incidents ||--o{ incident_events : has
  monitors {
    uuid id PK
    uuid owner_id FK
    string url
    int interval_seconds
    int failure_threshold
    int recovery_threshold
    bool on_status_page
    timestamp next_check_at
    int down_streak
  }
  checks {
    bigint id PK
    uuid monitor_id FK
    timestamp checked_at
    bool ok
    bool slow
    int status_code
    int response_ms
  }
  incidents {
    uuid id PK
    uuid monitor_id FK
    string kind
    timestamp started_at
    timestamp detected_at
    timestamp acknowledged_at
    timestamp resolved_at
  }
  incident_events {
    bigint id PK
    uuid incident_id FK
    string kind
    text text
  }
  emails {
    bigint id PK
    uuid user_id FK
    int attempts
    timestamp next_attempt_at
    timestamp sent_at
  }
```

| Index | Why |
|---|---|
| `monitors(next_check_at) WHERE enabled` | The worker asks what is due twice a second |
| `checks(monitor_id, checked_at)` | Every chart reads one monitor and a time range |
| `incidents(monitor_id) UNIQUE WHERE resolved_at IS NULL` | The database itself forbids two active incidents |
| `emails(next_attempt_at) WHERE sent_at IS NULL` | Sent email does not slow the queue |

Checks are kept for 90 days. One monitor at 30 seconds makes about 260,000 rows in that time.

## Decisions

| Choice | Instead of | Why | Price |
|---|---|---|---|
| PostgreSQL as the queue | Redis and Celery | One system less to run, and a check and its incident share a transaction | Not for many thousands of checks a second |
| A separate worker | A thread in the API | Slow pages cannot delay checks | One more process |
| asyncio for checks | Threads | Checks mostly wait, so one process handles many | Database calls must run in threads |
| Email outbox | Sending at once | No lost alerts when the mail server is down | In rare crashes an email may arrive twice |
| Chat messages in the email outbox, with a channel column | A second table | Same retries, same transaction | The table name is narrower than its job |
| A list of allowed chat hosts | The checks for public addresses | We know who should be called, so the rule can be stricter | Other chat tools need a code change |
| A separate format for the public page | Hiding fields of the private one | A new private field cannot appear by accident | Some repeated code |
| Public history kept for one minute | Calculating it for every visit | Many visitors cost one query | A day bar may be a minute old. The state never is |
| Polling every 5 seconds | WebSockets | Simple, and survives reconnects | Up to 5 seconds of delay |
| Statistics in SQL | In Python | Only results leave the database | Long windows get slower as data grows |

# PulseOps

API monitoring and incident management. PulseOps calls your services on a schedule, notices when one
fails or slows down, emails you, and records the outage from its first failed check to its recovery.

![Services](docs/screenshots/services.png)

[One service](docs/screenshots/service.png) · [An incident](docs/screenshots/incident.png) ·
[Incident list](docs/screenshots/incidents.png) · [Phone, dark](docs/screenshots/phone-dark.png)

*The services in these pictures have simulated history. The outage on Payments is a real one, made by
breaking the demo service.*

## What it does

- **Health checks** every 30 seconds to one hour: status code, response time, expected text, certificate
- **Incidents** open after several bad checks in a row and close by themselves after recovery
- **Handling**: mark an incident as being handled, add notes, see the full timeline
- **Email** when a service fails, slows down or recovers, with retries if the mail server is down
- **Analytics** for 24 hours to 90 days: uptime, median and 95th percentile, time down, time to recover
- **CSV report** of incidents with start and recovery times
- **Accounts** with confirmed email addresses and fully separated data

## Try it

Needs Docker. In GitHub Codespaces it is already installed.

```bash
cp .env.example .env        # fill POSTGRES_PASSWORD and JWT_SECRET
docker compose up --build -d
scripts/smoke_test.sh
```

| Address | What |
|---|---|
| http://localhost:5173 | PulseOps |
| http://localhost:8025 | Inbox that catches all email, so nothing leaves your machine |
| http://localhost:8000/docs | API documentation |

Create an account, open the confirmation email in the inbox, and add the service
`http://demo:9000/shop`, checked every 5 seconds. Then break it:

```bash
curl -X POST localhost:9000/shop/down     # wait for the incident and the email
curl -X POST localhost:9000/shop/up       # watch it recover
```

To fill the charts with simulated history: `docker compose exec api python -m app.demo you@example.com`

## How it works

```mermaid
flowchart LR
  B[Browser: React] -->|REST| A[API: FastAPI]
  A --> DB[(PostgreSQL)]
  W[Worker] -->|takes due monitors| DB
  W -->|HTTP checks| S[Your services]
  W -->|sends waiting email| M[Mail server]
```

Design decisions, the database schema and the incident rules: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
· Deployment on Alibaba Cloud ECS: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

**Stack:** React, TypeScript, Tailwind CSS · Python, FastAPI, SQLAlchemy, Alembic, asyncio, httpx ·
PostgreSQL · Docker, Caddy, GitHub Actions · Pytest, Playwright

## Measured

One worker checked 1,000 monitors every 30 seconds for 75 seconds. No check was missed or failed, and
the longest gap between two checks of the same monitor was 30.4 seconds. This was on a development
machine with a local target that answers after 100 ms. Slow targets and small servers lower the limit.

## Test

```bash
cd backend && pip install -r requirements-dev.txt && pytest    # wipes TEST_DATABASE_URL
cd frontend && npm ci && npx playwright install chromium && npm run e2e    # needs docker compose up
```

The browser test creates an account, confirms it through the inbox, breaks a service, waits for the
alert, handles the incident, repairs the service and checks the recovery email.

## Security

- **SSRF.** Users choose the addresses, so the checker refuses every private address, including cloud
  metadata services, connects to exactly the address it checked, and never follows redirects.
- Passwords use Argon2id. Sessions use short access tokens in memory and rotating `httpOnly` cookies.
- Every query is filtered by owner. Another user's data answers 404.
- Alerts only go to confirmed addresses, so nobody can sign up a stranger.
- CSV cells that look like formulas are neutralised.

## Known limitations

- Checks run from one place. A network problem there looks like an outage of the service.
- PulseOps cannot report its own failure. Watch it from outside, see the deployment guide.
- If the worker stops, there is a gap in the data. The app shows a warning, and gaps are not counted as
  downtime.
- Uptime is the share of successful checks, so very short outages between two checks are not seen.
- Checks use GET or HEAD without custom headers, so services that need a login cannot be monitored.
- Accounts are personal. There are no teams, and no password reset by email yet.
- Sign-in limits are kept in memory, so run one API process.

Status and test results: [PROJECT_STATUS.md](PROJECT_STATUS.md)

# Project status

Last updated: 2027-01-02

| Part | State |
|---|---|
| Health checks, incident detection, analytics, incident handling, email, dashboard, accounts | Done |
| Recovery threshold per service, Slack and Discord alerts, public status page | Done |
| Docker for development and production, CI, image publishing | Done |
| Deployment job | Written, not run |
| Running on Alibaba Cloud, live demo | **Not done**, needs an account: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |

## Verified (2027-01-02, Python 3.13, Node 22, PostgreSQL 16)

| Check | Result |
|---|---|
| `pytest` with a real database, web server and mail server | 87 passed |
| Playwright: a real outage from alert to recovery, chat and public page, phone layout | 3 passed |
| 1,000 monitors every 30 seconds, one worker | none missed, longest gap 30.4 s |
| Caddy 2.10 with HTTPS and the security headers | works, no blocked content |
| GitHub Actions: Docker build, tests and image publishing, for version 1 | passed |
| `ruff`, TypeScript, `alembic check`, `pip-audit`, `npm audit` | clean |

## Not verified

- The deployment job has not run.
- Real Slack and Discord channels. The tests use a local server that answers like them.
- Real email providers, Safari, Firefox, screen readers.

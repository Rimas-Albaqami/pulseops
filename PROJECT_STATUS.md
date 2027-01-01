# Project status

Last updated: 2027-01-01

| Part | State |
|---|---|
| Health checks, incident detection, analytics, incident handling, email, dashboard, accounts | Done |
| Docker for development and production, CI, image publishing, deployment job | Written, see below |
| Running on Alibaba Cloud, live demo | **Not done**, needs an account: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |

## Verified (2027-01-01, Python 3.13, Node 22, PostgreSQL 16)

| Check | Result |
|---|---|
| `pytest` with a real database, web server and mail server | 62 passed |
| Playwright: a real outage from alert to recovery, and phone layout | 2 passed |
| 1,000 monitors every 30 seconds, one worker | none missed, longest gap 30.4 s |
| Caddy 2.10 with HTTPS and the security headers | works, no blocked content |
| `ruff`, TypeScript, `alembic check`, `pip-audit`, `npm audit` | clean |

## Not verified

- The Docker images were not built here. CI builds and tests the development and production setups.
- The image publishing and deployment jobs have not run.
- Real email providers, Safari, Firefox, screen readers.

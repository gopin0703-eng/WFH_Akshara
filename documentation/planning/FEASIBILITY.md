# Technical feasibility — FastAPI revision
FastAPI is proposed for typed REST contracts and Python analytics; Node/NestJS offers shared TypeScript and Spring Boot offers mature Java enterprise tooling. None guarantees scalability. PostgreSQL provides relational constraints and transactional reconciliation. Electron offers cross-platform UI but native collection differs by OS.

| Capability | Feasibility / dependency | Initial approach |
|---|---|---|
| Auth, schedules, tasks, corrections | High, policy needed | FastAPI + SQLAlchemy + Alembic |
| Session and break tracking | High, time-zone rules needed | Explicit user controls |
| Aggregate keyboard/mouse, idle | Conditional on OS permissions and approval | Synthetic events only |
| App name/duration | Conditional on OS permissions | Synthetic approved app intervals |
| Website categories | Conditional on approved browser integration | Mock categories, no private URLs |
| Screenshots | Separate approval, sensitive data risk | Disabled |
| Webcam signals | Separate approval, accuracy/privacy risk | Disabled |
| Workbook/ERP/Caller ID/Sale Point/portal/sprint | Unknown API access | Mock adapters, documented contracts |
| Calls/email/meetings/WhatsApp Business | Authorised metadata APIs only | Mock events; no private content |
| Time reconciliation and scoring | High, policy and evidence needed | Deterministic interval engine |
| AI observations | Conditional on approved provider and validation | Deterministic fallback |
| PDF/Excel scheduling | High | ReportLab/OpenPyXL, durable jobs later |
| Windows/macOS packaging | Conditional on OS test devices/signing | Electron shell only |

1,000 staff × 480 one-minute events = 480,000 events/day, about 16.7/s during eight hours before bursts. Propose load tests at 100 events/s and 200 concurrent dashboard users, p95 ordinary reads <=500 ms, dashboard <=3 s; targets are provisional. Use indexes, batches, connection pooling and retention before adding Redis/Celery. Cost and staffing require owner budget and vendor quotes. Privacy/legal review is a deployment dependency, not a compliance claim.

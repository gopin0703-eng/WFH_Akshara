# Logical data and API design (proposed)
```mermaid
erDiagram
 DEPARTMENT ||--o{ EMPLOYEE : contains
 EMPLOYEE ||--o{ WORK_SESSION : starts
 WORK_SESSION ||--o{ BREAK : contains
 EMPLOYEE ||--o{ BUSINESS_EVENT : contributes
 PROJECT ||--o{ SPRINT : contains
 SPRINT ||--o{ TASK : contains
 EMPLOYEE ||--o{ TASK : assigned
 EMPLOYEE ||--o{ CALCULATION : receives
 CALCULATION ||--o{ INTERVAL : contains
 INTERVAL ||--o{ INTERVAL_EVIDENCE : references
 EMPLOYEE ||--o{ CORRECTION : submits
 CALCULATION ||--o{ REPORT : generates
```

Logical tables: users, roles, user_roles, employees, departments, manager_assignments, work_schedules, devices, monitoring_policies, work_sessions, breaks, activity_events, application_usage, business_events, communication_events, projects, sprints, tasks, subtasks, task_reviews, calculation_versions, productivity_intervals, interval_evidence, scoring_rules, productivity_scores, corrections, manager_reviews, report_versions, notifications, audit_logs. UUID primary keys proposed; foreign keys enforce ownership; timestamps timestamptz UTC; duration integer seconds; scores numeric; source + external_id unique; version numbers immutable; indexes employee/time and team/date. Detailed column constraints and migrations are Phase 2 design work, not implemented.

| Proposed endpoint | Method | Scope |
|---|---|---|
| /api/v1/auth/login, /refresh | POST | Auth flow |
| /api/v1/employees/me | GET | Self |
| /api/v1/employees | GET/POST | Authorised admin/team |
| /api/v1/sessions/start, /end | POST | Self |
| /api/v1/breaks/start, /end | POST | Self |
| /api/v1/events | POST | Authorised synthetic device/adapter |
| /api/v1/tasks | GET/POST | Assigned scope |
| /api/v1/tasks/{id}/review | POST | Assigned manager |
| /api/v1/productivity/me/daily | GET | Self |
| /api/v1/corrections | POST | Self |
| /api/v1/corrections/{id}/review | POST | Assigned manager |
| /api/v1/management/dashboard | GET | Authorised scope |
| /api/v1/reports/{id} | GET | Authorised download |
| /api/v1/admin/policies | GET/PUT | Admin |

Use Pydantic validation, pagination, stable error codes, idempotency keys and correlation IDs. Integration contract draft: source, external_id, employee reference, event type, occurred_at, optional supported start/end, provenance and validation status. No actual company endpoints assumed. Only /health is implemented in the scaffold.

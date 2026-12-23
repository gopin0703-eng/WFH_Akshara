# Proposed architecture — ADR-001 (pending)
Modular monolith with separately runnable durable reporting worker when justified. React and Electron use authenticated HTTPS APIs; only backend accesses PostgreSQL. No direct desktop database access.

```mermaid
flowchart TD
  E[Employee / Manager / Management / Admin web] --> P[HTTPS reverse proxy]
  D[Electron explicit session controls] --> P
  P --> A[FastAPI modular backend]
  A --> B[(PostgreSQL)]
  A --> I[Approved integration adapters]
  A --> W[Report worker]
  W --> S[Restricted report storage]
  A --> L[Approved AI interface / deterministic fallback]
```

## Data flow
Authenticate → resource authorisation → validate session or synthetic event → deduplicate → persist source event → reconcile approved evidence intervals → version calculation → employee review → manager correction decision → recalculate → report version. Integration failure is unavailable, not zero activity. AI receives only authorised minimised metrics and cannot change calculated values.

## Accounting proposal
Use half-open UTC intervals, clip to approved schedule, split at every boundary. Proposed precedence: approved break, verified evidence, explicitly supported idle, otherwise unverified. Conflicts require review; preserve source references. Application/task/client/indirect are separate evidence tags, not additive totals. A point event alone cannot establish duration. Approved corrections create a new calculation version. Example 390 verified +45 unverified +15 idle +30 break =480 minutes; verified/scheduled =81.25%; schedule compliance separately defined. No automatic penalties. Owner must approve precedence and denominator.

## Security
Employee own records; manager assigned team; management authorised aggregate/detail; admin configuration without automatic sensitive access. Backend object-level checks on every request. Short-lived access tokens, rotated refresh tokens, Argon2id, secure storage, TLS, restricted CORS, audit, retention and secure deletion. Electron context isolation, sandbox and no renderer Node access. No real monitoring until separate review. Never collect typed content, passwords, clipboard or private messages. No covert audio, identity or emotion inference. No external AI data transfer without approval.

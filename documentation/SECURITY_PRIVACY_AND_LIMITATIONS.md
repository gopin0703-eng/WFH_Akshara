# Security, Privacy, Indian Legal Considerations & Known Limitations

## 1. Privacy-by-Design Controls
- **Authorized Session Boundaries**: Activity collection only runs while an employee has an explicitly started work session and stops at scheduled shift completion.
- **Data Minimization**: Collects only aggregate interaction counts, OS idle seconds (`powerMonitor`), and approved app/domain categories. Never captures keystrokes, passwords, clipboard contents, private messages, or covert audio/video.
- **Non-Punitive Design**: Unverified time is never treated as misconduct, and scores are decision-support indicators only—no automatic salary, leave, or disciplinary deductions.

## 2. Applicable Indian Privacy & Employment Considerations (Requires Legal Review)
Before production deployment, Akshara Enterprises' legal counsel should review:
- **Digital Personal Data Protection Act, 2023 (DPDPA)**: Notice, explicit purpose limitation, consent management for optional signals, data retention limits, and erasure workflows.
- **Information Technology Act, 2000 & Reasonable Security Practices**: Encryption in transit (TLS/HTTPS) and at rest, access controls, and audit trails.
- **Indian Labour & Employment Laws**: Working-hour boundaries, overtime rules, break entitlements, and fair review/appeal procedures.
- *Disclaimer*: This documentation does not constitute legal advice or certify statutory compliance.

## 3. Known Limitations (Sandbox Demonstration)
1. **Simulated Integrations**: All 9 business portals use simulated PostgreSQL records; real Akshara APIs require endpoint credentials and contract testing.
2. **Optional Webcam & Screenshots**: Disabled by default (`webcam_monitoring_enabled=false`, `screenshot_capture_enabled=false`); only configuration/consent workflows are demonstrated.
3. **LLM Summarization**: Uses deterministic grounded observations by default; optional LLM summarization activates only when `LLM_API_KEY` is configured.
4. **Scale Testing**: Designed for 1,000+ employees with indexed PostgreSQL queries, but formal load/pilot testing has not yet been executed.

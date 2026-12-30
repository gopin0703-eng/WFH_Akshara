# Activity Authenticity Detection — Hardware Testing & Privacy Guide

## 1. Purpose & Privacy Safeguards (DPDP Act Alignment)
- **Data Minimization**: Collects only 60-second aggregate interaction counts (`mouse_move_count`, `mouse_click_count`, `scroll_count`, `keyboard_count`, `window_switch_count`), held-input durations, and derived anomaly flags.
- **Prohibited Collection**: Never captures typed keys, passwords, clipboard contents, screenshots, webcam video, window titles, or raw mouse trajectories.
- **Non-Punitive Design**: Missed presence checks are recorded as `UNVERIFIED` (never misconduct). Anomalies never deduct salary or alter attendance check-in/check-out times.
- **Feature Flag**: Controlled by `ACTIVITY_AUTHENTICITY_ENABLED` (default `false`) and Admin-only `SystemSetting` (`activity_authenticity_config`).

## 2. Manual Hardware Testing Matrix (Requires Physical Execution)
Automated unit/integration tests validate all rule logic, RBAC, and API contracts with mocked/synthetic payloads. Physical hardware behavior must be verified manually across laptop models:

| Scenario | Hardware / Driver Targets | Expected Behavior |
|---|---|---|
| Paper wedged into touchpad | Dell Precision Touchpad, Lenovo Synaptics, HP ELAN | Held pointer >= 90s flagged `STUCK_TOUCH` (`SUSPICIOUS`); timer stops resetting |
| Clip holding touchpad button | External USB mouse & laptop physical clickpad | Continuous press without release >= 90s flagged `STUCK_TOUCH` |
| Held keyboard key | Built-in laptop keyboard & USB keyboard | Repeated key-hold >= 90s flagged `HELD_KEY` without logging key character |
| Physical mouse jiggler | Mechanical rotating turntable / USB jiggler | Repetitive oscillation / repeated buckets flagged `REPETITIVE_MOVEMENT` |
| Software auto-clicker | Fixed-interval click utility | Regular inter-click variance flagged `REGULAR_INPUT_INTERVALS` |
| Reading / Training Video | Long PDF / video playback without input | Stationary >= 180s -> `IDLE` or `UNVERIFIED`; `Reading` / `Training Video` deferral clears prompt |
| Accessibility Devices | Switch control, voice dictation, eye-tracker | Low variety or single-channel input supported via `Accessibility` deferral & review |
| Screen Lock / Sleep | `Win + L` / lid close | `powerMonitor` lock/suspend safely resets held-input state (no false stuck-touch) |
| Offline Network Drop | Wi-Fi disconnect during active session | Electron `OfflineEventQueue` buffers 60s summaries and flushes on reconnect |

## 3. Metrics to Measure During Pilot
1. **False Positive Rate**: % of legitimate reading/call/accessibility windows flagged `SUSPICIOUS`.
2. **False Negative Rate**: % of physical stuck-touch/jiggler tests not flagged within 2 consecutive 60s windows.
3. **Detection Latency**: Time from anomaly start to `SUSPICIOUS` classification (target <= 120s).
4. **Resource Overhead**: Electron main-process CPU (< 1% avg) and RAM (< 15 MB delta) during 1s cursor polling.

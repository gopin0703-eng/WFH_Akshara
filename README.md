# Akshara Work Intelligence — WFH Productivity Monitoring & Contribution Management System

Transparent, evidence-based remote workforce productivity platform for **Akshara Enterprises**.

## Quick Start (Windows)
1. **Prerequisites**: Docker Desktop, Python 3.12+, Node.js LTS (or v22/v26).
2. **Setup** (first time):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
   ```
3. **Start Full Stack (PostgreSQL 16 + FastAPI + React Web)**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
   ```
4. **Launch Electron Desktop Agent**:
   ```powershell
   cd desktop-agent
   $env:ELECTRON_RUN_AS_NODE = ""
   npm.cmd start
   ```
5. **Run All Automated Tests**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
   ```
6. **Stop Services (Preserves Database Volumes)**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
   ```

## Application URLs
- **Frontend**: http://127.0.0.1:5174
- **Backend API**: http://localhost:8001/api/v1
- **Swagger UI**: http://localhost:8001/docs
- **Health / Readiness**: http://localhost:8001/health | http://localhost:8001/ready

## Demo Credentials (Local Demonstration Only)
Password for all demo accounts: `DemoOnly!2026`
- **Employee**: `employee@akshara.example`
- **Manager**: `manager@akshara.example`
- **Management**: `management@akshara.example`
- **Admin**: `admin@akshara.example`

## Privacy & Simulation Notice
- All business portals (`Akshara ERP`, `Workbook`, `Caller ID`, `Sale Point`, `Employee Portal`, `Sprint Board`, `HRMS`, `ATS`, `Communication`) are **simulated** company integrations stored in PostgreSQL.
- Optional webcam attention signals and screenshot capture are **disabled by default** and require separate employee notice, authorization, and legal/privacy review prior to any production use.
- The Electron desktop agent collects only aggregate active/idle durations via OS `powerMonitor` during explicitly started work sessions and never captures keystrokes, passwords, clipboard contents, or covert audio/video.

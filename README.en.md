<p align="center">
  <img src="desktop/renderer/assets/annie/annie-mascot.png" alt="" width="120">
</p>

<h1 align="center">ANNIE · 安妮</h1>

<p align="center"><i>Resume your project across sessions — every update keeps its source.</i></p>

<p align="center">
  <img src="https://img.shields.io/badge/source-0.2.2-brightgreen" alt="source 0.2.2">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-orange" alt="license MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="python 3.11+">
  <img src="https://img.shields.io/badge/electron-33-9cf" alt="electron 33">
  <img src="https://img.shields.io/badge/platform-Windows-lightgrey" alt="platform Windows">
</p>

<p align="center"><a href="README.md">中文</a> · <a href="CHANGELOG.md">Changelog</a> · <a href="https://github.com/liutianyu12345/annie">Repository</a></p>

---

**ANNIE** is a local-first personal project agent for Windows. An Electron shell talks to a loopback-only FastAPI + LangGraph backend; sessions, versioned long-term memory and weekly-report artifacts live in local SQLite and local export folders. No cloud account required. Model inference uses your own OpenAI-compatible endpoint; when the model is unavailable, projects, memories and existing reports remain fully usable.

ANNIE extracts structured updates only from what you **explicitly state** (tasks, changes, decisions, report preferences), keeps evidence quotes, asks a concrete clarification question when ambiguous (saving independently confirmable updates first), and versions every change with traceable sources. Replays reuse receipts by `request_id`; stale edits return a conflict with the latest value. Weekly reports load a Skill, delegate note/Git evidence gathering to an evidence agent, validate citations and export Markdown atomically. API keys are read only by the local backend — never by the renderer, prompts, logs or reports.

## Quick start

```powershell
git clone https://github.com/liutianyu12345/annie.git
cd annie
G:\anaconda3\python.exe -m pip install -r requirements.txt   # skip if deps present
Copy-Item .env.example .env                                  # fill BASE_URL / API_KEY / MODEL
.\start-desktop.ps1                                          # launches backend + desktop
```

Or configure the model in-app: Model status → Configure service (saved via main-process IPC to `.env`, masked afterwards, backend auto-restarts).

## Highlights

- Versioned memory (tasks / focus / decisions / report preferences) with sources, history, edit conflicts and archiving.
- Clarification cards with candidate options; replies link back to the original question.
- Weekly-report Skill + evidence agent (`read_notes`, `read_git_log`), citation validation, SSE progress, idempotent runs.
- Electron desktop branded 安妮 ANNIE, light/dark themes following Windows, state preserved across theme switches.
- Tests: 55 pytest cases, 23 evaluation scenarios, 8-step GUI regression, layout/theme/contrast/window checks.

## License

[MIT](LICENSE) · Copyright (c) 2026 liutianyu12345

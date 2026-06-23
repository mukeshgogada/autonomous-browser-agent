# Autonomous Browser Agent

A production-ready browser automation dashboard built with Python, Streamlit, Playwright, SQLite, and OpenAI or Gemini APIs.

The app accepts a natural language task, asks an LLM to choose browser actions, executes those actions in Chromium with Playwright, stores every prompt/action/screenshot/result in SQLite, and lets you export execution artifacts.

## Features

- Modern dark Streamlit dashboard
- Natural language task input
- Real-time reasoning and action stream
- Chromium automation with Playwright
- Click, fill, press, wait, navigate, text extraction, and table extraction
- Screenshots after each major step
- OpenAI GPT-4o or Gemini provider selection through environment variables
- SQLite memory for prompts, actions, screenshots, logs, timestamps, and results
- Previous execution browser
- CSV action export
- Markdown execution report download
- Retry handling for LLM calls
- Session persistence through SQLite and saved screenshots

## Project Structure

```text
autonomous-browser-agent/
├── app.py
├── agent.py
├── browser_controller.py
├── memory.py
├── database.py
├── config.py
├── requirements.txt
├── .env.example
├── data/
│   └── agent.db
├── screenshots/
├── exports/
└── README.md
```

`agent.db` is created automatically on first run. On Windows projects stored in OneDrive, the app uses `%LOCALAPPDATA%\AutonomousBrowserAgent\agent.db` by default to avoid SQLite lock and disk I/O errors from synced folders.

## Module Guide

- `app.py` renders the Streamlit dashboard, live execution feed, history viewer, screenshots, logs, and downloads.
- `agent.py` coordinates the LLM loop, converts page state into actions, runs retries, and writes execution records.
- `browser_controller.py` wraps Playwright Chromium actions and page extraction utilities.
- `memory.py` stores execution data in SQLite and creates CSV/Markdown exports.
- `database.py` owns the SQLite schema and connection setup.
- `config.py` loads environment settings and creates required folders.

## Database Schema

The database is initialized from `database.py`.

```sql
executions(id, task, provider, model, status, result, error, created_at, updated_at)
prompts(id, execution_id, role, content, created_at)
actions(id, execution_id, step_number, thought, action_type, action_payload, observation, screenshot_path, created_at)
logs(id, execution_id, level, message, created_at)
```

Foreign keys link prompts, actions, and logs to an execution. SQLite WAL mode is enabled for better local app behavior.

## Setup on Windows with VS Code

1. Open this folder in VS Code.

2. Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

3. Install Python dependencies:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

4. Install Chromium for Playwright:

```powershell
playwright install chromium
```

5. Create your environment file:

```powershell
copy .env.example .env
```

6. Edit `.env` and set one provider.

For OpenAI:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o
```

For Gemini:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-1.5-pro
```

7. Run the app:

```powershell
streamlit run app.py
```

8. Open the local URL printed by Streamlit, usually:

```text
http://localhost:8501
```

## Example Tasks

- Search for AI internships and save results with company names, links, and locations.
- Find SAP ABAP jobs and generate a short report.
- Compare laptop prices from multiple websites.
- Collect company information from public websites.

## Screenshots

Runtime screenshots are written to `screenshots/` using this naming format:

```text
execution_<id>_step_<number>.png
```

They appear in the live dashboard and in previous execution details. Run a sample task once to generate your first local screenshot set.

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `openai` | `openai` or `gemini` |
| `OPENAI_API_KEY` | empty | Required for OpenAI |
| `OPENAI_MODEL` | `gpt-4o` | OpenAI model name |
| `GEMINI_API_KEY` | empty | Required for Gemini |
| `GEMINI_MODEL` | `gemini-1.5-pro` | Gemini model name |
| `BROWSER_HEADLESS` | `false` | Set `true` to hide Chromium |
| `BROWSER_TIMEOUT_MS` | `30000` | Playwright timeout |
| `MAX_AGENT_STEPS` | `12` | Maximum autonomous steps per task |
| `RETRY_ATTEMPTS` | `2` | Additional LLM retry attempts |
| `DATABASE_PATH` | auto | Optional SQLite path override |

## Notes for Production Use

- Keep API keys in `.env`; do not commit them.
- Keep SQLite databases outside OneDrive or other synced folders for reliable writes.
- Start with `BROWSER_HEADLESS=false` while testing so you can watch actions.
- Public websites change frequently. Prefer tasks that do not require login, CAPTCHA, payments, or private data.
- Review generated reports before using them for business decisions.
- For long-running collection tasks, increase `MAX_AGENT_STEPS` cautiously.

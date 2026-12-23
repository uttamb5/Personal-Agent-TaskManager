# Uttam's Personal Agent

Local, isolated personal AI agent built from [Uttam-Agent-ABOUT.md](Uttam-Agent-ABOUT.md).

## Quick Start (100% Docker — No Local Python Required)

1. **Create `.env` from template**
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in `ANTHROPIC_API_KEY`, `GOOGLE_TASKS_SHEET_ID`, and (later) Telegram/Slack values.

2. **Build the Docker image** (includes Python 3.12 and all dependencies)
   ```powershell
   docker build -t uttam-personal-agent:dev .
   ```

3. **Run unit tests inside Docker** (no API keys or Google tokens required)
   ```powershell
   docker run --rm -v "${PWD}\tests:/app/tests:ro" uttam-personal-agent:dev python -m pytest -v -p no:cacheprovider
   ```

4. **One-time Google OAuth setup via Docker**
   - Put `credentials.json` inside `data\credentials.json`.
   - Run:
     ```powershell
     docker run --rm -it -p 127.0.0.1:8080:8080 -v "${PWD}\data:/app/data" uttam-personal-agent:dev python auth.py --docker --test-gmail
     ```
   - Open the printed URL in your browser, approve access, and `data\token.json` will be saved automatically. It then lists 5 recent email subjects.

5. **Run the agent in the terminal (isolated in Docker)**
   ```powershell
   docker compose run --rm agent
   ```

## Adding a New Tool

Create one new file in `tools/` exposing `SCHEMA`, `WRITES`, and `run(...)` (or a `TOOLS` list for multiple tools in one module). `tools/__init__.py` discovers it automatically.

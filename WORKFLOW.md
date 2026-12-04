# 🐙 bob_squad — End-to-End Workflow

This project is a **GitHub Issue → IBM Bob AI → Automated IT Troubleshooting** pipeline. When an engineer files a GitHub Issue describing an IT infrastructure problem, the system automatically analyzes it using IBM Bob Shell and posts a structured expert response back as a comment — with zero human intervention.

---

## Architecture Overview

```mermaid
flowchart TD
    A["👷 Engineer\nCreates GitHub Issue"] -->|HTTP POST webhook| B["FastAPI Webhook Server\nwebhook_server.py :8000"]
    B -->|ngrok tunnel\npublic HTTPS URL| A
    B --> C{Event Type?}
    C -->|issues: opened| D["_handle_issue_opened()"]
    C -->|issue_comment: created| E["_handle_issue_comment()"]
    C -->|anything else| F["Ignored ✗"]

    D --> G["extract_and_download_images()\nDownload embedded screenshots"]
    E --> G2["Build follow-up prompt"]
    G --> H["run_bob_agent()\nbob_wrapper.py"]
    G2 --> H

    H --> I["IBM Bob CLI\nbob run --mode it-troubleshooter\n--format json --disable-mcp"]
    I --> J[".bob/custom_modes.yaml\nit-troubleshooter persona"]
    I --> K["Bob's LLM response\nlast_message JSON"]

    K --> L["search_similar_issues()\nGitHub Search API\nclosed issues with similar title"]
    L --> M["build_references_section()\nAppend similar issues to reply"]
    M --> N["post_github_comment()\nPost reply on GitHub Issue"]
    M --> O["log_event_for_ui()\nWrite to github_events.json"]

    O --> P["Streamlit UI\napp.py :8501"]
    P --> Q["👨‍💻 Dashboard View\nIssue + Bob Response side-by-side"]
```

---

## Component Breakdown

| File | Role |
|---|---|
| `start.bat` | Launcher — opens 3 terminal windows: webhook server, ngrok tunnel, Streamlit UI |
| `webhook_server.py` | FastAPI server — receives GitHub webhooks, orchestrates the full pipeline |
| `bob_wrapper.py` | IBM Bob CLI wrapper — builds and runs `bob run ...` as a subprocess, parses JSON output |
| `app.py` | Streamlit dashboard — reads `github_events.json` and renders each issue + Bob's response |
| `.bob/custom_modes.yaml` | Defines the `it-troubleshooter` Bob mode with structured IT response format |
| `github_events.json` | Rolling log (last 20 events) — shared state between webhook server and UI |

---

## Step-by-Step Flow

### 1. 🚀 Startup (`start.bat`)

Three processes start in parallel windows:

- **Uvicorn** runs `webhook_server.py` on port `8000`
- **ngrok** exposes port `8000` as a public `https://*.ngrok-free.app` URL (registered in GitHub repo settings as the webhook target)
- **Streamlit** runs `app.py` on port `8501` for the live dashboard

At startup, the webhook server resolves the **bot's own GitHub login** via `/api/v1/user` to prevent infinite reply loops.

---

### 2. 📨 GitHub Webhook Received (`webhook_server.py`)

GitHub sends a `POST /webhook/github` for two event types:

- **`issues` → `opened`** — a new issue was created → `_handle_issue_opened()`
- **`issue_comment` → `created`** — a user replied to an issue → `_handle_issue_comment()`
- Any bot's own comment is detected by `sender.login == _BOT_LOGIN` and silently ignored (loop prevention)

---

### 3. 🖼️ Screenshot Extraction (`webhook_server.py`)

`extract_and_download_images()` scans the issue body for embedded GitHub image markdown (`![...](https://...)`) and downloads each image locally into a temp directory, so paths can be referenced in the Bob prompt.

---

### 4. 🤖 IBM Bob Invocation (`bob_wrapper.py`)

`run_bob_agent()` shells out to the IBM Bob CLI:

```bash
bob run \
  --format json \
  --mode it-troubleshooter \
  --workspace <SCREENSHOTS_DIR> \
  --max-turns 5 \
  --disable-mcp \
  --disable-tool-groups read,edit,execute,mcp \
  --trust --accept-license \
  "<GitHub Issue prompt>"
```

Key flags:

| Flag | Purpose |
|---|---|
| `--mode it-troubleshooter` | Activates the custom persona from `.bob/custom_modes.yaml` |
| `--disable-mcp --disable-tool-groups read,edit,execute,mcp` | Bob is **knowledge-only** — no file/code access, pure LLM reasoning |
| `--format json` | Parses `last_message` from structured JSON output |
| `--resume <task_id>` | Optional conversation continuity for follow-up comments |

---

### 5. 🧠 IT Troubleshooter Mode (`.bob/custom_modes.yaml`)

The `it-troubleshooter` Bob mode instructs the AI to respond as a **senior on-call infrastructure engineer** with this mandatory structure:

1. **Likely Root Causes** — ranked by probability
2. **Immediate Diagnostic Steps** — exact CLI commands
3. **Resolution Steps** — per-cause fixes
4. **Preventive Measures** — recurrence prevention
5. **References** — real vendor KB/docs links (VMware, Microsoft, Red Hat, etc.)

---

### 6. 🔍 Similar Issue Search (`webhook_server.py`)

`search_similar_issues()` queries the GitHub Search API for **closed issues** in the same repo with similar title keywords. The top 3 matches are appended to Bob's reply as a **"Similar Resolved Issues"** section — giving the reporter immediate historical context.

---

### 7. 💬 GitHub Comment Posted (`webhook_server.py`)

`post_github_comment()` uses the GitHub REST API to post Bob's full markdown response directly as a comment on the original issue.

---

### 8. 📊 Streamlit Dashboard Updated (`app.py`)

`log_event_for_ui()` writes the event (issue metadata + Bob's response + stats) to `github_events.json`, which `app.py` reads. The dashboard shows each issue in an expander with:

- **Left column:** issue number, GitHub link, description, screenshots
- **Right column:** Bob's full troubleshooting markdown response

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `BOB_API_KEY` | ✅ Yes | IBM Bob Shell API key — used by the Bob CLI |
| `GITHUB_TOKEN` | ✅ Yes | GitHub personal access token — used for posting comments, downloading images, searching issues |

Store both in a `.env` file at the project root (loaded automatically via `python-dotenv`).

---

## Real Usage Stats (from `github_events.json`)

Issues processed in production, showing Bob's performance per call:

| Issue | Topic | Duration | Cost |
|---|---|---|---|
| #17 | NSX certificates expired | ~22s | $0.0087 |
| #16 | Failed to remove ESXi host | ~21s | $0.0075 |
| #15 | ESXi host PSOD error | ~29s | $0.0083 |
| #14 | NSX errors (with screenshot) | ~26s | $0.0077 |
| #13 | ESXi host disconnected state | ~21s | $0.0074 |

---

## Dependencies

```
langchain
python-dotenv
streamlit
fastapi
uvicorn
requests
```

Install via:

```bash
pip install -r requirements.txt
```

IBM Bob CLI must also be installed globally:

```bash
npm install -g @ibm/bob
```

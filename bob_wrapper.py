from dotenv import load_dotenv
load_dotenv()

import json
import os
import shutil
import subprocess
import tempfile
from typing import Optional
from langchain_core.tools import tool

# Project root — contains .bob/custom_modes.yaml so Bob Shell can resolve
# the "it-troubleshooter" mode.
PROJECT_WORKSPACE = os.path.dirname(os.path.abspath(__file__))

# Separate temp dir used only for downloaded issue screenshots.
SCREENSHOTS_DIR = os.path.join(tempfile.gettempdir(), "bob_kb_workspace")
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

# Keep the old name as an alias so webhook_server.py import keeps working.
EMPTY_WORKSPACE = SCREENSHOTS_DIR

# On Windows, `bob` is installed as bob.cmd via npm.
# shutil.which resolves the full path including .cmd/.exe extensions so
# subprocess can launch it without relying on shell PATH expansion.
_BOB_EXE = shutil.which("bob")
if _BOB_EXE is None:
    raise EnvironmentError(
        "IBM Bob CLI not found on PATH. "
        "Install it with: npm install -g @ibm/bob"
    )

def run_bob_agent(
    prompt: str,
    workspace: str = PROJECT_WORKSPACE,
    mode: str = "it-troubleshooter",
    task_id: Optional[str] = None,
    team_id: Optional[str] = None,
    max_turns: int = 5,
) -> dict:
    """
    Executes IBM Bob Shell as a troubleshooting knowledge assistant and extracts clean text.
    """
    if not os.environ.get("BOB_API_KEY"):
        raise EnvironmentError("BOB_API_KEY environment variable is not set.")

    effective_prompt = prompt

    cmd = [
        _BOB_EXE,
        "run",
        "--format", "json",
        "--mode", mode,
        "--workspace", workspace,
        "--max-turns", str(max_turns),
        "--disable-mcp",
        "--disable-tool-groups", "read,edit,execute,mcp",
        "--trust",
        "--accept-license",
    ]

    if task_id:
        cmd.extend(["--resume", task_id])

    if team_id:
        cmd.extend(["--team-id", team_id])

    cmd.append(effective_prompt)

    process = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    stdout = process.stdout or ""
    stderr = process.stderr or ""

    if process.returncode != 0:
        return {
            "success": False,
            "response": f"Bob Shell Error (exit {process.returncode}):\n{stderr.strip()}",
            "task_id": task_id,
        }

    try:
        data = json.loads(stdout.strip())
        # Extract the exact fields from Bob Shell's result JSON
        output_text = data.get("last_message") or json.dumps(data, indent=2)
        stats = data.get("stats", {})
        new_task_id = stats.get("task_id") or task_id

        return {
            "success": data.get("status") == "success",
            "response": output_text,
            "task_id": new_task_id,
            "stats": stats,
        }
    except json.JSONDecodeError:
        return {
            "success": True,
            "response": stdout.strip(),
            "task_id": task_id,
        }


@tool
def invoke_bob_shell(query: str) -> str:
    """Ask the IBM Bob troubleshooting knowledge assistant an IT infrastructure question."""
    res = run_bob_agent(prompt=query)
    return res["response"]
import json
import os
import re
import time
import urllib.parse
import requests
from fastapi import FastAPI, Header, Request
from bob_wrapper import EMPTY_WORKSPACE, SCREENSHOTS_DIR, run_bob_agent

app = FastAPI(title="GitHub Issue -> Bob Shell Webhook")

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
EVENTS_LOG = "github_events.json"

# Resolve the bot's own GitHub login once at startup so we can ignore
# comments that the bot itself posted (prevents infinite reply loops).
_BOT_LOGIN: str = ""
if GITHUB_TOKEN:
    try:
        _resp = requests.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {GITHUB_TOKEN}",
                "Accept": "application/vnd.github+json",
            },
            timeout=10,
        )
        _BOT_LOGIN = _resp.json().get("login", "")
        if _BOT_LOGIN:
            print(f"[webhook] Bot login resolved: {_BOT_LOGIN!r}")
        else:
            print("[webhook] Warning: could not resolve bot login from GITHUB_TOKEN")
    except Exception as _e:
        print(f"[webhook] Warning: failed to resolve bot login: {_e}")


def extract_and_download_images(markdown_body: str, issue_number: int, download_dir: str = EMPTY_WORKSPACE) -> list[str]:
    """Finds image URLs in GitHub issue markdown and downloads them locally."""
    image_urls = re.findall(r"!\[.*?\]\((https?://[^\s)]+)\)", markdown_body or "")
    saved_paths = []
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}

    for idx, url in enumerate(image_urls):
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                img_path = os.path.join(download_dir, f"issue_{issue_number}_img_{idx}.png")
                with open(img_path, "wb") as f:
                    f.write(resp.content)
                saved_paths.append(img_path)
        except Exception as e:
            print(f"Failed to download screenshot {url}: {e}")

    return saved_paths


def post_github_comment(comments_url: str, body: str):
    """Posts Bob Shell's troubleshooting response back onto the GitHub Issue."""
    if not GITHUB_TOKEN:
        print("GITHUB_TOKEN not set; skipping GitHub comment reply.")
        return
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    requests.post(comments_url, headers=headers, json={"body": body}, timeout=15)


def search_similar_issues(repo_full_name: str, title: str, top_n: int = 3) -> list[dict]:
    """
    Searches the same GitHub repo for closed issues whose titles are similar
    to the current one.  Returns a list of {number, title, url} dicts.
    """
    if not GITHUB_TOKEN:
        return []

    # Build a keyword query from the first 6 words of the title
    keywords = " ".join(title.split()[:6])
    query = urllib.parse.quote(f"{keywords} repo:{repo_full_name} is:issue is:closed")
    url = f"https://api.github.com/search/issues?q={query}&sort=updated&per_page={top_n}"

    try:
        resp = requests.get(
            url,
            headers={
                "Authorization": f"Bearer {GITHUB_TOKEN}",
                "Accept": "application/vnd.github+json",
            },
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        items = resp.json().get("items", [])
        return [
            {"number": i["number"], "title": i["title"], "url": i["html_url"]}
            for i in items
        ]
    except Exception as e:
        print(f"[webhook] similar-issues search failed: {e}")
        return []


def build_references_section(similar_issues: list[dict]) -> str:
    """Renders a markdown section listing similar resolved issues."""
    if not similar_issues:
        return ""
    lines = ["\n\n---\n## Similar Resolved Issues"]
    for issue in similar_issues:
        lines.append(f"- [#{issue['number']} — {issue['title']}]({issue['url']})")
    return "\n".join(lines)


def log_event_for_ui(record: dict):
    """Saves processed issues so Streamlit can display live updates."""
    records = []
    if os.path.exists(EVENTS_LOG):
        with open(EVENTS_LOG, "r") as f:
            records = json.load(f)
    records.insert(0, record)
    with open(EVENTS_LOG, "w") as f:
        json.dump(records[:20], f, indent=2)


def _handle_issue_opened(payload: dict) -> dict:
    """Runs Bob on a newly opened issue and posts the response as a comment."""
    issue = payload["issue"]
    repo_full_name = payload.get("repository", {}).get("full_name", "")
    issue_number = issue["number"]
    title = issue.get("title", "")
    body = issue.get("body") or "No description provided."
    comments_url = issue["comments_url"]
    issue_url = issue["html_url"]

    screenshot_paths = extract_and_download_images(body, issue_number, SCREENSHOTS_DIR)

    prompt = (
        f"GitHub Issue #{issue_number}: {title}\n\n"
        f"Description:\n{body}\n"
    )
    if screenshot_paths:
        prompt += f"\nAttached Screenshots downloaded at: {', '.join(screenshot_paths)}\n"

    result = run_bob_agent(prompt=prompt, workspace=EMPTY_WORKSPACE)
    reply = result["response"]

    # Append similar resolved issues from the same repo
    similar = search_similar_issues(repo_full_name, title)
    reply += build_references_section(similar)

    post_github_comment(comments_url, reply)

    log_event_for_ui({
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "issue_number": issue_number,
        "title": title,
        "body": body,
        "screenshots": screenshot_paths,
        "issue_url": issue_url,
        "response": reply,
        "stats": result.get("stats", {}),
    })

    return {"status": "processed", "issue": issue_number}


def _handle_issue_comment(payload: dict) -> dict:
    """Runs Bob on a user reply to an issue, ignoring the bot's own comments."""
    sender_login = payload.get("sender", {}).get("login", "")

    # Ignore comments posted by the bot itself to prevent infinite loops.
    if _BOT_LOGIN and sender_login.lower() == _BOT_LOGIN.lower():
        return {"status": "ignored", "reason": "bot_own_comment"}

    action = payload.get("action")
    if action != "created":
        return {"status": "ignored", "action": action}

    issue = payload["issue"]
    comment = payload["comment"]
    repo_full_name = payload.get("repository", {}).get("full_name", "")
    issue_number = issue["number"]
    title = issue.get("title", "")
    comment_body = comment.get("body") or ""
    comments_url = issue["comments_url"]
    issue_url = issue["html_url"]

    prompt = (
        f"GitHub Issue #{issue_number}: {title}\n\n"
        f"User follow-up comment:\n{comment_body}\n"
    )

    result = run_bob_agent(prompt=prompt, workspace=EMPTY_WORKSPACE)
    reply = result["response"]

    # Append similar resolved issues for follow-up comments too
    similar = search_similar_issues(repo_full_name, title)
    reply += build_references_section(similar)

    post_github_comment(comments_url, reply)

    log_event_for_ui({
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "issue_number": issue_number,
        "title": title,
        "body": comment_body,
        "screenshots": [],
        "issue_url": issue_url,
        "response": reply,
        "stats": result.get("stats", {}),
    })

    return {"status": "processed", "issue": issue_number, "comment": comment["id"]}


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
):
    payload = await request.json()
    action = payload.get("action")

    if x_github_event == "issues" and action == "opened":
        return _handle_issue_opened(payload)

    if x_github_event == "issue_comment":
        return _handle_issue_comment(payload)

    return {"status": "ignored", "event": x_github_event, "action": action}

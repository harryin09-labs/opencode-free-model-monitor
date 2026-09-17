from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

SOURCE_URL = os.getenv(
    "OPENCODE_MODELS_URL",
    "https://opencode.ai/v2/docs/console/models/",
)
TZ_NAME = os.getenv("REPORT_TIMEZONE", "Asia/Kolkata")
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SNAPSHOT_FILE = DATA_DIR / "free_models.json"
HISTORY_FILE = DATA_DIR / "history.json"
GITHUB_REPO_NAME = "opencode-free-model-monitor"
GITHUB_REPO_URL = "https://github.com/harryin09-labs/opencode-free-model-monitor"
TELEGRAM_MAX_LENGTH = 3900
FOOTER = (
    "\n\n━━━━━━━━━━━━━━━━━━━━\n"
    f"Sent By:- Github-[{GITHUB_REPO_NAME}]({GITHUB_REPO_URL})"
)

@dataclass(frozen=True)
class Model:
    id: str
    name: str
    url: str


def now_local() -> datetime:
    return datetime.now(ZoneInfo(TZ_NAME))


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fetch_models() -> list[Model]:
    print(f"Fetching OpenCode models page: {SOURCE_URL}")
    response = requests.get(
        SOURCE_URL,
        headers={"User-Agent": "opencode-free-model-monitor/1.0"},
        timeout=60,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    free_models: dict[str, Model] = {}

    # Primary method: pricing table rows where Input and Output are both Free.
    for table in soup.find_all("table"):
        headers = [normalize(th.get_text(" ", strip=True)).lower() for th in table.find_all("th")]
        if not headers or "model" not in headers:
            continue
        rows = table.find_all("tr")
        for row in rows[1:]:
            cells = [normalize(td.get_text(" ", strip=True)) for td in row.find_all(["td", "th"])]
            if len(cells) < 3:
                continue
            # Expected pricing table shape: Model | Input | Output | ...
            if cells[1].lower() == "free" and cells[2].lower() == "free":
                name = cells[0]
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                # Prefer explicit model id from nearby docs table if found later.
                free_models[slug] = Model(id=slug, name=name, url=SOURCE_URL)

    # Secondary method: endpoint/model table gives stable IDs.
    name_to_id: dict[str, str] = {}
    for table in soup.find_all("table"):
        headers = [normalize(th.get_text(" ", strip=True)).lower() for th in table.find_all("th")]
        if "model" in headers and "model id" in headers:
            for row in table.find_all("tr")[1:]:
                cells = [normalize(td.get_text(" ", strip=True)) for td in row.find_all(["td", "th"])]
                if len(cells) >= 2 and cells[0] and cells[1]:
                    name_to_id[cells[0].lower()] = cells[1]

    corrected: dict[str, Model] = {}
    for model in free_models.values():
        stable_id = name_to_id.get(model.name.lower(), model.id)
        corrected[stable_id] = Model(id=stable_id, name=model.name, url=SOURCE_URL)

    # Tertiary fallback: parse the explicit "Free models" section if table parsing changes.
    if not corrected:
        heading = None
        for tag in soup.find_all(["h2", "h3", "h4"]):
            if normalize(tag.get_text(" ", strip=True)).lower() == "free models":
                heading = tag
                break
        if heading:
            node = heading.find_next_sibling()
            while node and getattr(node, "name", None) not in {"h2", "h3", "h4"}:
                if getattr(node, "name", None) in {"ul", "ol"}:
                    for li in node.find_all("li"):
                        name = normalize(li.get_text(" ", strip=True))
                        if name:
                            name = re.sub(r",\s*a stealth model$", "", name, flags=re.I)
                            stable_id = name_to_id.get(name.lower())
                            if not stable_id:
                                stable_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                            corrected[stable_id] = Model(id=stable_id, name=name, url=SOURCE_URL)
                node = node.find_next_sibling()

    if not corrected:
        raise RuntimeError("No OpenCode free models were detected. Snapshot was not overwritten.")

    models = sorted(corrected.values(), key=lambda m: m.id.lower())
    print(f"Total free models discovered: {len(models)}")
    for model in models:
        print(f"  - {model.id} | {model.name}")
    return models


def compare_models(previous: list[dict], current: list[Model]):
    old = {m["id"]: m for m in previous if isinstance(m, dict) and m.get("id")}
    new = {m.id: m for m in current}
    added = [new[mid] for mid in sorted(new.keys() - old.keys())]
    removed = [old[mid] for mid in sorted(old.keys() - new.keys())]
    changed = []
    for mid in sorted(new.keys() & old.keys()):
        old_name = normalize(old[mid].get("name", ""))
        if old_name != new[mid].name:
            changed.append({"id": mid, "before": old_name, "after": new[mid].name})
    return added, removed, changed


def format_model_list(models, limit=25):
    lines = []
    for item in models[:limit]:
        if isinstance(item, Model):
            name, model_id = item.name, item.id
        else:
            name = item.get("name") or item.get("before") or item.get("id")
            model_id = item.get("id")
        lines.append(f"• {name}\n  `{model_id}`")
    if len(models) > limit:
        lines.append(f"…and {len(models)-limit} more")
    return "\n".join(lines)


def build_daily_message(now: datetime, total: int, added, removed, changed) -> str:
    lines = [
        "🤖 *OPENCODE FREE MODEL MONITOR*",
        f"📅 {now.strftime('%d %B %Y')}",
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "📊 *SUMMARY*",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"📦 Total Free Models Available Now: *{total}*",
        f"🟢 New Added: *{len(added)}*",
        f"🔴 Removed / No Longer Free: *{len(removed)}*",
        f"🔄 Renamed / Changed: *{len(changed)}*",
    ]
    if added:
        lines += ["", "━━━━━━━━━━━━━━━━━━━━", "🟢 *NEW FREE MODELS*", "━━━━━━━━━━━━━━━━━━━━", "", format_model_list(added)]
    if removed:
        lines += ["", "━━━━━━━━━━━━━━━━━━━━", "🔴 *REMOVED / NO LONGER FREE*", "━━━━━━━━━━━━━━━━━━━━", "", format_model_list(removed)]
    if changed:
        lines += ["", "━━━━━━━━━━━━━━━━━━━━", "🔄 *RENAMED / CHANGED*", "━━━━━━━━━━━━━━━━━━━━", ""]
        for item in changed[:25]:
            lines.append(f"• {item['before']} → {item['after']}\n  `{item['id']}`")
    if not added and not removed and not changed:
        lines += ["", "✅ No model-list changes detected."]
    lines += ["", "━━━━━━━━━━━━━━━━━━━━", f"🔗 [View OpenCode Models]({SOURCE_URL})"]
    return "\n".join(lines) + FOOTER


def collect_weekly_changes(history: dict, start_date: str):
    a, r, c = {}, {}, {}
    for run in history.get("runs", []):
        if run.get("date", "") < start_date:
            continue
        for item in run.get("added", []): a[item["id"]] = item
        for item in run.get("removed", []): r[item["id"]] = item
        for item in run.get("changed", []): c[item["id"]] = item
    return list(a.values()), list(r.values()), list(c.values())


def build_weekly_message(now: datetime, total: int, history: dict, today_added, today_removed, today_changed) -> str:
    start = (now.date() - timedelta(days=6)).isoformat()
    wa, wr, wc = collect_weekly_changes(history, start)
    seen = {x["id"] for x in wa}
    wa += [asdict(x) for x in today_added if x.id not in seen]
    seen = {x["id"] for x in wr}
    wr += [x for x in today_removed if x.get("id") not in seen]
    seen = {x["id"] for x in wc}
    wc += [x for x in today_changed if x.get("id") not in seen]
    lines = [
        "📅 *OPENCODE WEEKLY FREE-MODEL SUMMARY*",
        "",
        f"Week ending: {now.strftime('%d %B %Y')}",
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "📊 *WEEKLY SUMMARY*",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"📦 Total Free Models Available Now: *{total}*",
        f"🟢 Added This Week: *{len(wa)}*",
        f"🔴 Removed This Week: *{len(wr)}*",
        f"🔄 Changed This Week: *{len(wc)}*",
        f"📈 Net Change: *{len(wa)-len(wr):+d}*",
    ]
    if wa:
        lines += ["", "━━━━━━━━━━━━━━━━━━━━", "🟢 *ADDED THIS WEEK*", "━━━━━━━━━━━━━━━━━━━━", "", format_model_list(wa, 20)]
    if wr:
        lines += ["", "━━━━━━━━━━━━━━━━━━━━", "🔴 *REMOVED THIS WEEK*", "━━━━━━━━━━━━━━━━━━━━", "", format_model_list(wr, 20)]
    lines += ["", "━━━━━━━━━━━━━━━━━━━━", f"🔗 [View OpenCode Models]({SOURCE_URL})"]
    return "\n".join(lines) + FOOTER


def send_telegram(message: str, dry_run=False):
    if dry_run:
        print("\n--- TELEGRAM DRY RUN ---\n" + message)
        return
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required.")
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    chunks, remaining = [], message
    while len(remaining) > TELEGRAM_MAX_LENGTH:
        cut = remaining.rfind("\n", 0, TELEGRAM_MAX_LENGTH)
        if cut < 1000: cut = TELEGRAM_MAX_LENGTH
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip()
    chunks.append(remaining)
    for chunk in chunks:
        r = requests.post(endpoint, json={
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }, timeout=30)
        if not r.ok:
            raise RuntimeError(f"Telegram send failed: HTTP {r.status_code}: {r.text[:500]}")
    print("Telegram message sent successfully.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force-notify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--weekly", choices=["auto", "yes", "no"], default="auto")
    args = parser.parse_args()

    now = now_local()
    current = fetch_models()
    total = len(current)
    previous_snapshot = load_json(SNAPSHOT_FILE, {"models": []})
    previous_models = previous_snapshot.get("models", [])
    history = load_json(HISTORY_FILE, {"runs": []})
    first_run = not bool(previous_snapshot.get("checked_at"))
    added, removed, changed = compare_models(previous_models, current)

    # Daily report is intentionally sent EVERY day.
    if first_run:
        # First run: show current total, but do not label every current model as newly added.
        send_telegram(build_daily_message(now, total, [], [], []), args.dry_run)
    else:
        send_telegram(build_daily_message(now, total, added, removed, changed), args.dry_run)

    weekly_enabled = os.getenv("ENABLE_WEEKLY_SUMMARY", "true").lower() not in {"false", "0", "no", "off"}
    should_weekly = args.weekly == "yes" or (args.weekly == "auto" and weekly_enabled and now.weekday() == 6)
    weekly_sent = False
    if should_weekly and not first_run:
        send_telegram(build_weekly_message(now, total, history, added, removed, changed), args.dry_run)
        weekly_sent = True

    save_json(SNAPSHOT_FILE, {
        "checked_at": now.isoformat(),
        "source": SOURCE_URL,
        "count": total,
        "models": [asdict(m) for m in current],
    })

    record = {
        "date": now.date().isoformat(),
        "checked_at": now.isoformat(),
        "count": total,
        "added": [] if first_run else [asdict(m) for m in added],
        "removed": [] if first_run else removed,
        "changed": [] if first_run else changed,
    }
    runs = history.setdefault("runs", [])
    runs[:] = [r for r in runs if r.get("date") != record["date"]]
    runs.append(record)
    runs.sort(key=lambda x: x.get("date", ""))
    history["runs"] = runs[-370:]
    save_json(HISTORY_FILE, history)

    print(json.dumps({
        "date": record["date"],
        "total_free_models": total,
        "added": 0 if first_run else len(added),
        "removed": 0 if first_run else len(removed),
        "changed": 0 if first_run else len(changed),
        "weekly_sent": weekly_sent,
        "telegram_daily_report": True,
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise

"""Run from the repository root with python -m scripts.cloud_delivery."""
import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import check_edition, push_email

MARKER = Path("outputs/.delivery-date")
LEDGER = Path("outputs/.delivery.json")
TITLES = check_edition.TITLES
OUTCOMES = {"accepted", "failed", "partial", "unknown"}


class PlanError(ValueError):
    """A safe, actionable diagnostic for the public job log."""


def now_beijing():
    return datetime.now(timezone(timedelta(hours=8)))


def report(message, *, error=False):
    print(("::error::" if error else "") + message, flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print("- " + message, file=summary)


def editions(day):
    return {"daily": Path(f"outputs/{day}.md"),
            "think": Path(f"outputs/think-tanks/{day}.md")}


def read_results(day):
    """Never reinterpret a legacy claim or an unreadable receipt as permission to send."""
    marker = MARKER.read_text().strip() if MARKER.exists() else None
    if marker is not None and (date.fromisoformat(marker).isoformat() != marker or marker > day):
        raise ValueError("Invalid delivery date")
    if not LEDGER.exists():
        if marker == day:
            raise ValueError("Legacy claim without receipts")
        return {}
    data = json.loads(LEDGER.read_text())
    if not isinstance(data, dict) or not marker or data.get("date") != marker:
        raise ValueError("Inconsistent delivery date")
    results = data.get("editions")
    if (not isinstance(results, dict) or not results or
            any(k not in TITLES or v not in OUTCOMES | {"reserved"} for k, v in results.items())):
        raise ValueError("Invalid receipts")
    return results if marker == day else {}


def record(day, results, edition, status):
    """Push a per-edition claim before SMTP. A rejected push must abort the job."""
    results[edition] = status
    MARKER.write_text(day + "\n")
    LEDGER.write_text(json.dumps({"date": day, "editions": results}, sort_keys=True) + "\n")
    files = [str(MARKER), str(LEDGER), *map(str, editions(day).values())]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QQMAIL_", "LLM_"))}
    # Even simultaneous identical claims must have distinct commits, so only one push wins.
    message = f"chore(briefing): {day} {edition} {status}"
    if status == "reserved":
        message += f" ({uuid.uuid4().hex})"
    for args in (["add", "--", *files],
                 ["-c", "user.name=signalbrief-bot",
                  "-c", "user.email=signalbrief-bot@users.noreply.github.com",
                  "commit", "-m", message, "--", *files],
                 ["push", "origin", "HEAD:refs/heads/main"]):
        try:
            subprocess.run(["git", *args], env=env, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("Cannot persist delivery state. Check remote receipts before retrying.") from exc


def preflight(pending):
    configs = {}
    for edition in pending:
        try:
            cfg = push_email.load_cloud_config(edition)
        except push_email.NoRecipients:
            report(f"{edition} eligible: 0. Check subscriptions and exclusions. No claim made.", error=True)
            continue
        report(f"{edition} eligible: {len(cfg['recipients'])}")
        configs[edition] = cfg
    return configs


def mail_check():
    """Exercise the same cloud settings as delivery, without submitting an envelope."""
    try:
        configs = preflight(TITLES)
    except (RuntimeError, ValueError):
        report("Mail preflight failed. Check credentials, lists and exclusions. No mail sent.", error=True)
        return 1
    if len(configs) != len(TITLES):
        return 1
    if not push_email.verify_login(configs["daily"]):
        report("QQ Mail login failed. No mail sent.", error=True)
        return 1
    report("QQ Mail TLS login verified. No message submitted.")
    return 0


def within_day(day):
    now = now_beijing()
    return now.date().isoformat() == day and now.hour >= 10


def send_day(day):
    if not within_day(day):
        report("Outside today's Beijing delivery window.", error=True)
        return 1
    try:
        results = read_results(day)
        pending = [k for k in TITLES if results.get(k) in (None, "failed")]
        copies = {}
        for key, path in editions(day).items():
            copies[key] = path.read_text(encoding="utf-8").strip()
            check_edition.validate(copies[key], key, day)
        configs = preflight(pending)
    except (OSError, RuntimeError, ValueError, TypeError, IndexError):
        report("Preflight blocked. Check both editions, delivery receipts and mail settings.", error=True)
        return 1

    for key, title in TITLES.items():
        if key not in pending:
            status = results[key]
            report(f"{key}: {status}, no resend.", error=status != "accepted")
            continue
        if key not in configs:
            continue
        if not within_day(day):
            report("Beijing date changed before reservation.", error=True)
            return 1
        record(day, results, key, "reserved")
        if not within_day(day):
            report("Beijing date changed after reservation. No message submitted.", error=True)
            return 1
        status = push_email.deliver(configs[key], copies[key], f"SignalBrief {title} · {day}", key)
        if status not in OUTCOMES:
            status = "unknown"
        report(f"{key}: {status}", error=status != "accepted")
        record(day, results, key, status)
    return int(any(results.get(k) != "accepted" for k in TITLES))


def plan(now, event, has_model):
    """Push waits for complete copy. The second schedule catches late or missed runs."""
    day = now.date().isoformat()
    results = read_results(day)
    if all(results.get(k) == "accepted" for k in TITLES):
        report(f"{day} both editions accepted by SMTP. No resend.")
        return "done"
    if not any(results.get(k) in (None, "failed") for k in TITLES):
        raise PlanError("Review reserved, partial or uncertain SMTP receipts. No automatic resend.")
    if (now.hour, now.minute) < (9, 20):
        if event != "push":
            raise PlanError("Outside the expected delivery window")
        report("Early publication. The schedule will check again at 10:00 Beijing.")
        return "wait"
    if all(p.is_file() and p.stat().st_size for p in editions(day).values()):
        return "ready"
    if event == "push" or (not has_model and event == "schedule"
                           and (now.hour, now.minute) < (10, 35)):
        report("Waiting for both edited editions. No mail submitted.")
        return "wait"
    if has_model and not results:
        return "generate"
    raise PlanError("Missing edited editions. Check the cloud editor. No mail submitted.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "check", "send"))
    args = parser.parse_args()
    if args.action == "check":
        return mail_check()
    if args.action == "send":
        return send_day(os.environ["TODAY"])
    now = now_beijing()
    try:
        mode = plan(now, os.environ["GITHUB_EVENT_NAME"], os.getenv("HAS_MODEL") == "true")
    except PlanError as exc:
        report(str(exc), error=True)
        return 1
    except (OSError, ValueError, TypeError):
        report("Invalid or missing delivery receipts. Check the previous run. No mail submitted.", error=True)
        return 1
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"mode={mode}", file=output)
        print(f"day={now.date().isoformat()}", file=output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

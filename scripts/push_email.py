import argparse
import hashlib
import html
import json
import os
import re
import smtplib
import ssl
import sys
from contextlib import contextmanager, suppress
from datetime import datetime, timezone, timedelta
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid, parseaddr

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "qqmail_config.json")

# Keep opted-out addresses out of the public repository and delivery logs.
OPT_OUT_SHA256 = frozenset({
    "e687295fe6c5e9ec407fbd452ead84c098af8203acb24abbc81522334e6ce062",
})


def _parse_email_list(raw) -> list[str]:
    if not raw:
        return []
    out = []
    for item in raw if isinstance(raw, list) else [raw]:
        for token in re.split(r"[,;\s]+", str(item)):
            if "@" in token:
                addr = parseaddr(token)[1]
                if addr.count("@") == 1:
                    out.append(addr)
    return out


def _mail_config(email, auth_code, to, bcc, exclude=None, *, edition='daily'):
    if not email or not auth_code:
        raise RuntimeError(
            "Missing 'email' or 'auth_code' (set QQMAIL_EMAIL / QQMAIL_AUTH_CODE env vars or qqmail_config.json)"
        )
    # Apply the legacy sender default only before filtering an unconfigured list.
    visible = _parse_email_list(to if to or bcc else email)
    hidden = _parse_email_list(bcc)
    excluded = _parse_email_list(os.getenv("QQMAIL_EXCLUDE")) + _parse_email_list(exclude)
    return _filter_recipients(email, auth_code, visible, hidden, excluded, edition)


def _filter_recipients(email, auth_code, visible, hidden, excluded, edition):
    seen = {addr.casefold() for addr in excluded}
    recipients = []
    for addr in visible + hidden:
        key = addr.casefold()
        if key in seen or (edition != "think" and
                           hashlib.sha256(key.encode("utf-8")).hexdigest() in OPT_OUT_SHA256):
            continue
        seen.add(key)
        recipients.append(addr)
    # Never promote a previously hidden recipient to the visible To header.
    primary = visible[0] if visible and visible[0] in recipients else "undisclosed-recipients:;"
    return {"email": email, "auth_code": auth_code, "to_email": primary, "recipients": recipients}


def _valid_address(addr: str) -> bool:
    # SMTPUTF8 is not requested. Only accept plain ASCII mailbox addresses.
    local, _, domain = addr.partition("@")
    return bool(
        len(addr) <= 254 and len(local) <= 64 and "." in domain
        and all(re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+", atom)
                for atom in local.split("."))
        and all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                for label in domain.split("."))
    )


def _cloud_addresses(key: str) -> list[str]:
    # Fail closed on a malformed entry, even when the other addresses are valid.
    raw = os.getenv(key, "").strip()
    addresses = []
    for part in re.split(r"[,;，；\r\n]+", raw):
        part = part.strip()
        match = re.fullmatch(r"[^<>@:]*<([^<>]+)>", part)
        addresses.extend([match[1]] if match else part.split())
    if (raw and not addresses) or not all(map(_valid_address, addresses)):
        raise ValueError(f"Invalid address list in {key}")
    return addresses


class NoRecipients(ValueError):
    """An otherwise valid subscription list has no readers for this edition."""


def load_cloud_config(edition: str) -> dict:
    """Read only cloud secrets. Never infer a subscription from the sender."""
    email = os.getenv("QQMAIL_EMAIL", "").strip()
    auth_code = os.getenv("QQMAIL_AUTH_CODE", "").strip()
    if edition not in ("daily", "think"):
        raise ValueError("Invalid edition")
    if not _valid_address(email) or not re.fullmatch(r"[!-~]+", auth_code):
        raise ValueError("Missing or invalid QQ Mail credentials")
    to = _cloud_addresses("QQMAIL_TO")
    bcc = _cloud_addresses("QQMAIL_BCC")
    if not (to or bcc):
        raise ValueError("Missing explicit QQ Mail recipients")
    cfg = _filter_recipients(email, auth_code, to, bcc, _cloud_addresses("QQMAIL_EXCLUDE"), edition)
    if not cfg["recipients"]:
        raise NoRecipients(f"No eligible recipients for {edition}")
    return cfg


def load_config(edition="daily") -> dict:
    env_email = (os.environ.get("QQMAIL_EMAIL") or "").strip()
    env_auth = (os.environ.get("QQMAIL_AUTH_CODE") or "").strip()
    env_to = (os.environ.get("QQMAIL_TO") or "").strip()
    env_bcc = (os.environ.get("QQMAIL_BCC") or "").strip()
    if env_email and env_auth:
        return _mail_config(env_email, env_auth, env_to, env_bcc, edition=edition)

    cfg_candidates = [
        CONFIG_PATH,
        os.path.join(os.path.dirname(SCRIPT_DIR), "config", "qqmail_config.json"),
    ]
    cfg_path = next((p for p in cfg_candidates if os.path.exists(p)), CONFIG_PATH)
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    email = (cfg.get("email") or "").strip()
    auth_code = (cfg.get("auth_code") or "").strip()
    return _mail_config(email, auth_code, cfg.get("to_email"),
                        cfg.get("bcc_emails") or cfg.get("to_emails"), cfg.get("exclude_emails"), edition=edition)


def inline_md(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2" style="color:#1d4ed8;text-decoration:underline;word-break:break-word;">\1</a>',
        escaped,
    )
    escaped = re.sub(
        r"\*\*([^*]+)\*\*",
        r'<strong style="color:#111827;font-weight:600;">\1</strong>',
        escaped,
    )
    escaped = re.sub(
        r"(?<!\*)\*([^*\n]+)\*(?!\*)",
        r'<span style="color:#6b7280;">\1</span>',
        escaped,
    )
    escaped = re.sub(
        r"`([^`]+)`",
        r'<code style="background:#f3f4f6;color:#1f2937;padding:1px 5px;border-radius:4px;font-size:13.5px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;">\1</code>',
        escaped,
    )
    return escaped


def render_callout(lines: list[str]) -> str:
    joined = " ".join(lines)
    is_warn = any(k in joined for k in ("提醒", "报错", "异常", "失败", "注意", "WinError"))
    if is_warn:
        bg, border, color = "#fffbeb", "#f59e0b", "#78350f"
    else:
        bg, border, color = "#f8fafc", "#cbd5e1", "#475569"
    inner = "<br>".join(inline_md(x) for x in lines)
    return (
        f'<div style="margin:12px 0 16px;padding:12px 14px;background:{bg};'
        f'border-left:3px solid {border};border-radius:0 8px 8px 0;'
        f'color:{color};font-size:13.5px;line-height:1.68;">{inner}</div>'
    )


def md_to_html(md_text: str) -> str:
    raw_lines = md_text.splitlines()
    n = len(raw_lines)
    i = 0
    parts: list[str] = []

    while i < n:
        raw = raw_lines[i].rstrip()
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        if stripped == "---":
            # Skip horizontal rule immediately before an H2 (H2 already has a clean section divider)
            j = i + 1
            while j < n and not raw_lines[j].strip():
                j += 1
            if j < n and raw_lines[j].strip().startswith("## "):
                i += 1
                continue
            parts.append('<div style="border-top:1px solid #eef0f4;margin:20px 0;"></div>')
            i += 1
            continue

        if stripped.startswith("# "):
            title_text = stripped[2:].strip()
            parts.append(
                f'<h1 style="font-size:22px;font-weight:700;line-height:1.35;'
                f'margin:0 0 14px;padding-bottom:12px;border-bottom:2px solid #111827;'
                f'color:#111827;letter-spacing:-0.01em;">{inline_md(title_text)}</h1>'
            )
            i += 1
            continue

        if stripped.startswith("## "):
            parts.append(
                f'<h2 style="font-size:18px;font-weight:700;line-height:1.4;'
                f'margin:28px 0 14px;padding:2px 0 8px 10px;'
                f'border-left:4px solid #2563eb;border-bottom:1px solid #e5e7eb;'
                f'color:#111827;">{inline_md(stripped[3:].strip())}</h2>'
            )
            i += 1
            continue

        if stripped.startswith("### "):
            parts.append(
                f'<h3 style="font-size:15.5px;font-weight:700;line-height:1.45;'
                f'margin:22px 0 12px;color:#1d4ed8;">{inline_md(stripped[4:].strip())}</h3>'
            )
            i += 1
            continue

        if stripped.startswith("> "):
            quote_lines = []
            while i < n and raw_lines[i].strip().startswith("> "):
                quote_lines.append(raw_lines[i].strip()[2:].strip())
                i += 1
            parts.append(render_callout(quote_lines))
            continue

        num_match = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if num_match:
            num = num_match.group(1)
            head = num_match.group(2).strip()
            body_lines: list[str] = []
            i += 1
            while i < n:
                nxt_raw = raw_lines[i].rstrip()
                nxt = nxt_raw.strip()
                if not nxt:
                    break
                if (
                    nxt == "---"
                    or nxt.startswith("#")
                    or nxt.startswith("> ")
                    or re.match(r"^\d+\.\s+", nxt)
                    or re.match(r"^[-*]\s+", nxt)
                ):
                    break
                body_lines.append(nxt)
                i += 1

            block_html = [
                f'<div style="font-size:16.5px;line-height:1.52;font-weight:600;color:#111827;">'
                f'<span style="color:#2563eb;font-weight:700;margin-right:6px;">{num}.</span>'
                f"{inline_md(head)}</div>"
            ]
            for bl in body_lines:
                if re.match(r"^\*[^*]+\*$", bl):
                    meta_text = bl[1:-1].strip()
                    block_html.append(
                        f'<div style="margin:6px 0 0;font-size:13px;line-height:1.55;color:#6b7280;">'
                        f"{inline_md(meta_text)}</div>"
                    )
                else:
                    block_html.append(
                        f'<div style="margin:7px 0 0;font-size:15.5px;line-height:1.78;color:#374151;">'
                        f"{inline_md(bl)}</div>"
                    )
            parts.append(
                '<div style="margin:0 0 16px;padding:0 0 16px;border-bottom:1px solid #eef0f4;">'
                + "".join(block_html)
                + "</div>"
            )
            continue

        bullet_match = re.match(r"^(\s*)[-*]\s+(.*)$", raw)
        if bullet_match:
            indent = len(bullet_match.group(1))
            item_lines = [bullet_match.group(2).strip()]
            i += 1
            while i < n:
                nxt_raw = raw_lines[i].rstrip()
                nxt = nxt_raw.strip()
                if not nxt:
                    break
                if (
                    nxt == "---"
                    or nxt.startswith("#")
                    or nxt.startswith("> ")
                    or re.match(r"^\d+\.\s+", nxt)
                    or re.match(r"^\s*[-*]\s+", nxt_raw)
                ):
                    break
                item_lines.append(nxt)
                i += 1

            rendered_lines = []
            for idx, il in enumerate(item_lines):
                if idx == 0:
                    prefix = (
                        '<span style="color:#2563eb;font-weight:700;margin-right:6px;">•</span>'
                        if indent < 2
                        else '<span style="color:#94a3b8;margin-right:6px;">◦</span>'
                    )
                    lead_match = re.match(r"^\*\*([^*]+)\*\*[：:]\s*(.+)$", il)
                    if lead_match:
                        lead_title = lead_match.group(1).strip()
                        lead_body = lead_match.group(2).strip()
                        rendered_lines.append(
                            f'<div style="font-size:16px;line-height:1.5;font-weight:600;color:#111827;">'
                            f"{prefix}{inline_md(lead_title)}</div>"
                            f'<div style="margin:5px 0 0;font-size:15px;line-height:1.78;color:#374151;">'
                            f"{inline_md(lead_body)}</div>"
                        )
                    else:
                        rendered_lines.append(
                            f'<div style="font-size:15.5px;line-height:1.72;color:#111827;">'
                            f"{prefix}{inline_md(il)}</div>"
                        )
                elif re.match(r"^\*[^*]+\*$", il):
                    rendered_lines.append(
                        f'<div style="margin:5px 0 0;font-size:13px;line-height:1.55;color:#6b7280;">'
                        f"{inline_md(il[1:-1].strip())}</div>"
                    )
                else:
                    rendered_lines.append(
                        f'<div style="margin:6px 0 0;font-size:15px;line-height:1.78;color:#374151;">'
                        f"{inline_md(il)}</div>"
                    )

            if indent >= 2:
                parts.append(
                    '<div style="margin:0 0 12px 10px;padding:2px 0 2px 12px;'
                    'border-left:2px solid #e2e8f0;font-size:15px;line-height:1.75;color:#374151;'
                    'box-sizing:border-box;">'
                    + "".join(rendered_lines)
                    + "</div>"
                )
            else:
                parts.append(
                    '<div style="margin:0 0 14px;padding:0 0 14px;'
                    'border-bottom:1px solid #f1f3f5;font-size:15.5px;line-height:1.78;color:#262930;'
                    'box-sizing:border-box;">'
                    + "".join(rendered_lines)
                    + "</div>"
                )
            continue

        parts.append(
            f'<p style="margin:10px 0;font-size:15.5px;line-height:1.78;color:#374151;">'
            f"{inline_md(stripped)}</p>"
        )
        i += 1

    body = "\n".join(parts)
    return (
        '<!DOCTYPE html><html lang="zh-CN"><head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        '<meta name="x-apple-disable-message-reformatting">'
        "<style>"
        "*{box-sizing:border-box;}"
        "html,body{margin:0;padding:0;width:100%;max-width:100%;overflow-x:hidden;-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;}"
        "@media only screen and (min-width:600px){"
        ".outer-wrap{padding:24px 16px !important;background:#f3f4f6 !important;}"
        ".card-wrap{padding:32px 36px !important;border-radius:12px !important;box-shadow:0 1px 4px rgba(0,0,0,0.06) !important;}"
        "}"
        "</style></head>"
        '<body style="margin:0;padding:0;width:100%;background:#ffffff;'
        'font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Hiragino Sans GB,Microsoft YaHei,Segoe UI,sans-serif;'
        'color:#262930;font-size:16px;line-height:1.78;word-break:break-word;overflow-wrap:break-word;">'
        '<div class="outer-wrap" style="margin:0;padding:0;width:100%;background:#ffffff;box-sizing:border-box;">'
        '<div class="card-wrap" style="width:100%;max-width:640px;margin:0 auto;background:#ffffff;'
        'padding:18px 16px 28px;box-sizing:border-box;">'
        f"{body}"
        "</div></div></body></html>"
    )


@contextmanager
def _session(cfg):
    server = smtplib.SMTP_SSL("smtp.qq.com", 465, timeout=20, context=ssl.create_default_context())
    try:
        server.login(cfg["email"], cfg["auth_code"])
        yield server
    finally:
        # A malformed QUIT response cannot undo a successful DATA transaction.
        with suppress(Exception):
            server.quit()
        with suppress(Exception):
            server.close()


def _report_error(stage, exc):
    # Never log the exception text. It can include addresses or server echoes.
    code = getattr(exc, "smtp_code", None)
    suffix = f" ({code})" if isinstance(code, int) else ""
    print(f"QQ Mail {stage}: {type(exc).__name__}{suffix}", file=sys.stderr)


def verify_login(cfg) -> bool:
    """Authenticate without issuing MAIL, RCPT or DATA."""
    try:
        with _session(cfg):
            return True
    except Exception as exc:
        _report_error("login", exc)
        return False


def _payload(cfg, md_content, title, edition):
    is_think = md_content.startswith("# SignalBrief 全球智库观察 · ")
    if not md_content.strip() or edition not in ("daily", "think") or is_think != (edition == "think"):
        raise ValueError("Empty or mismatched edition")
    if not cfg["recipients"]:
        raise ValueError("No eligible recipients")
    msg = MIMEMultipart("alternative")
    msg["From"] = cfg["email"]
    msg["To"] = cfg["to_email"] if len(cfg["recipients"]) == 1 else "undisclosed-recipients:;"
    msg["Subject"] = Header(title, "utf-8")
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=cfg["email"].rsplit("@", 1)[-1])
    msg.attach(MIMEText(md_content, "plain", "utf-8"))
    msg.attach(MIMEText(md_to_html(md_content), "html", "utf-8"))
    return msg.as_string()


def deliver(cfg, md_content, title, edition) -> str:
    """Report SMTP acceptance, not inbox arrival. Never replay an uncertain submission."""
    stage = "prepare"
    try:
        payload = _payload(cfg, md_content.strip(), title, edition)
        recipients = cfg["recipients"]
        stage = "login"
        with _session(cfg) as server:
            stage = "submit"
            refused = server.sendmail(cfg["email"], recipients, payload)
    except Exception as exc:
        _report_error(stage, exc)
        if stage != "submit" or isinstance(exc, (
                smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused,
                smtplib.SMTPHeloError, smtplib.SMTPNotSupportedError)):
            return "failed"
        if isinstance(exc, smtplib.SMTPResponseException) and 400 <= exc.smtp_code < 600:
            return "failed"
        return "unknown"
    if not isinstance(refused, dict) or not refused.keys() <= set(recipients):
        return "unknown"
    accepted = len(recipients) - len(refused)
    print(f"QQ Mail {edition}: accepted={accepted}, refused={len(refused)}")
    if refused:
        return "partial" if accepted else "failed"
    return "accepted"


def main() -> int:
    tz_cn = timezone(timedelta(hours=8))
    today = datetime.now(tz_cn).strftime("%Y-%m-%d")
    parser = argparse.ArgumentParser(description="Send daily briefing to QQ Mail via SMTP SSL.")
    parser.add_argument(
        "--file",
        default=os.path.expanduser(rf"~\Documents\DailyBriefing\{today}.md"),
        help="Markdown file to send",
    )
    parser.add_argument(
        "--title",
        default=f"每日可靠信息源简报 · {today}",
        help="Email subject",
    )
    parser.add_argument("--edition", choices=("daily", "think"), default="daily")
    args = parser.parse_args()

    try:
        loader = load_cloud_config if os.getenv("GITHUB_ACTIONS") == "true" else load_config
        cfg = loader(args.edition)
        if not cfg["recipients"]:
            print("No eligible recipients", file=sys.stderr)
            return 1
        with open(args.file, "r", encoding="utf-8") as f:
            md_content = f.read()
    except (OSError, ValueError, RuntimeError) as exc:
        _report_error("configuration or input file", exc)
        return 1
    status = deliver(cfg, md_content, args.title, args.edition)
    print(f"QQ Mail {args.edition}: {status}")
    return 0 if status == "accepted" else 1


if __name__ == "__main__":
    sys.exit(main())

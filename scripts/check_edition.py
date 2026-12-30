"""Do not publish an index, the wrong edition or a draft containing private data."""
import argparse
import re
from pathlib import Path

TITLES = {"daily": "每日信号简报", "think": "全球智库观察"}


def validate(md, edition, date):
    if md.strip().splitlines()[0].strip() != f"# SignalBrief {TITLES[edition]} · {date}":
        raise ValueError("Wrong edition or date")
    if re.search(r"(?i)(?:localhost|127\.0\.0\.1|\.latest_raw\.json|"
                 r"(?:pass_ticket|api_key|wxuin|auth_code|access_token|cookie)\s*[:=]|"
                 r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|file://|<script\b|!\[)", md):
        raise ValueError("Private or active content")
    if edition == "think" and re.search(r"公众号·|mp\.weixin\.qq\.com|每日信号简报", md):
        raise ValueError("Keep the think tank edition independent")
    headers = re.findall(r"^##\s+([一二三四])、", md, re.M)
    if headers != list("一二三四"):
        raise ValueError("Expected four editorial sections")
    body = re.sub(r"\[.*?\]\(https?://[^)]+\)|https?://\S+|^#+.*$", "", md, flags=re.M)
    if len(re.findall(r"[\u4e00-\u9fff]", body)) < (1500 if edition == "daily" else 750):
        raise ValueError("Not enough original analysis")
    top = md.split("## 二、", 1)[0]
    if not all(k in top for k in ("核心事实", "为什么值得关注", "来源")):
        raise ValueError("Missing facts, implications or attribution")
    if len(set(re.findall(r"\]\((https?://[^\s)]+)\)", md))) < 3:
        raise ValueError("Insufficient source links")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("edition", choices=TITLES)
    ap.add_argument("date")
    ap.add_argument("file", type=Path)
    args = ap.parse_args()
    validate(args.file.read_text(encoding="utf-8").strip(), args.edition, args.date)
    print("Validated", args.edition, args.date)

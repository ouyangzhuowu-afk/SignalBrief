"""Fail closed on weak copy. With --raw also bind citations to this private collection."""
import argparse
import json
import re
from datetime import date as Day, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

TITLES = {"daily": "每日信号简报", "think": "全球智库观察"}
THINK_CONFIG = Path(__file__).resolve().parents[1] / "config" / "think_tanks.json"
LINK = re.compile(r"\[[^\]\n]+\]\((https?://[^\s)]+)\)")
HAN = re.compile(r"[\u4e00-\u9fff]")
BEIJING = timezone(timedelta(hours=8))

# Count the actual argument under each heading, excluding citations and repeated sentences.
FIELDS = {
    r"核心事实(?:与数据|和数据|及数据)?": 20,
    r"(?:研究)?(?:证据|方法)(?:与方法|与证据|和方法|和证据|或方法|基础)?": 20,
    r"为什么值得关注": 20,
    r"(?:研究)?局限(?:性|与边界)?": 12,
}


def _length(text):
    text = LINK.sub("", text)
    text = re.sub(r"^(?:#+[ \t]|(?:作者|团队|研究团队|原文日期|(?:印证)?来源)[：:　]).*$", "", text, flags=re.M)
    text = re.sub(r"^(?:" + "|".join(FIELDS) + r")[：:。　]", "", text, flags=re.M)
    sentences = {"".join(HAN.findall(s)) for s in re.split(r"[。！？；\n]", text)}
    return sum(map(len, sentences))


def _institution(link, domains, research):
    domain = next((d for d in domains if research.article_url(link, d)), None)
    path = unquote(urlsplit(link).path).lower().strip("/")
    if (not domain or any(x in (".", "..") for x in path.split("/"))
            or re.fullmatch(r"(?:[a-z]{2}/)?(?:articles|research|reports|publications|analysis|blogs?)", path)):
        raise ValueError("Cite an HTTPS article on a configured institution's website")
    return domain


def _sources(raw, day, links, research):
    """Keep the publication date as printed. Only compare instants with known UTC offsets."""
    try:
        end = datetime.fromisoformat(raw["fetchedAt"].replace("Z", "+00:00"))
        hours = float(raw["windowHours"])
        items = raw["deepResearch"]["articles"]
        if (end.tzinfo is None or end.astimezone(BEIJING).date() != day
                or not 0 < hours <= 8760 or not isinstance(items, list)):
            raise ValueError("Wrong collection window")
        end = end.astimezone(BEIJING)
        verified = {}
        for item in items:
            link = item["link"]
            if link not in links:
                continue
            if item.get("kind") == "other" or not item.get("title", "").strip():
                raise ValueError("Not a research article")
            if not research.strong_body(item["text"]):
                raise ValueError("Missing source body")
            stamp = item["publishedAt"]
            background = research.classify(stamp, end, hours, item.get("updatedAt", "")) not in research.IN_WEEK
            published = Day.fromisoformat(stamp[:10])
            if link in verified and verified[link] != (published, background):
                raise ValueError("Conflicting dates for one source")
            verified[link] = (published, background)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError("Check think.json window, source body and publication date") from exc
    if set(verified) != links:
        raise ValueError("A citation does not match a collected research article")
    return verified


def _think(md, day, raw):
    # Only load the research pipeline for this edition, in script and module entry points.
    if __package__:
        from . import think_research as research
    else:
        import think_research as research
    if re.search(r"公众号·|mp\.weixin\.qq\.com|每日信号简报|news\.google\.com", md, re.I):
        raise ValueError("Keep the think edition independent and cite official sources directly")
    domains = {s["domain"] for s in json.loads(THINK_CONFIG.read_text(encoding="utf-8"))}
    citations = {url: _institution(url, domains, research) for url in LINK.findall(md)}
    if re.search(r"https?://|\]\(", LINK.sub("", md), re.I):
        raise ValueError("Use Markdown citations with direct official URLs")
    evidence = _sources(raw, day, set(citations), research) if raw is not None else {}
    sections = re.split(r"^##[ \t]+[^\n]*", md.replace("**", ""), flags=re.M)[1:]
    if len(sections) != 4 or any(_length(s) < 100 for s in sections[1:]):
        raise ValueError("Write analysis in each of the four sections")
    body = "\n".join(sections)
    if re.search(r"索引待回溯|暂无正文|未能.{0,12}正文|未获取.{0,6}正文|待核实正文|"
                 r"本轮没有足够|未在本轮|只确认议题|下一轮.{0,8}核验|RSS 错误|think\.json", body, re.I):
        raise ValueError("Remove placeholders and collection diagnostics from the analysis")
    if _length(body) < 1500:
        raise ValueError("Write at least 1500 Chinese characters of distinct analysis")
    articles = re.split(r"^###[ \t]+", sections[0], flags=re.M)[1:]
    primary = set()
    for pos, article in enumerate(articles, 1):
        heading, _, copy = article.partition("\n")
        author = re.search(r"^(?:作者|团队|研究团队)[：:　][ \t]*([^\n]+)", copy, re.M)
        date = re.search(r"^原文日期[：:　][ \t]*(\d{4}-\d{2}-\d{2})(?!\d)", copy, re.M)
        source = re.search(r"^(?:印证)?来源[：:　][ \t]*" + LINK.pattern, copy, re.M)
        if (not heading.strip() or not author or not date or not source
                or not re.search(r"[a-zA-Z\u4e00-\u9fff]{2}", author[1])
                or re.search(r"未知|待核|不详|佚名|未署名|未提供|作者名|团队名|暂无", author[1])):
            raise ValueError(f"Article {pos} needs author/team, original date and direct source")
        link = source[1]
        if link not in citations or link in primary:
            raise ValueError("Use a distinct primary article for each lead")
        primary.add(link)
        stated = Day.fromisoformat(date[1])
        # A public edition lacks private timestamps. The raw check resolves the partial boundary day.
        original, background = evidence.get(link, (stated, (day - stated).days > 7))
        if stated != original or stated > day:
            raise ValueError(f"Article {pos} has a wrong publication date")
        if background and "背景" not in heading and not re.search(r"^原文日期[^\n]*背景", copy, re.M):
            raise ValueError(f"Label article {pos} as 背景 outside the verified window")
        if _length(copy) < 300:
            raise ValueError(f"Article {pos} needs 300 Chinese characters of analysis")
        for label, minimum in FIELDS.items():
            field = re.search(r"^" + label + r"[：:。　]([^\n]*)", copy, re.M)
            if not field or _length(field[1]) < minimum:
                raise ValueError(f"Article {pos} needs substantive facts, method, relevance and limits")
    if len({citations[url] for url in primary}) < 2:
        raise ValueError("Lead with research from at least two institutions")


def validate(md, edition, date, raw=None):
    if not md.strip() or md.strip().splitlines()[0].strip() != f"# SignalBrief {TITLES[edition]} · {date}":
        raise ValueError("Wrong edition or date")
    if re.search(r"(?i)(?:localhost|127\.0\.0\.1|\.latest_raw\.json|"
                 r"(?:pass_ticket|api_key|wxuin|auth_code|access_token|cookie)\s*[:=]|"
                 r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|file://|<script\b|!\[)", md):
        raise ValueError("Private or active content")
    headers = re.findall(r"^##\s+([一二三四])、", md, re.M)
    if headers != list("一二三四"):
        raise ValueError("Expected four editorial sections")
    if edition == "think":
        return _think(md, Day.fromisoformat(date), raw)
    body = re.sub(r"\[.*?\]\(https?://[^)]+\)|https?://\S+|^#+.*$", "", md, flags=re.M)
    if len(HAN.findall(body)) < 1500:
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
    ap.add_argument("--raw", type=Path, help="Verify think citations against private think.json before publication")
    args = ap.parse_args()
    original = json.loads(args.raw.read_text(encoding="utf-8")) if args.raw else None
    if args.raw and not isinstance(original, dict):
        ap.error("--raw must be an object from the current collection")
    validate(args.file.read_text(encoding="utf-8").strip(), args.edition, args.date, raw=original)
    print("Validated", args.edition, args.date)

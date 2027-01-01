"""Extract visible research prose from publisher HTML without fetching linked resources."""
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit


def hoover_document(link):
    return (link.scheme == "https" and link.netloc == "hoover-s3-website.s3.us-west-2.amazonaws.com"
            and link.path.startswith("/s3fs-public/research/docs/") and ".." not in link.path
            and not link.query and link.path.lower().endswith(".pdf"))


_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_DROP = set("nav footer aside form iframe button svg style template noscript video audio".split())
_SKIP = re.compile(
    r"(?:^|[\s_-])(?:related|teaser|newsletter|subscribe|share|social|sidebar|promo|"
    r"cookie|donation|advertisement|recommended-(?:reading|posts)|more-stories|card|"
    r"gta-embed(?![-]+tax)|gta-event-embed|gta-horizontal-featured|caption|breadcrumb|"
    r"visually-hidden|endnote|footnotes?|"
    r"impressum|line-clamp|truncat(?:e|ed)|footer|abstract|disclaimer|author-bio|"
    r"post-navigation|wp-block-media-text|site-header|site-footer)"
    r"(?:$|[\s_-])"
)
_BODY = re.compile(
    r"(?:^|[\s_-])(?:articlebody|article[-_]+(?:content|body|text)|story[-_]+body|"
    r"(?:entry|post|page)[-_]+content|field--name-body|field--name-field-body|"
    r"space-y-article-blocks|o-content-from-editor|wysiwyg|container_panel2|"
    r"content-block|rich-text|trs_editor|article-detail|prose|payload-richtext|"
    r"publication-page__fulltext|product-main)(?:$|[\s_-])"
)
_NONARTICLE = re.compile(
    r"/(?:events?|donate|cart|bookstore|newsletters?|subscribe|search|authors?|"
    r"careers?|experts?|people|press-releases?|podcasts?|videos?|webinars?|rusi-news|"
    r"in-the-news|in-memoriam|awards?)(?:/|$)", re.I
)
_BLOCKED = re.compile(
    r"^(?:just a moment|access denied|please verify|checking your browser|"
    r"attention required|browser verification|browser-überprüfung|register for|new year honours|cart\b|page not found|"
    r"security check|404\b|are you a robot|captcha|donate\b|verify you are human|"
    r"sorry, you have been blocked|forbidden|you are unable to access)", re.I
)


def _clean(s):
    return " ".join(s.replace("\u200b", "").split())


def _date(value):
    """Preserve the publisher's precision. Never attach an invented time zone."""
    value = _clean(str(value)).strip()
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.isoformat() if stamp.tzinfo else stamp.date().isoformat()
    except ValueError:
        pass
    for fmt in ("%d %B %Y", "%B %d, %Y", "%d %b %Y", "%b %d, %Y", "%Y年%m月%d日",
                "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def _json_articles(raw):
    try:
        node = json.loads(raw)
    except (ValueError, RecursionError):
        return
    for obj in node if isinstance(node, list) else [node]:
        if not isinstance(obj, dict):
            continue
        graph = obj.get("@graph", [obj])
        if not isinstance(graph, list):
            continue
        for item in graph:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("mainEntity"), dict):
                main = item["mainEntity"]
                if main.get("@type") in ("Article", "Report", "ScholarlyArticle", "Book"):
                    yield main
            kind = str(item.get("@type", ""))
            if re.search(r"Article|BlogPosting|Report|WebPage|^Book$", kind, re.I):
                yield item


def _names(value):
    authors = []
    for obj in value if isinstance(value, list) else [value]:
        name = obj.get("name") if isinstance(obj, dict) else obj
        if isinstance(name, str) and not name.startswith(("http", "@")):
            authors.append(_clean(name))
    return ", ".join(dict.fromkeys(authors))


class _Reader(HTMLParser):
    """Keep only metadata, candidate text blocks and same-publisher PDF links."""

    def __init__(self, url):
        super().__init__()
        self.url = url
        self.stack = []
        self.meta = {}
        self.schemas = []
        self.blocks = []
        self.pdf = ""
        self.field = ""

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        if tag == "meta" and (not self.stack or self.stack[-1][1] >= 0):
            key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop", "")
            if key and attrs.get("content"):
                self.meta.setdefault(key.lower(), attrs["content"])
        if tag == "br":
            self.handle_data("\n")
        if tag in _VOID:
            return
        if tag == "p" and self.stack and self.stack[-1][0] == "p":
            self.handle_endtag("p")
        label = " ".join(attrs.get(k, "") for k in ("class", "id", "itemprop")).lower()
        level = self.stack[-1][1] if self.stack else 0
        role = ""
        # React streams server-rendered sections inside hidden S:n containers.
        # Parse only the markup, never execute the hydration scripts.
        hidden = "hidden" in attrs and not re.fullmatch(r"S:[\da-f]+", attrs.get("id", ""))
        if level >= 0 and tag == "script" and "ld+json" in attrs.get("type", ""):
            role = "schema"
        elif (level < 0 or tag in _DROP or tag == "script" or hidden
              or attrs.get("aria-hidden") == "true" or (tag != "body" and _SKIP.search(label))):
            level = -1
        else:
            if _BODY.search(label) or label.strip().startswith("body field--label-hidden"):
                level = 3
            elif tag == "article":
                level = max(2, level)
            elif tag == "main":
                level = max(1, level)
            if tag in ("h1", "title", "dt", "dd"):
                role = tag
            elif ((tag == "time" or (tag in ("span", "b") and
                                     re.search(r"\bdate\b|_date\b|ywxqtime", label)))
                  and not re.search("modif|updat|revis", label)):
                role = "time"
            elif ("expert-author lower" in label or "byline" in label or "author-info" in label
                  or "analysis-by-line" in label
                  or "author-display" in label or "author-link" in label or "ywxqzz" in label
                  or "article-author" in label
                  or attrs.get("rel") == "author" or attrs.get("itemprop") == "author"
                  or (tag in ("ul", "p") and label.strip() == "authors")):
                role = "byline"
            elif tag == "div" and any("trs_editor" in frame[3].get("class", "").lower()
                                      for frame in self.stack):
                role = "block"
            elif tag in ("p", "h2", "h3", "h4", "li", "tr", "blockquote") and not any(
                    frame[2] == "byline" for frame in self.stack):
                role = "block"
            if tag == "a" and attrs.get("href") and not self.pdf:
                self._pdf(attrs["href"])
            if tag in ("th", "td"):
                self.handle_data(" | ")
        self.stack.append((tag, level, role, attrs, []))

    def _pdf(self, href):
        try:
            if (urlsplit(self.url).hostname == "politique-etrangere.com"
                    and href.startswith("http://politique-etrangere.com/wp-content/uploads/")):
                href = "https:" + href[5:]
            link = urlsplit(urljoin(self.url, href))
            host = (urlsplit(self.url).hostname or "").removeprefix("www.")
            same_site = link.hostname == host or (link.hostname or "").endswith("." + host)
            if host == "idos-research.de" and "/pdfs/publikationen/" not in link.path:
                return
            if host == "aei.org" and re.fullmatch(r"x\d+", link.query):
                link = link._replace(query="")
            if host == "hoover.org" and hoover_document(link):
                self.pdf = link.geturl()
            elif (link.scheme == "https" and same_site and link.username is None
                    and link.port in (None, 443)
                    and link.path.lower().endswith(".pdf")):
                self.pdf = link.geturl()
        except ValueError:
            pass

    def handle_data(self, data):
        for tag, level, role, _, buf in reversed(self.stack):
            if level < 0:
                return
            if role:
                buf.append(data)
                return

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                while len(self.stack) > i:
                    self._finish(*self.stack.pop())
                break

    def _finish(self, tag, level, role, attrs, buf):
        if not role:
            return
        if role == "schema":
            self.schemas.extend(_json_articles("".join(buf)))
            return
        txt = _clean("".join(buf))
        if role == "time":
            if re.search(r"updated|modified|revised", txt, re.I):
                return
            label = re.sub(r"^(?:Published\s+|\w+day,\s+)|\s+\d+ min read$", "", txt)
            value = _date(attrs.get("datetime") or label)
            if value:
                self.meta.setdefault("time", value)
        elif role == "dt":
            self.field = txt.lower().strip(":")
        elif role == "dd":
            if self.field in ("authors", "author"):
                self.meta.setdefault("byline", txt)
            if self.field in ("publishing date", "publication date", "published"):
                self.meta.setdefault("time", _date(txt))
            self.field = ""
        elif role == "block":
            if (txt and self.blocks and self.blocks[-1][-1].lower() == "written by"
                    and tag == "h3" and len(txt) < 100 and "@" not in txt):
                self.meta.setdefault("byline", txt)
            if re.search(r"[\w.+-]+@[\w.-]+\.[a-z]+", txt, re.I):
                return
            if txt and not re.match(r"^(?:sign up|subscribe|read more|share this|stay updated|"
                                    r"原文链接|责任编辑|this project has been supported|"
                                    r"get a weekly round-up|for terms of use|have an idea for a commentary|"
                                    r".{0,40} center events$|.*?delivers the best .*?insight|"
                                    r"this work represents the views|the data underlying this analysis)", txt, re.I):
                self.blocks.append((level, tag, txt))
        elif role == "byline":
            if txt and len(txt) < 230 and not re.search(r"\d\d|^By:?$|read time|min read", txt):
                self.meta.setdefault("byline", txt.rstrip(","))
        elif txt and len(txt) < 500:
            self.meta.setdefault(role, txt)

    def prose(self):
        for level in (3, 2, 1, 0):
            blocks = []
            for lev, tag, txt in self.blocks:
                if lev < level:
                    continue
                if blocks and txt.lower().strip(":") in ("further reading", "related content",
                                                          "references", "endnotes", "authors",
                                                          "topics", "document details", "about the author", "written by",
                                                          "related articles", "about the authors"):
                    break
                blocks.append((tag, txt))
            prose = [txt for tag, txt in blocks if tag in ("p", "blockquote", "div")
                     and (len(txt) >= 48 or len(re.findall("[\u4e00-\u9fff]", txt)) >= 24)]
            if len(prose) >= 2:
                return "\n".join(dict.fromkeys(txt for _, txt in blocks))
            if prose and (self.pdf or level >= 2):
                break  # Don't fill a short abstract with unrelated paragraphs from the page.
        return ""


def extract(html: str, url: str) -> dict:
    """Return HTML prose, never an abstract or meta description as a substitute."""
    reader = _Reader(url)
    reader.feed(html)
    reader.close()
    while reader.stack:
        reader.handle_endtag(reader.stack[-1][0])
    meta = reader.meta
    path = urlsplit(url).path
    schemas = []
    for item in reader.schemas:
        # A page can also contain JSON-LD for related publications.
        source = item.get("url") or item.get("@id")
        if isinstance(source, str) and source.startswith(("https://", "http://", "/")):
            try:
                if urlsplit(source).path.rstrip("/") != path.rstrip("/"):
                    continue
            except ValueError:
                continue
        schemas.append(item)
    schema = next((obj for obj in schemas if obj.get("@type") != "WebPage"),
                  next(iter(schemas), {}))
    title = _clean(str(meta.get("h1") or schema.get("headline") or
                       meta.get("og:title") or meta.get("title", "")))
    author = (meta.get("byline") or _names(schema.get("author") or schema.get("creator"))
              or _names(meta.get("article:author") or meta.get("citation_author") or meta.get("author")))
    published = (_date(meta.get("article:published_time")) or _date(schema.get("datePublished"))
                 or _date(meta.get("datepublished")) or _date(meta.get("citation_publication_date"))
                 or meta.get("time", ""))
    updated = _date(meta.get("article:modified_time")) or _date(schema.get("dateModified"))
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if host == "idos-research.de" and schema.get("headline"):
        title = _clean(schema["headline"])
    if host == "kielinstitut.de" and re.search(r"<time[^>]*>\s*\d{2}/\d{4}\s*</time>", html):
        published = published[:7]
    if host == "humanprogress.org" and meta.get("og:title"):
        title = _clean(meta["og:title"])
    if meta.get("citation_pdf_url"):
        link = meta["citation_pdf_url"]
        if link.startswith(("www." + host + "/", host + "/")):
            link = "https://" + link
        reader._pdf(link)
    body = reader.prose()
    if host == "criticalthreats.org":
        match = re.search(r"([A-Za-z]+ \d{1,2}, 20\d\d)$", title)
        if match and "Critical Threats Project" in body[:1000] and "American Enterprise Institute" in body[:1000]:
            published = _date(match[1])
            body = "\n".join(line for line in body.splitlines() if not re.match(
                r"^(?:\d+ (?:hours?|days?|minutes?) ago$|https?://)", line))
        else:
            return {}
    if not author and "/xueshuchengguo/" in path:
        match = re.match(r"^([\u4e00-\u9fff]{2,5})（[^\n（）]{2,30}）\n", body)
        if match:
            author = match[1]
    result = dict(title=title, publishedAt=published, updatedAt=updated,
                  author=re.sub(r"^(?:By:?\s+|作者[：:]\s*)", "", author, flags=re.I),
                  text="", kind="other", pdf="")
    if (not title or not path.strip("/") or _NONARTICLE.search(path) or _BLOCKED.search(title)
            or meta.get("og:type", "").lower().startswith("video")):
        return result
    result["pdf"] = reader.pdf
    if host == "politique-etrangere.com":
        if "dans son intégralité" in body:
            body = ""
        elif "Cette recension" in body[:80]:
            body = body.split(">> S’abonner")[0].strip()
            # The WordPress account belongs to the journal, not the reviewer.
            byline = body.splitlines()[-1].split(" Chercheur")[0]
            result["author"] = byline if len(byline) < 65 and "." not in byline else ""
        else:
            return result
    if body or reader.pdf:
        # A working paper can have a multi-paragraph abstract before its download.
        if not (reader.pdf and "/working-paper" in path and len(body) < 3000):
            result["text"] = body
        research = (re.search(r"/(?:working-papers?|policy-briefs?|research(?:[_-](?:reports|products))?"
                              r"|reports?|research-papers|issue-brief|perspectives|insights-papers"
                              r"|policy-analysis|white-paper|xueshuchengguo|publikation)/", path, re.I)
                    or host in ("idos-research.de", "kielinstitut.de", "sipri.org", "ifri.org")
                    and "/commentary/" not in path
                    or host == "politique-etrangere.com" and reader.pdf
                    or re.search(r"^working papers?$|^scholarlyarticle$|^report$",
                                 str(schema.get("@type") or meta.get("og:type", "")), re.I))
        result["kind"] = "research" if research else "analysis"
        if (host == "hoover.org" and not reader.pdf) or (host == "cass.cn" and "学者视窗" in title):
            result["kind"] = "analysis"
        if host == "politique-etrangere.com" and body:
            result["kind"] = "review"
    return result

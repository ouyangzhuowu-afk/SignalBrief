"""Make a private, offline reader from think.json, or export only publisher links."""
import argparse
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit


def public_link(value):
    u = urlsplit(value)
    if (u.scheme != "https" or not u.hostname or u.username or u.password or
            u.port not in (None, 443) or re.search(r"[\x00-\x20\\@]", value)):
        return ""
    if u.query and not (u.hostname == "www.ssoar.info" and
                        re.fullmatch(r"sequence=1&isAllowed=y&lnkname=[\w-]+\.pdf", u.query)):
        return ""
    return value


def export(raw, path, private=False, note=""):
    research = raw["deepResearch"]
    docs = []
    for group in ("articles", "archive", "repository"):
        for a in research.get(group, []):
            doc = {k: a.get(k, "") for k in ("domain", "institution", "window", "kind", "title",
                                               "publishedAt", "project", "bodyType", "via")}
            if not doc["title"] or "@" in doc["title"]:
                raise ValueError("Check article title")
            doc["link"] = public_link(a["link"])
            doc["pdf"] = public_link(a.get("pdf", ""))
            if not doc["link"]:
                raise ValueError("Invalid publication link")
            if private:
                doc["author"] = a.get("author", "")
                doc["text"] = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", "〔联系方式已略〕", a["text"])
            docs.append(doc)
    docs.sort(key=lambda d: d["publishedAt"][:10], reverse=True)
    code = json.dumps(docs, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    title = "智库正文阅读器" if private else "智库原文索引"
    counts = [len({d["domain"] for d in docs}), len(docs), sum(d["bodyType"] == "pdf" for d in docs),
              sum(d["window"] in ("current", "week_date") for d in docs)]
    stats = "　·　".join(f"<b>{n}</b> {desc}" for n, desc in zip(counts, ("家机构", "篇候选", "篇 PDF", "篇窗口内发布")))
    edition = ("个人私阅　·　点击标题阅读已提取文字。请勿转发此文件。原文排版、图表和扫描页请查官网。"
               if private else "公开链接版　·　打开标题前往原文。部分站点可能需要浏览器验证。")
    with path.open("x", encoding="utf-8") as f:
        if private:
            path.chmod(0o600)
        f.write(TEMPLATE.replace("%%TITLE%%", title).replace("%%STATS%%", stats)
                .replace("%%NOTE%%", escape(note or raw["fetchedAt"])).replace("%%EDITION%%", edition)
                .replace("%%DATA%%", code))


TEMPLATE = r"""<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer"><title>%%TITLE%% · SignalBrief</title>
<style>
:root{--ink:#152e36;--accent:#06665c;--line:#d9e1df;--muted:#456067}
*{box-sizing:border-box}body{background:#f6f7f3;color:var(--ink);margin:0;font:16px/1.6 system-ui,sans-serif}
main{max-width:1120px;padding:32px 24px;margin:auto}header{border-top:4px solid var(--accent)}
.brand{font:bold 12px/1.5 system-ui;letter-spacing:2px;color:var(--accent);margin:18px 0}
h1{font:700 clamp(26px,4vw,44px)/1.2 Georgia,serif;margin:14px 0}p{margin:7px 0}
.stats{margin:13px 0;font-size:14px}.stats b{font:600 22px Georgia;color:var(--accent)}
.meta,small{color:var(--muted);font-size:13px}nav{padding:16px 0 12px;display:flex;flex-wrap:wrap;gap:9px;position:sticky;top:0;background:#f6f7f3;z-index:1}
input,select,button,.pdf{border:1px solid #afc0bc;border-radius:7px;background:white;color:var(--ink);padding:9px;font:inherit;font-size:14px;max-width:100%}
button,.pdf{cursor:pointer}input{flex:1;min-width:160px}
:is(button,a,select,input):focus-visible{outline:3px solid #3a9688}
button:hover,.pdf:hover{background:#e7f6f0}
#summary{margin:4px 0 12px;font-size:14px;color:var(--accent)}
.row{background:white;border-top:1px solid var(--line);padding:16px 18px;display:grid;grid-template-columns:1fr auto;gap:16px;align-items:center}
.row:hover{background:#fcfefa}.row:first-child{border-top:2px solid var(--accent)}
a,.title{color:var(--accent);text-decoration:none}.title{font:600 18px/1.45 Georgia,serif;overflow-wrap:anywhere;display:block;padding:0;background:none;text-align:left;border:none;margin:4px 0}
.title:hover,a:hover{text-decoration:underline}.pdf{display:inline-block;font-weight:600;color:var(--accent);min-width:60px;text-align:center}
.badge{font-size:12px;padding:2px 7px;border-radius:4px;color:#37514e;background:#edf2ee;margin-right:8px}.current,.week_date{color:#fff;background:#086e62}
dialog{max-width:860px;width:96vw;border:none;border-radius:12px;padding:0;color:var(--ink);max-height:92vh}
dialog::backdrop{background:#092125ac}.topline{display:flex;gap:20px;align-items:center;position:sticky;top:0;background:#fff;padding:12px 5%;border-bottom:1px solid var(--line)}
.topline button{margin-left:auto}article{padding:2% 6% 7%;overflow-wrap:anywhere}
h2{font:600 25px/1.35 Georgia,serif;margin:6px 0 14px}#body{font:18px/1.8 Georgia,serif;white-space:pre-wrap;margin:20px 0;tab-size:2}
@media(max-width:700px){main{padding:16px 12px}nav{position:static}nav>*{flex:1 1 44%}nav input{flex-basis:100%}.row{padding:12px;gap:6px}.stats{line-height:2}.title{font-size:17px}#body{font-size:16px}}
</style></head><body><main>
<header><div class="brand">SIGNALBRIEF　 /　 RESEARCH</div><h1>%%TITLE%%</h1>
<p class="stats">%%STATS%%</p><p class="meta">%%NOTE%%</p><p class="meta">%%EDITION%%</p>
<p class="meta">周度采集回溯 168 小时。仅标日期的文章按北京时间当天和此前 6 个日历日计算。更早的文章、修订旧文、仅标月份和存档分列。研究分类由程序初筛，PDF 篇数按实际读到的载体统计。</p></header>
<nav><input id="q" type="search" placeholder="搜索机构或标题" aria-label="搜索机构或标题">
<select id="org" aria-label="机构"><option value="">全部机构</option></select>
<select id="time" aria-label="发表时段"><option value="">全部时段</option><option value="recent">近七天</option><option value="current">窗口内 · 有时刻</option><option value="week_date">周内 · 仅日期</option><option value="background">背景与修订</option><option value="archive">往期和月度</option><option value="repository">出版存档</option></select>
<select id="kind" aria-label="类型"><option value="">全部类型</option><option value="pdf">仅 PDF</option><option value="research">研究类</option><option value="analysis">分析与评论</option><option value="review">书评</option></select>
<button id="clear">重置</button></nav>
<div id="summary" aria-live="polite"></div><div id="list"></div>
<noscript>请下载到本机并用浏览器打开，筛选功能需要 JavaScript。</noscript>
</main><dialog id="reader"><div class="topline"><a id="source" target="_blank" rel="noopener noreferrer">原始出处 ↗</a>
<a id="paper" target="_blank" rel="noopener noreferrer">查看 PDF ↗</a><button id="close">关闭</button></div>
<article><h2 id="heading"></h2><p class="meta" id="by"></p><div id="body"></div></article></dialog>
<script type="application/json" id="data">%%DATA%%</script>
<script>
const $=id=>document.getElementById(id),docs=JSON.parse($('data').textContent);
const names=new Map(docs.map(d=>[d.domain,d.institution]));
const periods={current:'窗口内 · 有时刻',week_date:'周内 · 仅日期',background:'背景与修订',archive:'往期或月度',repository:'出版存档'};
const types={research:'研究类',analysis:'分析与评论',review:'书评'};
for(const [domain,label] of [...names].sort((a,b)=>a[1].localeCompare(b[1],"zh"))){
 $('org').add(new Option(label+' · '+docs.filter(d=>d.domain===domain).length,domain))}
function node(tag,txt='',cl=''){const el=document.createElement(tag);el.textContent=txt;el.className=cl;return el}
function link(href,title,cl){const a=node('a',title,cl);a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a}
function openDoc(d){
 $('heading').textContent=d.title;
 $('by').textContent=[d.institution,d.project,d.author,d.publishedAt.slice(0,10),periods[d.window],d.bodyType.toUpperCase(),d.text.length.toLocaleString()+' 字符'].filter(Boolean).join(' · ');
 $('body').textContent=d.text;$('source').href=d.link;$('paper').hidden=!d.pdf;
 if(d.pdf)$('paper').href=d.pdf;else $('paper').removeAttribute('href');
 $('reader').showModal();$('reader').scrollTop=0;
}
function paint(){
 const q=$('q').value.toLowerCase().trim(),org=$('org').value,t=$('time').value,k=$('kind').value;
 const selected=docs.filter(d=>(!org||org===d.domain)&&(!t||(t==='recent'?['current','week_date'].includes(d.window):d.window===t))&&(!k||d.kind===k||d.bodyType===k)&&[d.institution,d.domain,d.title,d.project,d.author||'',d.text||''].join(' ').toLowerCase().includes(q));
 $('summary').textContent=selected.length?'显示 '+new Set(selected.map(d=>d.domain)).size+' 家机构的 '+selected.length+' 篇，其中 PDF '+selected.filter(d=>d.bodyType==='pdf').length+' 篇':'未找到相符的原文，可更换条件或重置。';
 const part=document.createDocumentFragment();
 for(const d of selected){
  const row=node('section','','row'),detail=node('div'),m=node('div','','meta');
  m.append(node('span',periods[d.window],'badge '+d.window),document.createTextNode([d.publishedAt.slice(0,10),d.institution,d.project].filter(Boolean).join(' · ')));
  const h=d.text?node('button',d.title,'title'):link(d.link,d.title,'title');
  if(d.text)h.onclick=()=>openDoc(d);
  detail.append(m,h,node('small',[types[d.kind],d.via==='publisher-feed'?'官方全文订阅':d.via==='deposit'?'核验存档':d.window==='repository'?d.via.toUpperCase()+' 研究库':d.domain,d.author||''].filter(Boolean).join(' · ')));
  row.append(detail,link(d.pdf||d.link,d.pdf?'PDF ↗':'原文 ↗','pdf'));part.append(row)
 }
 $('list').replaceChildren(part);
}
for(const id of ['q','org','time','kind'])$(id).oninput=paint;
$('clear').onclick=()=>{for(const id of ['q','org','time','kind'])$(id).value='';paint()};
$('close').onclick=()=>$('reader').close();paint()
</script></body></html>"""


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--private-text", action="store_true", help="Include extracted prose. Never share this output.")
    opts = cli.parse_args()
    export(json.loads(opts.raw.read_text(encoding="utf-8")), opts.out, opts.private_text)

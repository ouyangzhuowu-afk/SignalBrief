## 定位脚本目录

按以下优先级定位 `scripts/fetch_briefing.py` 与 `config/rss_sources.json`：
1. 当前技能目录自身（与本 `SKILL.md` 同级的 `scripts/` 与 `config/`）；
2. 当前工作区根目录下的 `scripts/` 与 `config/`。

## 公开采集

`--rss-only` 不会排除附加 RSS。仅公开源任务使用独立目录中的公开配置副本，确保同目录无 rss_sources.local.json，且采集进程不继承 SIGNALBRIEF_LOCAL_RSS_CONFIG。下方命令的 --rss-config 指向该副本。

### 1. 采集过去 24 小时全球 50 个可靠信息源
在终端执行纯 Python 标准库脚本（无需 `pip install` 任何依赖，默认纯公开可靠信息源模式）：

```bash
python <SKILL_OR_REPO_DIR>/scripts/fetch_briefing.py --hours 24 --rss-only --rss-config <ISOLATED_PUBLIC_CONFIG_DIR>/rss_sources.json --out <OUTPUT_DIR>/.latest_raw.json
```

> - Windows 终端执行前请设置 UTF-8：`$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); $env:PYTHONUTF8 = "1"`。
> - `<OUTPUT_DIR>` 默认使用 `~/Documents/SignalBrief`（或当前仓库的 `outputs/`）。
> - 仅当用户明确要求“同时读取我自己的本机微信”且本机已配置 WeFlow 时，才去掉 `--rss-only`。

### 2. 读取原始聚合数据
读取刚生成的 `.latest_raw.json`（包含 `rssFeeds` 50 源长摘要、活跃源数、文章数与临时错误列表）。


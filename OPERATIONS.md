# SignalBrief 双刊交接

按北京时间运行。主刊《每日信号简报》检查 50 个公开来源和 [25 个免登录公众号](config/rss_sources.wechat.json)。智库刊《全球智库观察》只使用 [27 家智库](config/think_tanks.json) 的研究。两刊分别投递。

## 每天的处理顺序

1. 09:40，负责编辑的 Mac 在 Codex 定时任务中运行 `scripts/daily.py`，按采集开始时刻回溯 24 小时。主机需唤醒、联网，Codex 及 Google Drive 和 GitHub 连接需可用。首次启用或迁移时核对当地时区。仅拉取已配置的公开源，不需要微信登录。
2. 先用主刊的同一批数据生成公众号候选文件。原导出脚本的 `select` 负责清洗原文链接、校验时间、去重，只保留标题、链接、日期和摘要。校验每个号的公开标识，25 个都读取成功且有新增原文链接时，才通过 Drive 连接器原位替换共享文件夹中的 `wechat-latest.json`。上传前复核文件 ID、父目录和 SHA256，写入后核对大小和 SHA256。失败、无新增、旧文件异常或出现并发修改时保持原样。不要公开原始数据。若单源失败，主刊仍可使用本轮核验成功的来源，覆盖说明须列出缺失。使用共享文件时先检查 exportedAt，再检查每篇的 publishedAt，过期或未来文章不进入本期。
3. 两刊均按四栏写成完整中文稿。首行含刊名和当日日期。先列采集区间和实际覆盖，再以「核心事实与数据」「为什么值得关注」「来源」展开今日必看。交叉核实、分清事实与判断、写明依据与局限。长文要写核心论点。智库索引先核对机构官网原文，排除活动、书店、募捐等。不能根据标题补写结论。文末或段后用可点击的来源名供核对，正文应足以单独阅读。
4. 以 `scripts/check_edition.py` 验收两稿，按已有公开归档惯例将两份最终 Markdown 一次提交至 main 的 `outputs/YYYY-MM-DD.md` 和 `outputs/think-tanks/YYYY-MM-DD.md`。禁交原始 JSON、名单、邮箱、授权码、共享文件标识和私人文档。
5. 成稿提交触发 [投递工作流](.github/workflows/daily-briefing.yml)。10:00 前先等待。另设 10:00 的定时检查防止漏触发，GitHub 排队可能延后。若缺稿，仅在有模型配置时尝试生成。缺少可用成稿或校验不通过则停止，不发送链接清单。
6. 同一并发组串行运行，发送前写入 `outputs/.delivery-date`。这是防重记录，投递是否成功还需查 SMTP 日志。若发送异常，先核对哪一刊已被邮件服务器接受，切勿直接清除记录或重发两刊。主刊自动过滤只订智库刊的读者，其他订阅人沿用密送名单。更改名单只在仓库私密配置中操作。旧 Windows 定时任务须保持停用。

## 检查和交接

- 日常查看 [Actions](https://github.com/ouyangzhuowu-afk/SignalBrief/actions) 的来源统计、稿件和发送步骤。手动运行保留 `check_only` 勾选，仅检查收件人数和来源，不投递。配置或程序变动还会触发独立的只读测试。
- 核对共享文件是否为原链接。没变化时先查本轮结果是否为 UNCHANGED。公众号采集失败时查哪个源不可用，禁止用部分数据或空数组覆盖旧版。不要把过期数据重复算成新增。
- 更换编辑电脑时，先确保新设备能读取两个连接器、查验旧文件、调用 Python 3.12 和生成两刊，再切换唯一的本地定时任务。GitHub 仓库本身不含 Drive 授权和本地定时设置。没有对应权限时联系仓库管理员，不传递个人密钥。

## 本地演练

在仓库目录执行以下命令。临时输出放在仓库外。设置 MIRROR 为原文件镜像绝对路径，DRIVE_SHA256 来自当次 Drive 元数据。此命令只准备候选文件。

```bash
python3 -B -m unittest discover -s tests -v
tempdir=$(mktemp -d)
today=$(TZ=Asia/Shanghai date +%F)
python3 -B scripts/daily.py --date "$today" --hours 24 --output "$tempdir/briefs"
python3 -B scripts/wechat_public.py --baseline "$MIRROR" --expected-sha256 "$DRIVE_SHA256" --from-daily "$tempdir/briefs/daily.json"
```

采集目录下的链接摘要供排查用。只把编辑完成的两份稿件交给校验程序。

```bash
python3 -B scripts/check_edition.py daily "$today" "$DAILY_MD"
python3 -B scripts/check_edition.py think "$today" "$THINK_MD"
```

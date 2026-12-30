# SignalBrief 双刊交接

按北京时间运行。主刊《每日信号简报》检查 50 个公开来源和 [25 个免登录公众号](config/rss_sources.wechat.json)。智库刊《全球智库观察》只使用 [27 家智库](config/think_tanks.json) 的研究。两刊分别投递。

## 每天的处理顺序

1. 09:40 由 ChatGPT 云端定时任务在独立工作区读取 GitHub 的 main，运行 `scripts/daily.py` 并按采集开始时间回溯 24 小时。仅采集配置中的公开来源，不需要登录微信。编辑与 Drive 同步通过云端任务完成，原 Mac 的本地计划和 Windows 的旧任务保持停用。
2. 先用主刊的同一批数据生成公众号候选文件。原导出脚本的 `select` 负责清洗原文链接、校验时间、去重，只保留标题、链接、日期和摘要。校验每个号的公开标识，25 个都读取成功且有新增原文链接时，才通过 Drive 连接器原位替换共享文件夹中的 `wechat-latest.json`。上传前复核文件 ID、父目录和 SHA256，写入后核对大小和 SHA256。失败、无新增、旧文件异常或出现并发修改时保持原样。不要公开原始数据。若单源失败，主刊仍可使用本轮核验成功的来源，覆盖说明须列出缺失。使用共享文件时先检查 exportedAt，再检查每篇的 publishedAt，过期或未来文章不进入本期。
3. 两刊均按四栏写成完整中文稿。首行含刊名和当日日期。先列采集区间和实际覆盖，再以「核心事实与数据」「为什么值得关注」「来源」展开今日必看。交叉核实、分清事实与判断、写明依据与局限。长文要写核心论点。智库索引先核对机构官网原文，排除活动、书店、募捐等。不能根据标题补写结论。文末或段后用可点击的来源名供核对，正文应足以单独阅读。
4. 以 `scripts/check_edition.py` 验收两稿，按已有公开归档惯例将两份最终 Markdown 一次提交至 main 的 `outputs/YYYY-MM-DD.md` 和 `outputs/think-tanks/YYYY-MM-DD.md`。禁交原始 JSON、名单、邮箱、授权码、共享文件标识和私人文档。
5. 成稿提交触发 [投递工作流](.github/workflows/daily-briefing.yml)。10:00 前先等待。另设 10:00 的定时检查防止漏触发，GitHub 排队可能延后。若缺稿，仅在有模型配置时尝试生成。缺少可用成稿或校验不通过则停止，不发送链接清单。
6. 同一并发组串行运行，发送前写入 `outputs/.delivery-date`。这是防重记录，投递是否成功还需查 SMTP 日志。若发送异常，先核对哪一刊已被邮件服务器接受，切勿直接清除记录或重发两刊。主刊自动过滤只订智库刊的读者，其他订阅人沿用密送名单。更改名单只在仓库私密配置中操作。旧 Windows 定时任务须保持停用。

## 检查和交接

- 日常查看 [Actions](https://github.com/ouyangzhuowu-afk/SignalBrief/actions) 的来源统计、稿件和发送步骤。手动运行保留 `check_only` 勾选，仅检查收件人数和来源，不投递。配置或程序变动还会触发独立的只读测试。
- 核对共享文件是否为原链接。没变化时先查本轮结果是否为 UNCHANGED。公众号采集失败时查哪个源不可用，禁止用部分数据或空数组覆盖旧版。不要把过期数据重复算成新增。
- 云端定时任务属于创建它的个人账号，依赖该账号的使用额度、联网运行环境、GitHub 和 Google Drive 连接。共享 Drive 文件夹不会自动移交定时任务。接手时应先确认运行权限，做一次不发布、不投递的检查，再安排唯一的正式执行者。请勿分享个人登录或 API 密钥。
- **检查顺序**　先看云端定时任务最近一次运行记录，查看是否卡在权限审批或连接失效。再看 Drive 的原文件校验结果及 GitHub 的两份当日归档，最后看 Actions 中两刊各自的发送结果。已预留投递或已有成稿时不要再提交同名文件。没有可用模型时，投递任务无法独自完成深度编辑。
- 使用现有账号额度和公开仓库的标准托管运行器。没有为日常编辑另外购买模型 API、开通收费服务器或把云盘凭据放进仓库。用量受服务商和账号限额约束。云端定时任务和连接器的私有配置不会随仓库复制。

## 隔离演练

在仓库目录执行以下命令。临时输出放在仓库外。从 Drive 下载经校验的原件，设置 MIRROR 为临时副本绝对路径，DRIVE_SHA256 来自当次 Drive 元数据。此命令只准备候选文件。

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

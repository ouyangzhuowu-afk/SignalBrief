# SignalBrief 公众号同步

由采集端继续维护微信登录。只分享双方有权使用的公开文章摘要。共享目录只邀请指定协作者并允许编辑。不要共享整个项目、微信登录信息、原始 JSON 或本地配置。

## 采集端

1. 接受 OneDrive 邀请，将 SignalBrief-Exchange 添加到自己的 OneDrive 并确认本地可写。
2. 在原有 SignalBrief 仓库根目录运行以下命令。仅取新脚本，不需要切换当前分支。假设 origin 指向 ouyangzhuowu-afk/SignalBrief。

```sh
git fetch origin codex/onedrive-brief-exchange
git restore --source=FETCH_HEAD -- scripts/brief_exchange.py
```

3. 在原有公众号采集成功后增加以下一步。使用实际的原始文件路径。Windows 上默认使用 OneDrive 环境变量，其他系统或不同路径请追加 --folder "共享目录的完整路径"。

```sh
python scripts/brief_exchange.py export --raw outputs/.latest_raw.json
```

如果没有保留原始 JSON，但已配置 config/rss_sources.local.json 中的 wechat_mp 订阅，可改用以下命令读取该 RSS。两种方式任选一种。

```sh
python scripts/brief_exchange.py collect
```

建议在北京时间 08:45 前完成，等待 OneDrive 同步。首次检查 wechat-latest.json，确认只包含允许共享的公众号名、标题、发布时间、摘要及文章链接和必要的统计字段。公开文件夹和 Git 仓库均不可用作交换目录。确认允许将这些材料用于接收端的云端模型处理。

## 接收端

已配置的桌面任务在每天 09:00 读取快照。手动测试可使用以下命令，目标应为本地日报采集文件的副本。

```sh
python scripts/brief_exchange.py merge --raw daily.json
```

导入按文章发布时间取过去 24 小时，按规范化微信链接去重。空导出不覆盖上次快照。快照超过 24 小时或不存在时仅处理公开源。登录状态及续期仍由采集端负责。

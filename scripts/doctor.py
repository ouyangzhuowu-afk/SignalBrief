"""SignalBrief 一键环境与数据源健康体检工具。"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)


def _ok(msg: str) -> None:
    print(f"  [OK]   {msg}")


def _warn(msg: str) -> None:
    print(f"  [WARN] {msg}")


def _fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def main() -> int:
    parser = argparse.ArgumentParser(description="SignalBrief environment & feed health checker.")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Skip live RSS network probe (check local config & binaries only).",
    )
    parser.add_argument(
        "--rss-only",
        action="store_true",
        help="Check pure RSS mode only (skip optional WeChat/WeFlow checks).",
    )
    args = parser.parse_args()

    print("=== SignalBrief Doctor ===")
    py_ver = sys.version.split()[0]
    _ok(f"Python {py_ver} on {platform.system()} {platform.release()}")

    # 1. Check RSS config
    rss_candidates = [
        os.path.join(SCRIPT_DIR, "rss_sources.json"),
        os.path.join(os.path.dirname(SCRIPT_DIR), "config", "rss_sources.json"),
    ]
    rss_path = next((p for p in rss_candidates if os.path.exists(p)), None)
    if rss_path:
        with open(rss_path, "r", encoding="utf-8") as f:
            feeds = json.load(f).get("feeds", [])
        _ok(f"RSS 配置就绪: {len(feeds)} 个源 ({rss_path})")
    else:
        _fail("未找到 rss_sources.json")
        feeds = []

    # 2. Check QQ Mail config
    if os.environ.get("QQMAIL_EMAIL") and os.environ.get("QQMAIL_AUTH_CODE"):
        _ok("QQ 邮箱推送已通过环境变量配置")
    else:
        mail_candidates = [
            os.path.join(SCRIPT_DIR, "qqmail_config.json"),
            os.path.join(os.path.dirname(SCRIPT_DIR), "config", "qqmail_config.json"),
        ]
        mail_path = next((p for p in mail_candidates if os.path.exists(p)), None)
        if mail_path:
            try:
                with open(mail_path, "r", encoding="utf-8") as f:
                    mc = json.load(f)
                email = (mc.get("email") or "").strip()
                code = (mc.get("auth_code") or "").strip()
                if email and code and "YOUR_" not in code and "your_" not in email:
                    _ok(f"QQ 邮箱配置已填妥 ({email})")
                else:
                    _warn(f"qqmail_config.json 仍是模板占位符，请填入真实邮箱与授权码 ({mail_path})")
            except Exception as exc:
                _fail(f"qqmail_config.json 解析失败: {exc}")
        else:
            _warn("未检测到 qqmail_config.json（仅归档本地，不发邮件）")

    # 3. Check WeChat / WeFlow (Windows optional enhancement)
    if args.rss_only:
        _ok("运行模式：纯可靠信息源（已跳过可选微信/WeFlow 检查）")
    elif platform.system() == "Windows":
        try:
            import weflow_ensure as we

            if os.path.exists(we.WEFLOW_EXE):
                _ok(f"WeFlow-Lite 已安装 ({we.WEFLOW_EXE})")
            else:
                _warn(f"未检测到 WeFlow-Lite（可选；缺失时自动降级纯 RSS 模式）")

            if we.is_wechat_running():
                _ok("PC 微信（Weixin.exe）正在运行")
            else:
                _warn("PC 微信当前未运行（10 点跑简报时若未开微信，将自动降级纯 RSS 模式）")

            try:
                we.load_first_token()
                _ok("已在 mcp_config.json 中找到 WeFlow Bearer Token")
            except Exception:
                _warn("未在 mcp_config.json 中找到 WeFlow Token（仅影响微信采集）")
        except Exception as exc:
            _warn(f"WeFlow 检测跳过: {exc}")
    else:
        _ok("非 Windows 环境：自动运行纯 RSS 云端/独立模式")

    # 4. Optional live RSS probe
    if not args.quick and rss_path:
        print("\n--- 正在实测全部 RSS 源（过去 24 小时）---")
        import fetch_briefing as fb

        fb.RSS_CONFIG_PATH = rss_path
        res, errs, total = fb.fetch_rss_feeds(24.0)
        total_articles = sum(x["count"] for x in res)
        _ok(f"RSS 实测完成: {len(res)}/{total} 个活跃源，共 {total_articles} 篇文章，失败 {len(errs)} 个")
        for err in errs:
            _warn(f"抓取失败: {err.get('source')} -> {err.get('error')}")

    print("\n体检结束。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

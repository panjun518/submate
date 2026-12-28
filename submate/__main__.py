"""CLI + tiny web UI for submate. Stdlib only."""
from __future__ import annotations

import argparse
import html
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .core import apply_matches, build_report, list_pool, plan_matches, scan_library, shooter_download

MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", "/media"))
POOL_DIR = Path(os.environ["SUB_POOL_DIR"]) if os.environ.get("SUB_POOL_DIR") else None


def cmd_scan(args) -> int:
    report = build_report(Path(args.media), Path(args.pool) if args.pool else None)
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"媒体总数 {report['total_media']}，已有中字 {report['with_zh_sub']}，"
          f"缺中字 {len(report['missing_zh_sub'])}，字幕池 {report['pool_subtitles']}，"
          f"可匹配 {len(report['planned_matches'])}")
    for p in report["missing_zh_sub"]:
        print("缺字幕:", p)
    for m in report["planned_matches"]:
        print(f"可匹配({m['score']}): {m['subtitle']} -> {m['target']}")
    if args.apply:
        items = scan_library(Path(args.media))
        matches = plan_matches(items, list_pool(Path(args.pool) if args.pool else None))
        for r in apply_matches(matches):
            print(r["status"], r["target"])
    if args.shooter:
        for item in scan_library(Path(args.media)):
            if item.has_zh_sub or item.path.suffix.lower() in (".strm", ".cas"):
                continue
            try:
                got = shooter_download(item.path)
                print("shooter", item.path.name, "->", got or "无结果")
            except Exception as e:  # network/source failure must not crash the run
                print("shooter 失败", item.path.name, e)
    return 0


def render_page(report: dict, message: str = "") -> bytes:
    missing = "".join(f"<li>{html.escape(p)}</li>" for p in report["missing_zh_sub"]) or "<li>无</li>"
    planned = "".join(
        f"<li>{html.escape(m['subtitle'])} → {html.escape(m['target'])}（{m['score']}）</li>"
        for m in report["planned_matches"]) or "<li>无</li>"
    page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>submate 字幕管家</title><style>body{{font-family:sans-serif;max-width:900px;margin:2em auto;padding:0 1em}}
.card{{border:1px solid #ddd;border-radius:8px;padding:1em;margin:1em 0}}button{{padding:.6em 1.4em;font-size:1em}}</style></head>
<body><h1>submate 字幕管家</h1><p>{html.escape(message)}</p>
<div class="card">媒体总数 <b>{report['total_media']}</b> · 已有中字 <b>{report['with_zh_sub']}</b> ·
缺中字 <b>{len(report['missing_zh_sub'])}</b> · 字幕池 <b>{report['pool_subtitles']}</b> ·
可匹配 <b>{len(report['planned_matches'])}</b></div>
<form method="post" action="/apply"><button type="submit">一键补齐可匹配字幕（不覆盖已有文件）</button></form>
<div class="card"><h2>可匹配</h2><ul>{planned}</ul></div>
<div class="card"><h2>缺中文字幕</h2><ul>{missing}</ul></div>
<p>远程代部署 / 优先答疑：<a href="https://afdian.com/a/tianjian">爱发电主页</a></p>
</body></html>"""
    return page.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_response(404); self.end_headers(); return
        body = render_page(build_report(MEDIA_DIR, POOL_DIR))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        parse_qs(self.rfile.read(length).decode() if length else "")
        msg = ""
        if self.path == "/apply":
            matches = plan_matches(scan_library(MEDIA_DIR), list_pool(POOL_DIR))
            results = apply_matches(matches)
            msg = f"已写入 {sum(1 for r in results if r['status']=='written')} 个字幕，跳过 {sum(1 for r in results if r['status']!='written')} 个。"
        body = render_page(build_report(MEDIA_DIR, POOL_DIR), msg)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="submate", description="影视库中文字幕管家")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="扫描缺字幕并匹配字幕池")
    s.add_argument("--media", default=str(MEDIA_DIR))
    s.add_argument("--pool", default=str(POOL_DIR) if POOL_DIR else None)
    s.add_argument("--apply", action="store_true", help="把匹配字幕写入媒体目录")
    s.add_argument("--shooter", action="store_true", help="对本地视频文件尝试射手网下载")
    s.add_argument("--json", help="报告输出 JSON 路径")
    s.set_defaults(fn=cmd_scan)
    w = sub.add_parser("serve", help="启动 Web 界面")
    w.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    w.set_defaults(fn=lambda a: (print(f"submate http://0.0.0.0:{a.port} media={MEDIA_DIR} pool={POOL_DIR}"),
                                 HTTPServer(("0.0.0.0", a.port), Handler).serve_forever(), 0)[2])
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

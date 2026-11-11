# -*- coding: utf-8 -*-
"""从 SVG 单一 owner 生成 A3 海报的浏览器打印版 HTML。

用法：python build_poster.py
改文案请改 史官_海报_A3.svg，然后重跑本脚本；不要直接改 HTML。
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SVG = HERE / "史官_海报_A3.svg"
HTML = HERE / "史官_海报_A3.html"

raw = SVG.read_text(encoding="utf-8")
root = ET.fromstring(raw)  # XML 合法性在这里就会报错，不靠肉眼

assert root.attrib.get("width") == "420mm", "宽度不是 A3 420mm"
assert root.attrib.get("height") == "297mm", "高度不是 A3 297mm"
assert root.attrib.get("viewBox") == "0 0 420 297", "viewBox 与 mm 不一一对应"

# 送入印厂前必查：占位符还在（说明用户没填完），此处只提醒不阻断
pending = raw.count("【待填") + raw.count("【待确认")

svg_body = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", raw).strip()

page = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>史官 · A3 项目海报（420×297mm）</title>
<style>
  @page { size: A3 landscape; margin: 0; }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: #EDEAE2; }
  body { font-family: "Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", sans-serif; }
  .tip {
    max-width: 420mm; margin: 16px auto 12px; padding: 10px 16px;
    background: #fff; border: 1px solid #DCD5C4; border-left: 4px solid #B33A2B;
    font-size: 13px; line-height: 1.75; color: #6B665C;
  }
  .tip b { color: #1C1B19; }
  .sheet { width: 420mm; height: 297mm; margin: 0 auto 24px; box-shadow: 0 4px 24px rgba(0,0,0,.14); }
  .sheet svg { display: block; width: 420mm; height: 297mm; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  @media print {
    html, body { background: #fff; }
    .tip { display: none; }
    .sheet { margin: 0; box-shadow: none; }
  }
</style>
</head>
<body>
<div class="tip">
  <b>打印 / 导出 PDF：</b>纸张选 <b>A3 横向</b>、缩放 <b>100%（实际大小）</b>、边距<b>无</b>、
  务必勾选<b>「背景图形」</b>。导出后用阅读器核对页面尺寸为 420 × 297 mm。<br>
  <b>送印：</b>优先直接交同目录的 <b>史官_海报_A3.svg</b>（矢量，含 3mm 出血方案）；
  浏览器导出的 PDF 不带出血。详见 README_送印说明.md。<br>
  <b>注意：</b>本页由 SVG 自动生成，改文案请改 SVG 后重跑 build_poster.py。
</div>
<div class="sheet">
__SVG__
</div>
</body>
</html>
"""

HTML.write_text(page.replace("__SVG__", svg_body), encoding="utf-8")
print("OK  %s  (%d bytes)" % (HTML.name, HTML.stat().st_size))
print("SVG XML 合法 / width=420mm height=297mm viewBox=0 0 420 297")
print("占位符计数 = %d（>0 表示团队/赛道信息尚未填写，送印前必须替换）" % pending)

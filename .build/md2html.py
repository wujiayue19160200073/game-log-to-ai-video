# -*- coding: utf-8 -*-
"""极简 Markdown -> HTML 转换器（仅覆盖本项目文档用到的语法）"""
import re, sys, html, io

TAG_MAP = [
    (r'\[事实·高可信\]', ('t-blue', '事实·高可信')),
    (r'\[事实·本轮实测\]', ('t-blue', '事实·本轮实测')),
    (r'\[事实·官方文档\]', ('t-blue', '事实·官方文档')),
    (r'\[事实·官方域名\]', ('t-blue', '事实·官方域名')),
    (r'\[事实·法规原文\]', ('t-blue', '事实·法规原文')),
    (r'\[事实·平台规则\]', ('t-blue', '事实·平台规则')),
    (r'\[事实·法院裁判\]', ('t-blue', '事实·法院裁判')),
    (r'\[事实·本轮回源\]', ('t-blue', '事实·本轮回源')),
    (r'\[事实\]', ('t-blue', '事实')),
    (r'\[推断·非法律定性\]', ('t-purple', '推断·非法律定性')),
    (r'\[推断\]', ('t-purple', '推断')),
    (r'\[待验证·中可信\]', ('t-amber', '待验证')),
    (r'\[待验证·已剔除\]', ('t-amber', '待验证·已剔除')),
    (r'\[待验证\]', ('t-amber', '待验证')),
    (r'\[未知·需实测\]', ('t-red', '未知·需实测')),
    (r'\[未知·待确认\]', ('t-red', '未知·待确认')),
    (r'\[未查到\]', ('t-red', '未查到')),
    (r'\[未知\]', ('t-red', '未知')),
]

def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    for pat, (cls, label) in TAG_MAP:
        text = re.sub(pat, '<span class="tag %s">%s</span>' % (cls, label), text)
    return text

SEP_RE = re.compile(r'^\s*\|?[\s:\-\|]+\|[\s:\-\|]*$')

def is_table_start(lines, i):
    if '|' not in lines[i]:
        return False
    if i + 1 >= len(lines):
        return False
    nxt = lines[i + 1]
    return ('-' in nxt) and bool(SEP_RE.match(nxt)) and ('|' in nxt)

def split_row(row):
    row = row.strip()
    if row.startswith('|'):
        row = row[1:]
    if row.endswith('|'):
        row = row[:-1]
    return [c.strip() for c in row.split('|')]

def convert(md):
    lines = md.replace('\r\n', '\n').split('\n')
    out = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()

        # 代码块
        if s.startswith('```'):
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith('```'):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append('<pre><code>' + html.escape('\n'.join(buf)) + '</code></pre>')
            continue

        # 空行
        if not s:
            i += 1
            continue

        # 分隔线
        if re.match(r'^---+$', s) and len(s) >= 3:
            out.append('<hr>')
            i += 1
            continue

        # 标题
        m = re.match(r'^(#{1,6})\s+(.*)$', s)
        if m:
            lvl = len(m.group(1))
            out.append('<h%d>%s</h%d>' % (lvl, inline(m.group(2)), lvl))
            i += 1
            continue

        # 表格
        if is_table_start(lines, i):
            header = split_row(lines[i])
            i += 2
            rows = []
            while i < n and '|' in lines[i] and lines[i].strip():
                if re.match(r'^---+$', lines[i].strip()):
                    break
                rows.append(split_row(lines[i]))
                i += 1
            t = ['<div class="tw"><table><thead><tr>']
            for c in header:
                t.append('<th>%s</th>' % inline(c))
            t.append('</tr></thead><tbody>')
            for r in rows:
                t.append('<tr>')
                for c in r:
                    t.append('<td>%s</td>' % inline(c))
                t.append('</tr>')
            t.append('</tbody></table></div>')
            out.append(''.join(t))
            continue

        # 引用
        if s.startswith('>'):
            buf = []
            while i < n and (lines[i].strip().startswith('>') or (not lines[i].strip() and i + 1 < n and lines[i + 1].strip().startswith('>'))):
                t = lines[i].strip()
                t = re.sub(r'^>\s?', '', t)
                buf.append(t)
                i += 1
            out.append('<blockquote>' + convert('\n'.join(buf)) + '</blockquote>')
            continue

        # 列表
        if re.match(r'^[-*]\s+', s):
            items = []
            while i < n and re.match(r'^[-*]\s+', lines[i].strip()):
                items.append(re.sub(r'^[-*]\s+', '', lines[i].strip()))
                i += 1
            out.append('<ul>' + ''.join('<li>%s</li>' % inline(x) for x in items) + '</ul>')
            continue

        if re.match(r'^\d+\.\s+', s):
            items = []
            while i < n and re.match(r'^\d+\.\s+', lines[i].strip()):
                items.append(re.sub(r'^\d+\.\s+', '', lines[i].strip()))
                i += 1
            out.append('<ol>' + ''.join('<li>%s</li>' % inline(x) for x in items) + '</ol>')
            continue

        # 段落
        buf = []
        while i < n and lines[i].strip() and not lines[i].strip().startswith(('#', '>', '```')) and not re.match(r'^[-*]\s+', lines[i].strip()) and not re.match(r'^\d+\.\s+', lines[i].strip()) and not is_table_start(lines, i):
            buf.append(lines[i].strip())
            i += 1
        if buf:
            out.append('<p>' + inline(' '.join(buf)) + '</p>')
    return '\n'.join(out)

TPL = u'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
  :root{--bg:#f7f8fa;--card:#fff;--ink:#1a1d23;--ink2:#4a5060;--ink3:#7b8194;--line:#e3e6ec;
    --red:#c0392b;--redbg:#fdecea;--amber:#c87f0a;--amberbg:#fdf4e3;
    --green:#1e7d5a;--greenbg:#e8f6f0;--blue:#2c5aa0;--bluebg:#eaf1f9;--purple:#6b3fa0;--purplebg:#f0ebf8}
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.78;padding-bottom:80px}
  .wrap{max-width:1000px;margin:0 auto;padding:0 24px}
  header{background:linear-gradient(135deg,#1f2937,#374151);color:#fff;padding:54px 0 44px;margin-bottom:34px}
  header h1{font-size:28px;font-weight:700;letter-spacing:-.5px;margin-bottom:10px;border:none;padding:0;color:#fff}
  header .meta{margin-top:14px;font-size:13px;color:#94a3b8;line-height:1.9}
  h1{font-size:30px;font-weight:750;letter-spacing:-.6px;margin:0 0 18px;padding-bottom:14px;border-bottom:2px solid var(--ink)}
  h2{font-size:21px;font-weight:700;margin:46px 0 16px;padding-bottom:10px;border-bottom:2px solid var(--line)}
  h3{font-size:16.5px;font-weight:700;margin:28px 0 12px;color:var(--ink)}
  h4{font-size:15px;font-weight:700;margin:20px 0 10px;color:var(--ink2)}
  p{margin:13px 0}
  ul,ol{margin:13px 0 13px 24px}
  li{margin:6px 0}
  strong{font-weight:700;color:#111}
  hr{border:none;border-top:1px solid var(--line);margin:36px 0}
  .tw{overflow-x:auto;margin:18px 0;border-radius:10px;border:1px solid var(--line)}
  table{width:100%;border-collapse:collapse;background:var(--card);font-size:13.6px;min-width:560px}
  th{background:#eef0f4;text-align:left;padding:11px 13px;font-weight:700;font-size:12.8px;color:var(--ink2);border-bottom:1px solid var(--line);white-space:nowrap}
  td{padding:10px 13px;border-bottom:1px solid var(--line);vertical-align:top}
  tr:last-child td{border-bottom:none}
  tbody tr:nth-child(even){background:#fafbfc}
  code{background:#eef1f5;padding:1.5px 5px;border-radius:4px;font-family:"SFMono-Regular",Consolas,"Liberation Mono",monospace;font-size:12.8px;color:#b03060}
  pre{background:#1f2937;color:#e2e8f0;padding:20px 22px;border-radius:10px;overflow-x:auto;margin:18px 0;font-size:12.6px;line-height:1.62}
  pre code{background:none;color:inherit;padding:0;font-size:inherit}
  blockquote{background:var(--bluebg);border-left:4px solid var(--blue);padding:16px 20px;border-radius:0 10px 10px 0;margin:18px 0;color:#25456f}
  blockquote p:first-child{margin-top:0}blockquote p:last-child{margin-bottom:0}
  blockquote code{background:#dbe6f5;color:#25456f}
  .tag{display:inline-block;padding:1px 7px;border-radius:20px;font-size:11px;font-weight:700;white-space:nowrap;vertical-align:1px}
  .t-red{background:var(--redbg);color:var(--red)}.t-amber{background:var(--amberbg);color:var(--amber)}
  .t-green{background:var(--greenbg);color:var(--green)}.t-blue{background:var(--bluebg);color:var(--blue)}
  .t-purple{background:var(--purplebg);color:var(--purple)}
  footer{margin-top:60px;padding-top:22px;border-top:1px solid var(--line);font-size:12.5px;color:var(--ink3)}
  @media print{body{background:#fff}header{background:#1f2937 !important;-webkit-print-color-adjust:exact}}
</style>
</head>
<body>
<header><div class="wrap"><h1>__HTITLE__</h1><div class="meta">__HMETA__</div></div></header>
<div class="wrap">
__BODY__
<footer>本文档由「游戏-日志-ai视频-工作流」项目 V4 版本产出。所有量化结论均标注证据级别，<span class="tag t-red">未知</span> 项为需实测项，不作为决策依据。</footer>
</div>
</body>
</html>'''

def build(src, dst, htitle, hmeta):
    md = io.open(src, encoding='utf-8').read()
    # 取第一行做标题，正文去掉 H1
    lines = md.split('\n')
    body_md = md
    if lines and lines[0].startswith('# '):
        body_md = '\n'.join(lines[1:])
    e = convert(body_md)
    e = e.replace('<h2>', '<h2 id="s">', 1) if False else e
    out = TPL.replace('__TITLE__', htitle).replace('__HTITLE__', htitle).replace('__HMETA__', hmeta).replace('__BODY__', e)
    io.open(dst, 'w', encoding='utf-8').write(out)
    print('OK', dst, len(out))

if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])

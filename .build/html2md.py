# -*- coding: utf-8 -*-
"""HTML -> Markdown 反向转换器（用于从 md2html 产物无损还原 .md）

与 md2html.py 的输出格式严格对应：
  <h1..h6>        -> # .. ######
  <p>             -> 段落（空行分隔）
  <ul><li>        -> "- "
  <ol><li>        -> "1. "
  <pre><code>     -> ``` 围栏
  <blockquote>    -> "> "
  <hr>            -> "---"
  <table>         -> 管道表格
  <code>          -> `反引号`
  <strong>        -> **加粗**
  <span class="tag t-xxx">标签</span> -> [标签]
"""
import re
import io
import sys
import html as htmlmod

TAG_BACK = {
    't-blue': ['事实·高可信', '事实'],
    't-purple': ['推断'],
    't-amber': ['待验证·中可信', '待验证'],
    't-red': ['未知·需实测', '未知'],
    't-green': [],
}


def strip_tags_keep_text(s):
    return re.sub(r'<[^>]+>', '', s)


def unescape(s):
    return htmlmod.unescape(s)


def restore_inline(s):
    """把 HTML 行内标记还原为 Markdown 行内标记。

    注意：不做 html.unescape —— 源 md 中的字面量 '<1.3%' 在 HTML 里是 '&lt;1.3%'，
    若先 unescape 再由 md2html 重新 escape，'<' 会被转义两次（&amp;lt;）。
    这里只还原标签本身，实体保持原样，交由 md2html 单次转义。
    """
    # span class="tag t-xxx">文本</span>  ->  [文本]
    def tag_sub(m):
        return '[%s]' % m.group(2)
    s = re.sub(r'<span class="tag (t-[a-z]+)">(.*?)</span>', tag_sub, s, flags=re.S)
    # <code>xxx</code> -> `xxx`
    # ⚠️ 若 code 内容本身以反引号开头（或含反引号），直接包裹会产生 "``xxx" 这类不平衡标记。
    #   处理方式：内容首尾有反引号时改用双反引号包裹（Markdown 合法写法）。
    def code_sub(m):
        inner = m.group(1)
        if '`' in inner:
            return '``' + inner + '``'
        return '`' + inner + '`'
    s = re.sub(r'<code>(.*?)</code>', code_sub, s, flags=re.S)
    # <strong>xxx</strong> -> **xxx**
    s = re.sub(r'<strong>(.*?)</strong>', lambda m: '**' + m.group(1) + '**', s, flags=re.S)
    # <em> -> *
    s = re.sub(r'<em>(.*?)</em>', lambda m: '*' + m.group(1) + '*', s, flags=re.S)
    # 把 HTML 实体还原成字面量，让 md2html 重新 escape 一次（否则会双重转义）。
    # 只处理 md2html 会转义的三个：& < >
    # &amp; 需还原为 '&'，但顺序很重要：先还原 &lt;/&gt;/&quot;，
    # 再把 &amp; 还原为 '&'（源 md 里的 URL 查询串本来就带 &）。
    s = s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
    s = s.replace('&amp;', '&')
    return s


def cell_text(html):
    """提取单元格内的 Markdown 文本（去掉内部块级结构，保留行内）。"""
    t = html
    # 单元格内理论上只有行内标记；若出现 <br> 视为空格
    t = t.replace('<br>', ' ').replace('<br/>', ' ').replace('<br />', ' ')
    t = restore_inline(t)
    return t.strip()


def convert_table(tbl_html):
    """HTML 表格 -> Markdown 管道表格"""
    rows = []
    header = None
    for m in re.finditer(r'<tr>(.*?)</tr>', tbl_html, re.S):
        tr = m.group(1)
        cells = re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)
        vals = [cell_text(c) for c in cells]
        if header is None and '<th' in tr:
            header = vals
        else:
            rows.append(vals)
    if header is None:
        return ''
    out = ['| ' + ' | '.join(header) + ' |']
    out.append('|' + '|'.join(['---'] * len(header)) + '|')
    for r in rows:
        out.append('| ' + ' | '.join(r) + ' |')
    return '\n'.join(out)


def convert_body(h):
    """把 <div class="wrap"> 内的一段 HTML 转成 Markdown 块序列。"""
    blocks = []
    i = 0
    n = len(h)
    while i < n:
        # 跳过纯空白
        if h[i].isspace():
            i += 1
            continue
        # 表格
        m = re.compile(r'<div class="tw"><table>(.*?)</table></div>', re.S).match(h, i)
        if m:
            blocks.append(convert_table(m.group(1)))
            i = m.end()
            continue
        # 引用块（可能嵌套）
        if h.startswith('<blockquote>', i):
            depth = 0
            j = i
            while j < n:
                if h.startswith('<blockquote>', j):
                    depth += 1
                    j += len('<blockquote>')
                elif h.startswith('</blockquote>', j):
                    depth -= 1
                    j += len('</blockquote>')
                    if depth == 0:
                        break
                else:
                    j += 1
            inner = h[i + len('<blockquote>'):j - len('</blockquote>')]
            inner_md = convert_body(inner)
            quoted = '\n'.join(('> ' + ln) if ln.strip() else '>' for ln in inner_md.split('\n'))
            blocks.append(quoted)
            i = j
            continue
        # 代码块
        if h.startswith('<pre><code>', i):
            j = h.find('</code></pre>', i)
            if j == -1:
                j = n
            code = unescape(h[i + len('<pre><code>'):j])
            blocks.append('```\n' + code + '\n```')
            i = j + len('</code></pre>')
            continue
        # 水平线
        if h.startswith('<hr>', i):
            blocks.append('---')
            i += 4
            continue
        # 标题
        m = re.compile(r'<h([1-6])>(.*?)</h\1>', re.S).match(h, i)
        if m:
            lvl = int(m.group(1))          # ← 必须是 int(len)==1 会把 h2..h6 全当 h1
            txt = restore_inline(m.group(2))
            txt = txt.strip()
            blocks.append('#' * lvl + ' ' + txt)
            i = m.end()
            continue
        # 无序列表
        if h.startswith('<ul>', i):
            j = h.find('</ul>', i)
            if j == -1:
                j = n
            inner = h[i + len('<ul>'):j]
            items = re.findall(r'<li>(.*?)</li>', inner, re.S)
            lines = []
            for it in items:
                lines.append('- ' + restore_inline(it).strip())
            blocks.append('\n'.join(lines))
            i = j + len('</ul>')
            continue
        # 有序列表
        if h.startswith('<ol>', i):
            j = h.find('</ol>', i)
            if j == -1:
                j = n
            inner = h[i + len('<ol>'):j]
            items = re.findall(r'<li>(.*?)</li>', inner, re.S)
            lines = []
            for k, it in enumerate(items, 1):
                lines.append('%d. %s' % (k, restore_inline(it).strip()))
            blocks.append('\n'.join(lines))
            i = j + len('</ol>')
            continue
        # 段落
        if h.startswith('<p>', i):
            j = h.find('</p>', i)
            if j == -1:
                j = n
            txt = restore_inline(h[i + len('<p>'):j])
            txt = txt.strip()
            blocks.append(txt)
            i = j + len('</p>')
            continue
        # 未知标签：跳过到下一个 '>'
        k = h.find('>', i)
        if k == -1:
            break
        i = k + 1
    return '\n\n'.join(b for b in blocks if b is not None and b != '')


def html_to_md(html_path, md_path):
    s = io.open(html_path, encoding='utf-8').read()
    # 标题取 <header> 内的 h1
    m = re.search(r'<header>.*?<h1>(.*?)</h1>', s, re.S)
    if not m:
        raise SystemExit('未找到 header 结构')
    htitle = unescape(strip_tags_keep_text(m.group(1))).strip()
    # 正文 = 第二个 <div class="wrap"> 之后到 <footer> 之前
    w1 = s.find('<div class="wrap">')
    w2 = s.find('<div class="wrap">', w1 + 1)
    if w2 == -1:
        raise SystemExit('未找到正文 wrap')
    body_start = s.find('>', w2) + 1
    fidx = s.find('<footer>', body_start)
    if fidx == -1:
        fidx = len(s)
    body = s[body_start:fidx]
    md_body = convert_body(body)
    # md2html 只把源 md 的首行 H1 剥离进 header；正文 h2/h3 层级与源 md 原样一致，
    # 因此这里无需任何层级补偿，直接补回首行 H1 即可。
    md = '# %s\n\n%s\n' % (htitle, md_body)
    md = md.replace('\r\n', '\n')
    with io.open(md_path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(md)
    return md


if __name__ == '__main__':
    md = html_to_md(sys.argv[1], sys.argv[2])
    print('OK', sys.argv[2], len(md))

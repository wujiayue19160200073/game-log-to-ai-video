# -*- coding: utf-8 -*-
"""
一键打包：把本项目打成可带到另一台电脑的移交包。

用法：
    python .build/pack_for_transfer.py             # 精简包（剔除大音频/缓存，约 10MB 内）
    python .build/pack_for_transfer.py --full      # 全量包（含所有素材）

产物：项目根目录下 移交包_游戏-日志-ai视频-工作流_<日期>.zip
"""
import os
import sys
import zipfile
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 精简模式排除项（相对项目根的路径片段）
EXCLUDE_DIR_PARTS = [
    os.sep + '.git',                 # 版本库元数据（另有人走 git clone）
    os.sep + '__pycache__',
    os.sep + '_deprecated',
    os.sep + 'backup',
    os.sep + 'audio_probe',          # V7 音频试听素材（约 30MB，非核心）
    os.sep + 'video_work',           # V7 背景音（约 5MB）
    os.sep + '_validation',          # 生成图中间产物
]
EXCLUDE_EXT = {'.wav', '.zip'}
# 但保留：outputs 里的成片 mp4、png 封面等（这些是产物证据）


def should_skip(rel_path, full_mode):
    if full_mode:
        if rel_path.endswith('.zip'):
            return True
        return False
    parts = os.sep + rel_path.replace('/', os.sep)
    for p in EXCLUDE_DIR_PARTS:
        if p in parts:
            return True
    ext = os.path.splitext(rel_path)[1].lower()
    if ext in EXCLUDE_EXT:
        return True
    return False


def main():
    full_mode = '--full' in sys.argv
    date = datetime.date.today().isoformat()
    tag = '全量' if full_mode else '精简'
    out_name = '移交包_游戏-日志-ai视频-工作流_%s_%s.zip' % (tag, date)
    out_path = os.path.join(ROOT, out_name)

    count = 0
    total = 0
    skipped = 0
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            # 不递归进 __pycache__
            dirnames[:] = [d for d in dirnames if d != '__pycache__']
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT)
                if should_skip(rel.replace(os.sep, '/'), full_mode):
                    skipped += 1
                    continue
                try:
                    zf.write(full, rel)
                    count += 1
                    total += os.path.getsize(full)
                except Exception as e:
                    print('  跳过（读取失败）：%s → %s' % (rel, e))

    size_mb = total / 1024.0 / 1024.0
    zip_mb = os.path.getsize(out_path) / 1024.0 / 1024.0
    print('打包完成：%s' % out_name)
    print('  模式：%s' % tag)
    print('  收录文件：%d 个' % count)
    print('  原始体积：%.1f MB' % size_mb)
    print('  压缩后：%.1f MB' % zip_mb)
    print('  排除文件：%d 个' % skipped)
    print('')
    print('把这个 zip 拷到目标电脑解压，让那边的 AI 先读：')
    print('  ① 移交总纲_给接手AI_%s.md' % date)
    print('  ② 移交附件/AGENT-合规红线.md')
    print('  ③ README.md')


if __name__ == '__main__':
    main()

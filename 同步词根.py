# -*- coding: utf-8 -*-
"""把 单词列表/（乱序）里带词根链接的单词同步进对应词根文件。
用法：
  py 同步词根.py
运行后先报告统计，再在脚本内询问是否写入；重复的词自动跳过，不覆盖；不修改乱序文件。
"""

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
AFFIX = BASE / "词缀"
LISTS = BASE / "单词列表"


def clean_h1(text):
    """清洗标题：拆 wiki 链接、去 #不熟悉 标签、去（挂靠…）标注。"""
    text = text.strip()
    m = re.match(r"\[\[(.+?)(?:\|(.+?))?\]\]", text)
    if m:
        text = m.group(2) if m.group(2) else m.group(1)
    text = re.sub(r"\s*#\S+$", "", text).strip()
    text = re.sub(r"（挂靠[^）]*）", "", text).strip()
    return text


def convert_heading(line):
    """把 `# [[待编辑：root|word]]` 转成 `# word`（去掉 #不熟悉 等标签，不带到词根文件）。"""
    m = re.match(r"^(#{1,2}) \[\[待编辑：([^\]|]+)(?:\|([^\]]+))?\]\](.*)$", line)
    if m:
        disp = m.group(3) or m.group(2)
        tail = re.sub(r"#\S+\s*$", "", m.group(4).strip()).strip()
        return f"{m.group(1)} {disp}" + (f" {tail}" if tail else "")
    return line


def root_map():
    d = {}
    for p in AFFIX.rglob("*.md"):
        if "00主页" in p.parts:
            continue
        stem = p.stem
        if stem.startswith("待编辑："):
            d.setdefault(stem, p)
    return d


def existing_headings(path):
    heads = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("# ") or line.startswith("## "):
            heads.add(clean_h1(line[2:].strip()).lower())
    return heads


def extract_blocks():
    """返回 [(root_title, word, block_lines, source_path)]，按文件顺序、去重。"""
    blocks = []
    seen = set()
    for p in sorted(LISTS.glob("*.md")):
        lines = p.read_text(encoding="utf-8-sig").splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r"^# \[\[待编辑：([^\]|]+)(?:\|([^\]]+))?\]\]", lines[i])
            if not m:
                i += 1
                continue
            title_clean = m.group(1).strip().split("#")[0].strip()  # 去掉 #锚点
            root_title = "待编辑：" + title_clean
            disp = (m.group(2) or m.group(1)).strip()
            j = i + 1
            while j < len(lines) and not re.match(r"^# ", lines[j]):
                j += 1
            block = [convert_heading(x) for x in lines[i:j]]
            while block and (block[-1].strip() in ("", "---")):
                block.pop()
            key = (root_title, disp.lower())
            if key not in seen:
                seen.add(key)
                blocks.append((root_title, disp, block, p))
            i = j
    return blocks


def is_root_note(title, disp):
    """词根名条目：链接没带显示名，或转换后标题含中文（如 'spect-看'、'sist- 站立，三个坚持'）。"""
    if disp == title:
        return True
    return False


def flatten_root_note(block):
    """词根名条目降级：丢掉词根名 H1，## 词 → # 词，### 词 → ## 词……"""
    out = []
    for idx, line in enumerate(block):
        if idx == 0:
            continue
        m = re.match(r"^(#{2,})\s+(.*)$", line)
        if m:
            out.append("#" * (len(m.group(1)) - 1) + " " + m.group(2))
        else:
            out.append(line)
    return out


def split_h1_blocks(block):
    """按 # H1 把块切成多个词条段。"""
    segs = []
    cur = []
    for line in block:
        if line.startswith("# ") and cur:
            segs.append(cur)
            cur = [line]
        else:
            cur.append(line)
    if cur:
        segs.append(cur)
    return segs


def split_segments(block):
    """把词条块拆成 [主词段, (词, 段), ...]。"""
    main = []
    derivs = []
    cur = None
    for line in block:
        if line.startswith("## "):
            if cur is not None:
                derivs.append(cur)
            cur = [line]
        elif cur is not None:
            cur.append(line)
        else:
            main.append(line)
    if cur is not None:
        derivs.append(cur)
    return main, derivs


def main():
    roots = root_map()
    blocks = extract_blocks()

    missing_root = []
    add_map = {}  # root_path -> [ (word, kept_lines, src) ]
    skip_existing = []
    root_note_count = 0
    skip_count = {"deriv": 0}
    heads_cache = {}
    scheduled = {}  # root_path -> set(已安排写入的词)

    for root_title, word, block, src in blocks:
        rp = roots.get(root_title)
        if rp is None:
            missing_root.append((root_title, word, src))
            continue
        note = is_root_note(root_title[len("待编辑："):], word) or (
            bool(block)
            and block[0].startswith("# ")
            and bool(re.search(r"[\u4e00-\u9fff]", clean_h1(block[0][2:].strip())))
        )
        if note:
            root_note_count += 1
            block = flatten_root_note(block)
        heads = heads_cache.setdefault(rp, existing_headings(rp))
        sched = scheduled.setdefault(rp, set())
        for seg in split_h1_blocks(block):
            if not seg or not seg[0].startswith("# "):
                continue  # 词根名条目降级后没有可提升的单词 → 丢弃
            w = clean_h1(seg[0][2:].strip()).lower()
            if w in heads or w in sched:
                skip_existing.append((root_title, clean_h1(seg[0][2:].strip()), src))
                continue
            main, derivs = split_segments(seg)
            kept = list(main)
            for dseg in derivs:
                dword = clean_h1(dseg[0][3:].strip()).lower()
                if dword in heads or dword in sched:
                    skip_count["deriv"] += 1
                    continue
                kept.extend(dseg)
            sched.add(w)
            add_map.setdefault(rp, []).append((clean_h1(seg[0][2:].strip()), kept, src))

    print(f"扫描到带词根链接的主词：{len(blocks)} 个")
    print(f"  其中词根名条目（降级处理）：{root_note_count}")
    print(f"  词根文件不存在（跳过）：{len(missing_root)}")
    print(f"  词根文件里已存在（跳过）：{len(skip_existing)}")
    add_total = sum(len(v) for v in add_map.values())
    print(f"  待写入：{add_total}（其中跳过的重复派生词 {skip_count['deriv']} 个）")
    print()
    if missing_root:
        print("—— 词根文件缺失 ——")
        for t, w, s in missing_root:
            print(f"  {w} → {t}（来自 {s.name}）")
        print()
    if skip_existing:
        print(f"—— 已存在跳过（{len(skip_existing)}）——")
        for t, w, s in skip_existing:
            print(f"  {w}（{t}，来自 {s.name}）")
        print()
    if add_total:
        print(f"—— 待写入（{add_total}）——")
        for rp, items in add_map.items():
            for w, blk, s in items:
                print(f"  {w} → {rp.parent.name}/{rp.stem}（来自 {s.name}）")

    if not add_map:
        print("\n没有需要写入的词条，无需操作。")
        return

    ans = input(f"\n确认将 {add_total} 个词条写入词根文件吗？[y/N] ").strip().lower()
    if ans not in ("y", "yes"):
        print("已取消，未写入任何文件。")
        return

    for rp, items in add_map.items():
        text = rp.read_text(encoding="utf-8-sig").rstrip("\n")
        for w, block, src in items:
            content = "\n".join(block)
            if text.strip():
                text += "\n\n---\n" + content + "\n"
            else:
                text = content + "\n"
            text = text.rstrip("\n")
        rp.write_text(text, encoding="utf-8")
    print(f"\n已写入 {add_total} 个词条。")


if __name__ == "__main__":
    main()

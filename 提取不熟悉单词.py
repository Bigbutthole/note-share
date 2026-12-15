#!/usr/bin/env python3
"""提取所有带 #不熟悉 标签的单词，汇总到一个 md 文件中"""

import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))
WORD_LIST_DIR = os.path.join(BASE, "单词列表")
OUTPUT = os.path.join(BASE, "待巩固-不熟悉单词.md")


def extract_word_name(heading_line):
    """从 H1 行提取纯单词名（去掉 wiki 链接和标签）"""
    h = heading_line.lstrip("#").strip()
    # 去掉 #不熟悉
    h = h.replace("#不熟悉", "").strip()
    # 如果是 [[root|word]] 格式，提取 word
    m = re.search(r"\[\[.+?\|(.+?)\]\]", h)
    if m:
        return m.group(1)
    # 如果是 [[word]] 格式，提取 word
    m = re.search(r"\[\[(.+?)\]\]", h)
    if m:
        return m.group(1)
    return h


def extract_unfamiliar(filepath):
    """从单个 md 文件中提取带 #不熟悉 标签的单词"""
    results = []
    with open(filepath, "r", encoding="utf-8") as f:
        lines = f.readlines()

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()

        found_h1 = None   # H1 标题行（含或不含标签）
        tag_idx = None    # #不熟悉 所在行号

        # 情况1: # word #不熟悉  — 标签在 H1 同一行
        if line.startswith("# ") and not line.startswith("## ") and "#不熟悉" in line:
            found_h1 = line
            tag_idx = i

        # 情况2: H1 下一行或下两行有 #不熟悉
        elif line.startswith("# ") and not line.startswith("## "):
            # 检查后续 1-2 行内是否有 #不熟悉 标签
            for offset in (1, 2):
                if i + offset < len(lines) and lines[i + offset].strip() == "#不熟悉":
                    found_h1 = line
                    tag_idx = i + offset
                    break

        if found_h1 and tag_idx is not None:
            heading_clean = found_h1.replace("#不熟悉", "").strip()
            word_name = extract_word_name(found_h1)

            # 收集释义：从标签行之后开始，直到下一个 # 标题或 ---
            details = []
            for k in range(tag_idx + 1, min(tag_idx + 5, len(lines))):
                nxt = lines[k].rstrip()
                if nxt.startswith("#") or nxt.startswith("---"):
                    break
                if nxt.strip() and nxt.strip() != "#不熟悉":
                    details.append(nxt)

            # 如果标签在 H1 同一行，也从 H1 和标签之间收集释义
            if tag_idx == i:
                # 还有 H1 后面的几行
                pass  # details already collected from tag_idx+1

            results.append((heading_clean, word_name, details, filepath))

        i += 1

    return results


def main():
    all_words = []
    file_count = 0

    for fname in sorted(os.listdir(WORD_LIST_DIR)):
        if not fname.endswith(".md"):
            continue
        fpath = os.path.join(WORD_LIST_DIR, fname)
        words = extract_unfamiliar(fpath)
        if words:
            file_count += 1
            all_words.extend(words)

    # 去重
    seen = set()
    unique = []
    for heading_clean, word_name, details, fpath in all_words:
        key = word_name.lower()
        if key not in seen:
            seen.add(key)
            unique.append((heading_clean, word_name, details, fpath))

    # 写输出
    with open(OUTPUT, "w", encoding="utf-8") as f:
        from datetime import datetime
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        f.write("# 待巩固 — 不熟悉单词\n\n")
        f.write(f"> 共 {len(unique)} 个单词，来自 {file_count} 个文件 | 更新：{now}\n\n---\n\n")

        for heading_clean, word_name, details, fpath in unique:
            fname = os.path.basename(fpath).replace(".md", "")
            # 用 Obsidian 块引用格式：文件名#单词名
            anchor = word_name.replace(" ", "-").lower()
            f.write(f"# {word_name}\n")
            for d in details:
                f.write(f"{d}\n")
            f.write(f"> 来源：[[单词列表/{fname}|{fname}]]\n\n")

    print(f"Done! {len(unique)} 个不熟悉单词 → {OUTPUT}")


if __name__ == "__main__":
    main()

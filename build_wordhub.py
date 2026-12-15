# -*- coding: utf-8 -*-
"""把 词缀/ 词根库生成本地 word hub 网页（wordhub.html）。
用法：py build_wordhub.py
"""
import html
import json
import math
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
AFFIX = BASE / "词缀"
OUT_HTML = BASE / "wordhub.html"
DICT_DIR = BASE / "词典库"
MAX_ENTRY = 2000  # 单条词典词条嵌入上限（字符），控制页面体积


def clean_h1(text: str) -> str:
    """清洗 # 标题：拆 wiki 链接、去 #不熟悉 标签、去（挂靠…）标注。"""
    text = text.strip()
    m = re.match(r"\[\[(.+?)(?:\|(.+?))?\]\]", text)
    if m:
        text = m.group(2) if m.group(2) else m.group(1)
    text = re.sub(r"\s*#\S+$", "", text).strip()
    text = re.sub(r"（挂靠[^）]*）", "", text).strip()
    return text


def extract_meta(text: str):
    """提取笔记文件的 H1 单词、H2 派生词，以及每个词条的完整字段。"""
    words, derivatives = [], []
    meta = {}
    order = []
    cur = None
    collecting = False
    sense_mode = False
    strip_tags = lambda s: re.sub(r"<[^>]+>", "", s)
    for line in text.splitlines():
        if line.startswith("# "):
            w = clean_h1(line[2:])
            if w:
                words.append(w)
                order.append(("main", w))
                cur = w
                meta.setdefault(w, {"def": [], "mnem": "", "core": "", "senses": [], "sent": [], "coll": [], "dist": [], "syn": "", "opp": "", "note": []})
                collecting = True
                sense_mode = False
        elif line.startswith("## "):
            w = clean_h1(line[3:])
            if w:
                derivatives.append(w)
                order.append(("deriv", w))
                meta.setdefault(w, {"def": [], "mnem": "", "core": "", "senses": [], "sent": [], "coll": [], "dist": [], "syn": "", "opp": "", "note": []})
                cur = w
                collecting = True
                sense_mode = False
            else:
                collecting = False
                sense_mode = False
        elif collecting and cur:
            s = line.strip()
            if not s:
                continue
            if sense_mode and (line.startswith("    - ") or line.startswith("\t- ")):
                meta[cur]["senses"].append(re.sub(r"^-\s*", "", strip_tags(s)))
                continue
            sense_mode = False
            if s.startswith("/") and s.endswith("/"):
                continue
            if re.match(r"^(?:n|v|vt|vi|adj|adv|pron|prep|conj|int|num|art|abbr|aux)\.", s):
                meta[cur]["def"].append(s)
            elif "<font" in s and "促记" in s:
                meta[cur]["mnem"] = strip_tags(s).strip()
            elif s.startswith("- 词义分类"):
                meta[cur]["core"] = re.sub(r"^-\s*词义分类[:：]?\s*", "", strip_tags(s))
                sense_mode = True
            elif s.startswith("- 区分"):
                meta[cur]["dist"].append(re.sub(r"^-\s*", "", strip_tags(s)))
            elif s.startswith("**syn:"):
                meta[cur]["syn"] = s.replace("**", "").strip()
            elif s.startswith("**opp:"):
                meta[cur]["opp"] = s.replace("**", "").strip()
            elif s.startswith("> 💡") or s.startswith("- 联想") or s.startswith("- 词源趣记"):
                meta[cur]["note"].append(re.sub(r"^(>|-)\s*", "", strip_tags(s)).strip())
            elif s.startswith("- "):
                body = s[2:].strip()
                if re.search(r"[.!?]\s*[\u4e00-\u9fff]", body):
                    meta[cur]["sent"].append(body)
                else:
                    meta[cur]["coll"].append(body)
            elif re.match(r"^[A-Za-z]", s) and re.search(r"[.!?]$", s):
                meta[cur]["sent"].append(s)
    return words, derivatives, meta, order


def extract_lineage(text: str) -> dict:
    """从词根文件头部（促记/联想/桥接）解析词源谱系：PIE、来源语、同源词。"""
    head = text.split("\n# ", 1)[0]

    def first(pat):
        m = re.search(pat, head)
        return m.group(1).strip() if m else ""

    pie = first(r"(?:原始印欧词根|原始印欧语|原始日耳曼语|PIE)[^A-Za-z*]{0,10}[＊*]?\s*([A-Za-z][A-Za-z\-]*)")
    src = re.search(r"来自(拉丁语|希腊语|古英语|古法语|法语|意大利语|西班牙语|德语|荷兰语|梵语|波斯语|日耳曼语|希伯来语|阿拉伯语|原始印欧语)([^，。；）)<>（(]{1,30})", head)
    cog = first(r"词源同\s*([^，。；）)<>]{1,40})")
    return {
        "pie": pie,
        "source_lang": src.group(1) if src else "",
        "source_word": src.group(2).strip() if src else "",
        "cognate": cog,
    }


def parse_roots() -> list:
    roots = []
    for path in sorted(AFFIX.rglob("*.md")):
        if "00主页" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="gbk", errors="ignore")

        title = path.stem
        if title.startswith("待编辑："):
            title = title[len("待编辑："):]
        if " = " in title:
            root_part, meaning_part = title.split(" = ", 1)
        else:
            root_part, meaning_part = title, ""

        category = path.parent.name
        rel = path.relative_to(BASE).as_posix()

        words, derivatives, meta, order = extract_meta(text)
        lineage = extract_lineage(text)
        links = set()
        for line in text.splitlines():
            for m in re.finditer(r"\[\[待编辑：([^\]|]+)(?:\|[^\]]+)?\]\]", line):
                t = m.group(1).strip()
                if t and "待编辑：" + t != path.stem:
                    links.add("待编辑：" + t)

        roots.append({
            "name": title,
            "root": root_part,
            "meaning": meaning_part,
            "category": category,
            "file": rel,
            "words": words,
            "derivatives": derivatives,
            "meta": meta,
            "lineage": lineage,
            "order": order,
            "links": sorted(links),
            "count": len(words) + len(derivatives),
        })
    roots.sort(key=lambda r: r["name"].lower())
    return roots


def load_dicts(words: set) -> dict:
    """从 词典库/*.json 挑出与笔记单词相关的词条。"""
    dicts = {}
    if not DICT_DIR.exists():
        return dicts
    for f in sorted(DICT_DIR.glob("*.json")):
        if f.name == "coca.json":
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        subset = {}
        for w in words:
            if w in data:
                t = data[w]
                if len(t) > MAX_ENTRY:
                    t = t[:MAX_ENTRY] + "…"
                subset[w] = t
        dicts[f.stem] = subset
    return dicts


def load_coca(words: set) -> dict:
    f = DICT_DIR / "coca.json"
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {w: data[w] for w in words if w in data}


def parse_word_index():
    """扫描 单词列表/、待审核、熟词僻义、杂项：H1 单词的出处 + 词条完整内容 + 文件目录。"""
    locs, wmeta, files, wlinks = {}, {}, [], {}
    paths = []
    paths += sorted(BASE.glob("单词列表/*.md"))
    paths += sorted(BASE.glob("熟词僻义/*.md"))
    paths += sorted(BASE.glob("杂项/*.md"))
    for extra in ["待审核-新单词笔记.md"]:
        p = BASE / extra
        if p.exists():
            paths.append(p)
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(BASE).as_posix()
        words, derivatives, meta, _ = extract_meta(text)
        for m in re.finditer(r"\[\[待编辑：([^\]|]+)(?:\|([^\]]+))?\]\]", text):
            root_name = m.group(1).strip()
            disp = (m.group(2) or root_name).strip()
            if disp:
                wlinks[disp.lower()] = "待编辑：" + root_name
        for w in words + derivatives:
            locs.setdefault(w, set()).add(rel)
            if w not in wmeta and meta.get(w):
                wmeta[w] = meta[w]
        files.append({
            "name": path.stem,
            "file": rel,
            "count": len(words),
            "words": words,
            "derivs": derivatives,
        })
    return {w: sorted(s) for w, s in locs.items()}, wmeta, files, wlinks


def build_network(roots):
    """按类别把词根排成圆环，返回位置、连线、类别颜色。"""
    cat_order = sorted({r["category"] for r in roots}, key=lambda c: (int(c[:2]) if c[:2].isdigit() else 999, c))
    counts = {c: 0 for c in cat_order}
    for r in roots:
        counts[r["category"]] += 1
    n = len(roots)
    radius, cx, cy = 380, 450, 450
    pos, angle = {}, 0.0
    for c in cat_order:
        span = 2 * math.pi * counts[c] / n
        for k, r in enumerate(r for r in roots if r["category"] == c):
            a = angle + span * (k + 0.5) / counts[c]
            pos[r["name"]] = (cx + radius * math.cos(a), cy + radius * math.sin(a))
        angle += span
    edges, seen = [], set()
    for r in roots:
        for l in r["links"]:
            t = l.replace("待编辑：", "")
            if t in pos and t != r["name"] and (t, r["name"]) not in seen:
                edges.append((r["name"], t))
                seen.add((r["name"], t))
    palette = ["#0b8fe8", "#e67e22", "#27ae60", "#8e44ad", "#c0392b", "#16a085", "#f39c12", "#2c3e50", "#d35400", "#2980b9", "#7f8c8d", "#9b59b6"]
    cat_color = {c: palette[i % len(palette)] for i, c in enumerate(cat_order)}
    return cat_order, pos, edges, cat_color


def render_net(roots):
    cat_order, pos, edges, cat_color = build_network(roots)
    deg = {}
    for a, b in edges:
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
    parts = ['<svg viewBox="0 0 900 900" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:auto;max-width:900px">']
    for a, b in edges:
        x1, y1 = pos[a]
        x2, y2 = pos[b]
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#888888" stroke-opacity="0.22" stroke-width="1"/>')
    for k, r in enumerate(roots):
        x, y = pos[r["name"]]
        color = cat_color[r["category"]]
        rr = 5 if deg.get(r["name"]) else 3.2
        title = html.escape(f"{r['root']}｜{r['category']}｜{r['count']} 词", quote=True)
        name = html.escape(r["name"], quote=True)
        delay = min((k % 70) * 14, 600)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rr}" fill="{color}" stroke="#ffffff" stroke-width="1" data-name="{name}" onclick="switchTab(\'index\');showDetail(this.dataset.name)" style="animation:popIn .32s ease backwards;animation-delay:{delay}ms"><title>{title}</title></circle>')
    parts.append("</svg>")
    legend = "".join(f'<span><span class="sw" style="background:{cat_color[c]}"></span>{html.escape(c)}</span>' for c in cat_order)
    return "".join(parts), legend


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>我的词根词库 · 本地版</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--line:#e3e6eb;--txt:#222;--sub:#6b7280;--blue:#0b8fe8;--blue-bg:#e8f4fd;--head:#141d2b;--head-txt:#fff;--head-sub:#9fb3c8;--block:#fdfdfe;--dim:#eef0f3;--chip-txt:#0b5f9e;}
body.dark{--bg:#14161b;--card:#1e2229;--line:#343b46;--txt:#e7eaee;--sub:#9aa4b2;--blue:#4db3f5;--blue-bg:#1b3044;--head:#0c0f14;--head-txt:#e7eaee;--head-sub:#8fa3b8;--block:#232833;--dim:#2a2f38;--chip-txt:#7cc3f2;}
*{box-sizing:border-box}
body{margin:0;font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;background:var(--bg);color:var(--txt)}
header{background:var(--head);color:var(--head-txt);padding:16px 24px;display:flex;align-items:baseline;gap:16px;flex-wrap:wrap}
header h1{margin:0;font-size:20px}
header .stat{color:var(--head-sub);font-size:13px}
.theme-btn{margin-left:auto;background:transparent;border:1px solid var(--head-sub);color:var(--head-sub);border-radius:7px;padding:4px 10px;cursor:pointer;font-size:14px}
.tabs{display:flex;gap:4px;padding:10px 24px 0;background:var(--head)}
.tab{padding:8px 16px;border-radius:8px 8px 0 0;color:var(--head-sub);cursor:pointer;font-size:14px;user-select:none}
.tab.active{background:var(--bg);color:var(--txt)}
.wrap{padding:20px 24px;max-width:1200px;margin:0 auto}
input[type=text]{width:100%;max-width:520px;padding:9px 14px;border:1px solid var(--line);border-radius:8px;font-size:14px}
.cat{margin:18px 0 6px;color:var(--sub);font-size:13px;font-weight:600}
.root-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:8px 0;cursor:pointer}
.root-card:hover{border-color:var(--blue);box-shadow:0 2px 8px rgba(11,143,232,.12)}
.root-title{font-size:15px;font-weight:700}
.root-title .root{color:var(--blue)}
.root-meta{color:var(--sub);font-size:12px;margin:3px 0}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;justify-content:flex-start;text-align:left}
.chip{background:var(--blue-bg);color:var(--chip-txt);border-radius:6px;padding:2px 8px;font-size:12px}
.chip.dim{background:var(--dim);color:var(--sub)}
.chip.opp{background:#fdecec;color:#c0392b}
body.dark .chip.opp{background:#3a2323;color:#ff9c94}
.btn{display:inline-block;border:1px solid var(--line);background:var(--card);border-radius:7px;padding:4px 10px;font-size:12px;cursor:pointer;color:var(--txt)}
.btn:hover{border-color:var(--blue);color:var(--blue)}
.detail{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-top:12px;box-shadow:0 1px 4px rgba(0,0,0,.05)}
.detail h2{margin:0 0 6px;font-size:18px}
.detail .file{color:var(--sub);font-size:12px;word-break:break-all;margin:2px 0 8px}
.root-head{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;padding-bottom:10px;border-bottom:1px solid var(--line);margin-bottom:8px}
.root-head h2{margin:0}
.root-meaning{color:var(--sub);font-size:13px}
.index-grid{display:grid;grid-template-columns:minmax(380px,44%) 1fr;gap:18px;align-items:start}
.index3{display:grid;grid-template-columns:minmax(360px,40%) minmax(280px,27%) 1fr;gap:14px;align-items:start}
.col-left{position:sticky;top:16px;max-height:calc(100vh - 140px);overflow:auto;padding-right:6px}
.col-mid{max-height:calc(100vh - 140px);overflow:auto;padding-right:4px}
.col-right{max-height:calc(100vh - 140px);overflow:auto;padding-right:4px}
.wblock{border:1px solid var(--line);border-left:3px solid var(--blue);border-radius:10px;padding:8px 12px;margin:8px 0;background:var(--block);box-shadow:0 1px 3px rgba(0,0,0,.04)}
.wblock.dim2{border-left-color:var(--sub);border-style:dashed}
.whead{display:flex;align-items:center;gap:8px;font-size:15px}
.whead b{font-size:16px}
.wtag{font-size:11px;color:var(--sub);background:var(--dim);border-radius:6px;padding:1px 7px}
.wordlist{display:flex;flex-direction:column;text-align:left}
.wordrow{display:flex;align-items:center;gap:8px;padding:5px 8px;border-bottom:1px solid var(--line);cursor:pointer;font-size:13px;text-align:left}
.wordrow:hover{background:var(--blue-bg)}
.wordrow.dim{color:var(--sub)}
.wordrow .tag{font-size:11px;color:var(--sub);margin-left:auto}
.wjump{margin-left:auto;font-size:11px;color:var(--blue);background:var(--blue-bg);border:1px solid var(--blue);border-radius:6px;padding:1px 7px;cursor:pointer}
.wjump:hover{box-shadow:0 1px 3px rgba(11,143,232,.25)}
.mnem{color:var(--blue);font-size:12.5px;background:var(--blue-bg);border-radius:6px;padding:4px 8px;margin-top:6px;line-height:1.5}
.def{font-size:13px;color:var(--txt);margin-top:6px;line-height:1.55}
.core{font-size:13px;color:var(--blue);margin-top:6px;font-weight:600}
.senses{margin:4px 0 2px;padding-left:20px;font-size:12.5px;color:var(--txt);line-height:1.65}
.senses li{margin:2px 0}
.lab{font-size:11px;color:var(--sub);margin:8px 0 3px;font-weight:700;letter-spacing:.5px}
.sent{font-size:12.5px;color:var(--txt);margin:2px 0;line-height:1.55;padding-left:8px;border-left:2px solid var(--line)}
.dist{font-size:12.5px;color:#b8860b;margin:2px 0}
.note{font-size:12px;color:var(--sub);margin:2px 0}
.ipa{color:var(--blue);font-size:12px;margin-left:6px}
.hint{color:var(--sub);font-size:14px;padding:30px 10px;text-align:center}
.etybox{margin:3px 0;border:1px solid var(--line);border-radius:7px;padding:3px 8px;background:var(--block)}
.etybox summary{cursor:pointer;font-size:13px;color:var(--blue)}
.ety{white-space:pre-wrap;font-size:12.5px;color:var(--sub);line-height:1.55;padding:4px 2px 2px}
.hidden{display:none}
#net{margin-top:12px;background:var(--card);border:1px solid var(--line);border-radius:10px;height:620px}
.result-item{border-bottom:1px solid var(--line);padding:8px 0}
.footer{padding:24px;color:var(--sub);font-size:12px;text-align:center}
.net-toggle{display:flex;gap:8px;margin-bottom:10px}
.net-toggle .btn.active{border-color:var(--blue);color:var(--blue);background:var(--blue-bg)}
.net-layout{display:grid;grid-template-columns:1fr minmax(280px,30%);gap:14px;align-items:start}
.net-main{min-width:0}
.net-side{position:sticky;top:16px;max-height:calc(100vh - 120px);overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px}
.net-side input{width:100%;margin-bottom:8px}
.htree-wrap{display:grid;grid-template-columns:1fr minmax(300px,34%);gap:14px;align-items:start;margin-top:10px}
#netTreeBox{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 14px;overflow-x:auto;min-height:420px}
#netDetail{position:sticky;top:16px;max-height:calc(100vh - 160px);overflow:auto}
.htree{display:flex;list-style:none;margin:0;padding:0;min-width:720px}
.htree .hlevel{display:flex;flex-direction:column;list-style:none;margin:0;padding:0;position:relative;justify-content:center}
.htree .htree-row{display:flex;align-items:center;position:relative}
.htree .hlevel{margin-left:90px}
.htree ul ul::before{content:'';position:absolute;top:0;bottom:0;left:-13px;border-left:1.5px solid var(--line)}
.htree ul ul>li::before{content:'';position:absolute;left:-13px;top:50%;width:13px;border-top:1.5px solid var(--line)}
.hgroup{display:flex;align-items:center;gap:24px;background:rgba(120,140,255,.05);background:color-mix(in srgb, var(--block) 45%, transparent);border:1px solid var(--line);border-radius:10px;padding:10px 16px;margin:14px 0;position:relative;box-shadow:0 1px 3px rgba(0,0,0,.04)}
.hgroup:hover{border-color:var(--blue);box-shadow:0 2px 8px rgba(11,143,232,.10)}
.hgroup .hword{white-space:nowrap}
.hderivs{display:flex;flex-direction:column;gap:14px;list-style:none;margin:0;padding:8px 0 8px 26px;position:relative;border-left:none}
.hderivs li{position:relative;padding-left:0}
.hderivs li::before{content:'';position:absolute;left:-20px;top:50%;width:14px;border-top:1.5px solid var(--line)}
#netTreeBox{position:relative;overflow:hidden;cursor:grab;touch-action:none;user-select:none;margin-left:-48px}
#netTreeBox.dragging{cursor:grabbing}
.tree-canvas{position:relative;width:max-content;transform-origin:0 0;will-change:transform}
#treeLinks{position:absolute;left:0;top:0;pointer-events:none;z-index:0;overflow:visible}
.htree{position:relative;z-index:1}
.htree ul ul::before,.htree ul ul>li::before,.hderivs::before,.hderivs li::before{display:none}
.hderivs{border-left:none}
.tree-curve{fill:none;stroke:url(#curveGrad);stroke-width:2;stroke-linecap:round;filter:drop-shadow(0 0 3px rgba(77,179,245,.85));stroke-dasharray:8 10;animation:curveFlow .9s linear infinite}
@keyframes curveFlow{to{stroke-dashoffset:-16}}
.hnode{background:var(--blue-bg);border:1px solid var(--blue);color:var(--chip-txt);border-radius:8px;padding:6px 12px;font-size:13px;cursor:pointer;white-space:nowrap;text-align:center}
.hnode:hover{box-shadow:0 2px 6px rgba(11,143,232,.2)}
.hnode.hroot{background:var(--blue);color:#fff;font-weight:700;font-size:14px;border-color:var(--blue)}
.hnode.hword{background:var(--card)}
.hnode.hderiv{border-style:dashed;border-color:var(--line);color:var(--sub);background:var(--block)}
.hnode.active{border-color:#ff9f1c;background:#fff3e0;color:#e07b00}
body.dark .hnode.active{background:#3a2e1b;color:#ffc46b}
.lg-chain{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:14px;background:var(--card);border:1px solid var(--line);border-radius:12px;margin-top:10px}
.lg-node{background:var(--blue-bg);border:1px solid var(--blue);border-radius:10px;padding:8px 14px;text-align:center;min-width:92px}
.lg-node .lg-lang{font-size:11px;color:var(--sub)}
.lg-node .lg-word{font-size:14px;font-weight:700;color:var(--chip-txt);margin-top:2px}
.lg-node.pie{background:#f3e8ff;border-color:#a855f7}
.lg-node.pie .lg-word{color:#7c3aed}
.lg-node.src{background:var(--block);border-color:var(--line)}
.lg-node.src .lg-word{color:var(--txt)}
.lg-node.root{background:var(--blue);border-color:var(--blue);cursor:pointer}
.lg-node.root .lg-lang{color:#dceefb}
.lg-node.root .lg-word{color:#fff}
.lg-arrow{color:var(--sub);font-size:18px;font-weight:700}
.lg-fam{margin-top:10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px}
.lg-note{font-size:12px;color:var(--sub);margin-top:8px}
.net-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px;overflow:auto}
.net-card svg{display:block;margin:0 auto}
.net-card circle{cursor:pointer}
.net-card circle:hover{filter:brightness(1.25)}
.net-legend{display:flex;flex-wrap:wrap;gap:10px;margin-top:10px;font-size:12px;color:var(--sub)}
.net-legend .sw{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px;vertical-align:-1px}
/* ===== 页面动画 ===== */
html{scroll-behavior:smooth}
html,body{overflow-x:hidden}
body,header,.tab,.root-card,.chip,.btn,.wblock,.wordrow,.hnode,.detail,.etybox,.lg-node{transition:background-color .35s ease,border-color .35s ease,color .35s ease,box-shadow .25s ease}
header{position:relative;overflow:hidden}
header::after{content:'';position:absolute;top:0;left:-70%;width:45%;height:100%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.09),transparent);transform:skewX(-20deg);animation:shine 3.2s ease-in-out infinite;pointer-events:none}
@keyframes shine{0%,55%{left:-70%}100%{left:130%}}
.root-card:hover{transform:translateY(-2px);box-shadow:0 6px 18px rgba(11,143,232,.14)}
.chip{transition:transform .18s ease,background-color .3s ease,color .3s ease}
.chip:hover{transform:translateY(-1px) scale(1.05)}
.btn,.wjump,.theme-btn{transition:all .22s ease}
.btn:hover{transform:translateY(-1px)}
.wordrow:hover{transform:translateX(4px)}
.wblock:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(11,143,232,.10)}
.hnode{transition:all .22s ease}
.hnode:hover{transform:translateY(-2px)}
.net-card circle{transform-origin:center;transform-box:fill-box;transition:transform .25s ease,filter .25s ease}
.net-card circle:hover{transform:scale(1.55)}
.net-card line{stroke-dasharray:6 8;animation:lineFlow 1.1s linear infinite}
@keyframes lineFlow{to{stroke-dashoffset:-14}}
@keyframes fadeUp{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes fadeIn{from{opacity:0}to{opacity:1}}
@keyframes popIn{0%{opacity:0;transform:scale(.86)}60%{transform:scale(1.04)}100%{opacity:1;transform:scale(1)}}
.anim-fade-up{animation:fadeUp .38s ease backwards}
.anim-fade{animation:fadeIn .3s ease backwards}
.pop{animation:fadeUp .28s ease backwards}
.wrap{animation:fadeIn .45s ease backwards}
.tab{animation:fadeUp .4s ease backwards}
.tab:nth-child(1){animation-delay:.02s}
.tab:nth-child(2){animation-delay:.09s}
.tab:nth-child(3){animation-delay:.16s}
.tab:nth-child(4){animation-delay:.23s}
.htree-row{animation:fadeUp .35s ease backwards}
.htree .htree-row{animation:fadeIn .35s ease backwards}
.htree{animation:fadeIn .25s ease backwards}
.hnode.hroot{animation:rootPulse 3s ease-in-out infinite}
@keyframes rootPulse{0%,100%{box-shadow:0 0 0 0 rgba(11,143,232,.45)}50%{box-shadow:0 0 0 10px rgba(11,143,232,0)}}
.lg-node{animation:popIn .4s ease backwards}
.lg-fam{animation:fadeUp .4s ease backwards}
details[open] .ety{animation:fadeUp .25s ease backwards}
details.etybox[open]{border-color:var(--blue)}
input[type=text]{background:var(--card);color:var(--txt)}
#q2{position:sticky;top:12px;z-index:6;box-shadow:0 2px 10px rgba(0,0,0,.10)}
#tab-search{padding-bottom:8px}
.col-mid #q3,.col-right #q{position:sticky;top:0;z-index:6;box-shadow:0 2px 8px rgba(0,0,0,.08)}
#qNet{position:sticky;top:0;z-index:6;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.net-layout{grid-template-columns:1fr minmax(180px,18%)}
.net-side{margin-right:-48px}
.htree-wrap{grid-template-columns:minmax(0,1fr) minmax(380px,507px)}
#toTop{position:fixed;right:22px;bottom:26px;width:42px;height:42px;border-radius:50%;border:1px solid var(--line);background:var(--card);color:var(--blue);font-size:18px;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.18);opacity:0;transform:translateY(16px);pointer-events:none;transition:all .3s ease;z-index:99}
#toTop.show{opacity:1;transform:none;pointer-events:auto}
#toTop:hover{transform:translateY(-3px);box-shadow:0 6px 18px rgba(11,143,232,.35)}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms !important;animation-iteration-count:1 !important;transition-duration:.01ms !important}}
</style>
</head>
<body>
<header>
  <h1>我的词根词库</h1>
  <span class="stat">本地版 · <span id="statRoots"></span> 个词根文件 · <span id="statWords"></span> 个词条 · 词典 <span id="statDicts"></span> 本</span>
  <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">🌙</button>
</header>
<nav class="tabs">
  <div class="tab active" data-tab="index">词根索引</div>
  <div class="tab" data-tab="search">单词搜索</div>
  <div class="tab" data-tab="list">乱序目录</div>
  <div class="tab" data-tab="net">词根网络</div>
</nav>
<div class="wrap">
  <div id="tab-index">
    <div class="index-grid">
      <div class="col-left">
        <div id="detail" class="detail hidden"></div>
        <div id="detailEmpty" class="detail hint">← 点击右侧词根，查看完整词族详解</div>
      </div>
      <div class="col-right">
        <input id="q" type="text" placeholder="搜索词根 / 含义 / 单词（如：tort、拉、distort）">
        <div id="rootList"></div>
      </div>
    </div>
  </div>
  <div id="tab-search" class="hidden">
    <input id="q2" type="text" placeholder="输入单词，查看它属于哪些词根（可发现重复）">
    <div id="wordResults" style="margin-top:12px"></div>
  </div>
  <div id="tab-list" class="hidden">
    <div class="index3">
      <div class="col-left">
        <div id="listDetail" class="detail hidden"></div>
        <div id="listDetailEmpty" class="detail hint">← 中栏搜索文件/单词，右栏选单词 → 这里看详解（有词根时右上角有小标号）</div>
      </div>
      <div class="col-mid">
        <input id="q3" type="text" placeholder="搜索乱序文件或单词（如：考研、zinc、plumb）">
        <div id="fileList"></div>
      </div>
      <div class="col-right">
        <div id="fileWords" class="detail hidden"></div>
        <div id="fileWordsEmpty" class="detail hint">← 点击文件，这里显示单词列表</div>
      </div>
    </div>
  </div>
  <div id="tab-net" class="hidden">
    <div class="net-layout">
      <div class="net-main">
        <div class="net-toggle">
          <button class="btn active" id="btnTree" onclick="showNetView('tree')">词根树</button>
          <button class="btn" id="btnLineage" onclick="showNetView('lineage')">谱系</button>
          <button class="btn" id="btnNet" onclick="showNetView('net')">圆环网络</button>
        </div>
        <div id="viewTree" class="htree-wrap">
          <div id="netTreeBox"><div class="hint">← 右侧选择词根，这里显示从左到右的词根树</div></div>
          <div id="netDetail" class="detail hidden"></div>
        </div>
        <div id="viewLineage" class="hidden">
          <div id="netLineageBox"><div class="hint">← 右侧选择词根，这里显示词源谱系</div></div>
        </div>
        <div id="viewNet" class="hidden">
          <div class="net-card">__NET_SVG__</div>
          <div class="net-legend">__NET_LEGEND__</div>
        </div>
      </div>
      <div class="net-side">
        <input id="qNet" type="text" placeholder="搜索词根（如：tort、distort）">
        <div id="netRootList"></div>
      </div>
    </div>
  </div>
</div>
<div class="footer">由 build_wordhub.py 生成 · 更新：重新运行 py build_wordhub.py</div>

<script id="vaultData" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('vaultData').textContent);
const roots = DATA.roots;
const fileById = {}; roots.forEach(r => fileById['待编辑：' + r.name] = r);
const ROOTMAP = {};
roots.forEach(r => [...r.words, ...r.derivatives].forEach(w => {
  const k = w.toLowerCase();
  (ROOTMAP[k] = ROOTMAP[k] || []).push({orig: w, name: r.name, root: r.root, category: r.category});
}));
const LOC_DISPLAY = {};
Object.keys(DATA.loc || {}).forEach(k => LOC_DISPLAY[k.toLowerCase()] = k);
const WLINKMAP = {};
Object.keys(DATA.wlinks || {}).forEach(k => WLINKMAP[k.toLowerCase()] = DATA.wlinks[k]);
const ALLWORDS = Array.from(new Set([...Object.keys(ROOTMAP), ...Object.keys(LOC_DISPLAY)]));

document.getElementById('statRoots').textContent = roots.length;
const allWords = new Set();
roots.forEach(r => [...r.words, ...r.derivatives].forEach(w => allWords.add(w)));
document.getElementById('statWords').textContent = DATA.uniq || allWords.size;
document.getElementById('statDicts').textContent = Object.keys(DATA.dicts || {}).length;
function toggleTheme(){
  document.body.classList.toggle('dark');
  localStorage.setItem('wh-theme', document.body.classList.contains('dark') ? 'dark' : 'light');
  document.getElementById('themeBtn').textContent = document.body.classList.contains('dark') ? '☀️' : '🌙';
}
if (localStorage.getItem('wh-theme') === 'dark') {
  document.body.classList.add('dark');
  document.getElementById('themeBtn').textContent = '☀️';
}

const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

function staggerIn(root, sel, step, cls){
  if (!root) return;
  const items = root.querySelectorAll(sel);
  items.forEach((el, i) => {
    el.classList.add(cls || 'anim-fade-up');
    el.style.animationDelay = Math.min(i * (step || 35), 700) + 'ms';
  });
}
function popIn(el){
  if (!el) return;
  el.classList.remove('pop');
  void el.offsetWidth;
  el.classList.add('pop');
}

function copyText(t){
  (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject())
    .catch(() => { const ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); });
  alert('已复制：' + t);
}

function openObsidian(file){
  window.location.href = 'obsidian://open?vault=obsidian&file=' + encodeURIComponent(file);
}

function renderRootCard(r){
  const preview = r.words.slice(0, 10).map(w => '<span class="chip">' + esc(w) + '</span>').join('');
  const more = r.words.length > 10 ? '<span class="chip dim">+' + (r.words.length - 10) + '</span>' : '';
  return '<div class="root-card" onclick="showDetail(\'' + esc(r.name).replace(/'/g, "\\'") + '\')">' +
    '<div class="root-title">' + esc(r.root) + ' <span style="font-weight:400;color:var(--sub)">' + esc(r.meaning) + '</span></div>' +
    '<div class="root-meta">' + esc(r.category) + ' · ' + r.count + ' 个词条 · ' + esc(r.file) + '</div>' +
    '<div class="chips">' + preview + more + '</div></div>';
}

function renderList(filter){
  const q = (filter || '').trim().toLowerCase();
  const list = roots.filter(r => !q || r.name.toLowerCase().includes(q) || r.root.toLowerCase().includes(q) || r.meaning.toLowerCase().includes(q) || r.words.some(w => w.toLowerCase().includes(q)) || r.derivatives.some(w => w.toLowerCase().includes(q)));
  const byCat = {};
  list.forEach(r => { (byCat[r.category] = byCat[r.category] || []).push(r); });
  const catKeys = Object.keys(byCat).sort((a, b) => {
    const na = parseInt(a) || 999;
    const nb = parseInt(b) || 999;
    return na !== nb ? na - nb : (a < b ? -1 : a > b ? 1 : 0);
  });
  let html = catKeys.map(cat =>
    '<div class="cat">' + esc(cat) + '（' + byCat[cat].length + '）</div>' + byCat[cat].map(renderRootCard).join('')
  ).join('');
  if (!html && q) {
    const wm = ALLWORDS.filter(w => w.includes(q)).slice(0, 40);
    if (wm.length) {
      html = '<p style="color:var(--sub)">没有匹配的词根，但全库有这些单词：</p><div class="chips">' + wm.map(w => {
        const disp = LOC_DISPLAY[w] || (ROOTMAP[w] && ROOTMAP[w][0].orig) || w;
        return '<span class="chip" style="cursor:pointer" onclick="goSearch(\'' + esc(w).replace(/'/g, "\\'") + '\')">' + esc(disp) + '</span>';
      }).join('') + '</div>';
    } else {
      html = '<p style="color:var(--sub)">没有匹配的词根。</p>';
    }
  }
  document.getElementById('rootList').innerHTML = html;
  staggerIn(document.getElementById('rootList'), '.root-card', 28);
  staggerIn(document.getElementById('rootList'), '.cat', 60, 'anim-fade');
}

function showDetail(name){
  const r = fileById['待编辑：' + name];
  if (!r) return;
  const orderEntries = (r.order && r.order.length) ? r.order : [
    ...r.words.map(w => ['main', w]),
    ...r.derivatives.map(w => ['deriv', w])
  ];
  const orderedBlocks = orderEntries.map(e => wordBlock(r, e[1], e[0] === 'deriv')).join('');
  const linked = r.links.map(l => {
    const target = fileById[l];
    if (!target) return '<span class="chip dim">' + esc(l.replace('待编辑：','')) + '（未收录）</span>';
    return '<span class="chip" style="cursor:pointer" onclick="showDetail(\'' + esc(target.name).replace(/'/g, "\\'") + '\')">→ ' + esc(target.root) + '</span>';
  }).join('');
  const obs = '<button class="btn" onclick="openObsidian(\'' + esc(r.file).replace(/'/g, "\\'") + '\')">在 Obsidian 打开</button> ' +
              '<button class="btn" onclick="copyText(\'' + esc(r.file).replace(/'/g, "\\'") + '\')">复制路径</button>';
  document.getElementById('detail').innerHTML =
    '<div class="root-head"><h2>' + esc(r.root) + '</h2><span class="root-meaning">' + esc(r.meaning) + '</span></div>' +
    '<div class="file">' + esc(r.file) + '</div>' +
    '<div style="margin-bottom:8px">' + obs + '</div>' +
    (orderedBlocks ? '<div style="font-size:13px;color:var(--sub);margin-top:6px">词条（主词 ' + r.words.length + ' · 派生 ' + r.derivatives.length + '，按笔记顺序）</div>' + orderedBlocks : '') +
    (linked ? '<div style="font-size:13px;color:var(--sub);margin-top:8px">关联词根</div><div class="chips">' + linked + '</div>' : '');
  document.getElementById('detail').classList.remove('hidden');
  document.getElementById('detailEmpty').classList.add('hidden');
  popIn(document.getElementById('detail'));
}

function wordBlock(r, w, dim, jump){
  const m = getMeta(r, w);
  let h = '<div class="wblock' + (dim ? ' dim2' : '') + '"><div class="whead"><b>' + esc(w) + '</b><span class="wtag">' + (dim ? '派生' : '主词') + '</span>' + (jump ? jumpBadge(w) : '') + '</div>' +
    (m.mnem ? '<div class="mnem">' + esc(m.mnem) + '</div>' : '');
  if (m.def && m.def.length) h += '<div class="def">' + esc(m.def.join('；')) + '</div>';
  if (m.core) h += '<div class="core">' + esc(m.core) + '</div>';
  if (m.senses && m.senses.length) h += '<ul class="senses">' + m.senses.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
  if (m.sent && m.sent.length) h += '<div class="lab">例句</div>' + m.sent.map(x => '<div class="sent">' + esc(x) + '</div>').join('');
  if (m.coll && m.coll.length) h += '<div class="lab">搭配</div><div class="chips">' + m.coll.map(x => '<span class="chip dim">' + esc(x) + '</span>').join('') + '</div>';
  if (m.dist && m.dist.length) h += '<div class="lab">区分</div>' + m.dist.map(x => '<div class="dist">' + esc(x) + '</div>').join('');
  const so = [];
  if (m.syn) so.push('<span class="chip">' + esc(m.syn) + '</span>');
  if (m.opp) so.push('<span class="chip opp">' + esc(m.opp) + '</span>');
  if (so.length) h += '<div class="lab">同义 / 反义</div><div class="chips">' + so.join('') + '</div>';
  if (m.note && m.note.length) h += m.note.map(x => '<div class="note">' + esc(x) + '</div>').join('');
  h += cocaInfo(w) + dictBlocks(w) + '</div>';
  return h;
}

function jumpBadge(w){
  const rr = findRootRef(w.toLowerCase());
  if (!rr) return '';
  return '<span class="wjump" onclick="switchTab(\'index\');showDetail(\'' + esc(rr.name).replace(/'/g, "\\'") + '\')">词根 ' + esc(rr.root) + ' →</span>';
}

function findRootRef(key){
  const rr = (ROOTMAP[key] || [])[0];
  if (rr) return {name: rr.name, root: rr.root, category: rr.category};
  const link = WLINKMAP[key];
  if (!link) return null;
  const t = fileById[link];
  return {name: t ? t.name : link.replace('待编辑：',''), root: t ? t.root : link.replace('待编辑：',''), category: t ? '' : '未收录'};
}

function getMeta(r, w){
  if (r && r.meta && r.meta[w]) return r.meta[w];
  const d = LOC_DISPLAY[w.toLowerCase()];
  return (d && DATA.wmeta && DATA.wmeta[d]) || {};
}

const DICT_NAMES = {'优词英语词源词典':'优词词源','柯林斯高阶英汉词典':'柯林斯英汉'};
function cocaInfo(w){
  const c = DATA.coca && DATA.coca[w.toLowerCase()];
  if (!c) return '';
  const band = c.rank <= 5000 ? 'TOP5000' : c.rank <= 10000 ? '5001-10000' : c.rank <= 20000 ? '10001-20000' : c.rank <= 30000 ? '20001-30000' : '30000+';
  return '<span class="chip dim">COCA ' + band + '（#' + c.rank + '）</span>' + (c.ipa ? '<span class="ipa">' + esc(c.ipa) + '</span>' : '');
}
function dictBlocks(w){
  const k = w.toLowerCase();
  const D = DATA.dicts || {};
  return Object.keys(D).map(dn => {
    const t = D[dn][k];
    return t ? '<details class="etybox"><summary>' + esc(DICT_NAMES[dn] || dn) + '</summary><div class="ety">' + esc(t) + '</div></details>' : '';
  }).join('');
}

function locBlock(w){
  const d = LOC_DISPLAY[w.toLowerCase()];
  const l = d && DATA.loc[d];
  if (!l || !l.length) return '';
  return '<div style="margin-top:4px">' + l.map(f =>
    '<span class="chip dim" style="cursor:pointer" title="点击复制路径" onclick="copyText(\'' + esc(f).replace(/'/g, "\\'") + '\')">' + esc(f) + '</span>'
  ).join(' ') + '</div>';
}

function searchWords(q){
  const s = (q || '').trim().toLowerCase();
  if (!s){ document.getElementById('wordResults').innerHTML = ''; return; }
  const found = ALLWORDS.filter(w => w.includes(s)).slice(0, 100);
  document.getElementById('wordResults').innerHTML = found.map(w => {
    const disp = LOC_DISPLAY[w] || (ROOTMAP[w] && ROOTMAP[w][0].orig) || w;
    const rr0 = findRootRef(w);
    const rootChips = rr0 ? '<span class="chip" style="cursor:pointer" onclick="showDetailFromSearch(\'' + esc(rr0.name).replace(/'/g, "\\'") + '\')">' + esc(rr0.root) + (rr0.category ? '（' + esc(rr0.category) + '）' : '') + '</span>' : '';
    const r = rr0 ? fileById['待编辑：' + rr0.name] : null;
    return '<div class="result-item">' +
      (rootChips ? '<div class="chips">' + rootChips + '</div>' : '') +
      locBlock(w) + wordBlock(r, disp, false) + '</div>';
  }).join('') || '<p style="color:var(--sub)">没有匹配的单词。</p>';
  staggerIn(document.getElementById('wordResults'), '.result-item', 40);
}

function goSearch(w){
  switchTab('search');
  document.getElementById('q2').value = w;
  searchWords(w);
}

function showDetailFromSearch(name){
  switchTab('index');
  showDetail(name);
}

function fileCard(f){
  const preview = f.words.slice(0, 12).map(w =>
    '<span class="chip" style="cursor:pointer" onclick="event.stopPropagation();showListWord(\'' + esc(f.name).replace(/'/g, "\\'") + '\',\'' + esc(w).replace(/'/g, "\\'") + '\')">' + esc(w) + '</span>').join('');
  return '<div class="root-card" onclick="showFile(\'' + esc(f.name).replace(/'/g, "\\'") + '\')">' +
    '<div class="root-title">' + esc(f.name) + '</div>' +
    '<div class="root-meta">' + f.count + ' 个主词 · ' + esc(f.file) + '</div>' +
    '<div class="chips">' + preview + (f.words.length > 12 ? '<span class="chip dim">+' + (f.words.length - 12) + '</span>' : '') + '</div></div>';
}

function renderFileList(filter){
  const q = (filter || '').trim().toLowerCase();
  let html = '';
  const files = (DATA.files || []).filter(f => !q || f.name.toLowerCase().includes(q) || f.file.toLowerCase().includes(q));
  const seen = Object.create(null);
  if (q) {
    (DATA.files || []).forEach(f => (f.words || []).concat(f.derivs || []).forEach(w => {
      if (w.toLowerCase().includes(q)) (seen[w] = seen[w] || []).push(f.name);
    }));
  }
  const words = Object.keys(seen).slice(0, 100);
  if (files.length) html += '<div class="cat">文件（' + files.length + '）</div>' + files.map(fileCard).join('');
  if (words.length) html += '<div class="cat">单词（' + words.length + '，点击看详解）</div><div class="wordlist">' +
    words.map(w =>
      '<div class="wordrow" onclick="showListWord(\'' + esc(seen[w][0]).replace(/'/g, "\\'") + '\',\'' + esc(w).replace(/'/g, "\\'") + '\')">' +
      esc(w) + '<span class="tag">' + esc(seen[w].join('、')) + '</span></div>').join('') + '</div>';
  if (!html) html = '<p style="color:var(--sub)">' + (q ? '没有匹配的文件或单词。' : '暂无乱序文件。') + '</p>';
  document.getElementById('fileList').innerHTML = html;
  staggerIn(document.getElementById('fileList'), '.root-card', 30);
  staggerIn(document.getElementById('fileList'), '.wordrow', 20, 'anim-fade');
}

function showFile(name){
  const f = (DATA.files || []).find(x => x.name === name);
  if (!f) return;
  document.getElementById('listDetail').innerHTML =
    '<h2>' + esc(f.name) + '</h2>' +
    '<div class="file">' + esc(f.file) + '</div>' +
    '<div style="margin-bottom:8px"><button class="btn" onclick="openObsidian(\'' + esc(f.file).replace(/'/g, "\\'") + '\')">在 Obsidian 打开</button> ' +
    '<button class="btn" onclick="copyText(\'' + esc(f.file).replace(/'/g, "\\'") + '\')">复制路径</button></div>';
  document.getElementById('listDetail').classList.remove('hidden');
  document.getElementById('listDetailEmpty').classList.add('hidden');
  popIn(document.getElementById('listDetail'));
  const rows = f.words.map(w =>
    '<div class="wordrow" onclick="showListWord(\'' + esc(f.name).replace(/'/g, "\\'") + '\',\'' + esc(w).replace(/'/g, "\\'") + '\')">' +
    esc(w) + '<span class="tag">' + esc(f.name) + '</span></div>').join('');
  document.getElementById('fileWords').innerHTML =
    '<div style="font-size:13px;color:var(--sub)">' + esc(f.name) + '（' + f.count + ' 个主词）</div>' +
    '<div class="wordlist">' + rows + '</div>';
  document.getElementById('fileWords').classList.remove('hidden');
  document.getElementById('fileWordsEmpty').classList.add('hidden');
  staggerIn(document.getElementById('fileWords'), '.wordrow', 18, 'anim-fade');
}

function showListWord(fname, w){
  const key = w.toLowerCase();
  const disp = LOC_DISPLAY[key] || w;
  const rr = findRootRef(key);
  const r = rr ? fileById['待编辑：' + rr.name] : null;
  document.getElementById('listDetail').innerHTML =
    '<div class="chips"><span class="chip" style="cursor:pointer" onclick="showFile(\'' + esc(fname).replace(/'/g, "\\'") + '\')">← 返回 ' + esc(fname) + '</span></div>' +
    locBlock(key) + wordBlock(r, disp, false, true);
  document.getElementById('listDetail').classList.remove('hidden');
  document.getElementById('listDetailEmpty').classList.add('hidden');
  popIn(document.getElementById('listDetail'));
}

function switchTab(name){
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  ['index','search','list','net'].forEach(id => {
    const el = document.getElementById('tab-' + id);
    const show = id === name;
    el.classList.toggle('hidden', !show);
    if (show) popIn(el);
  });
  if (name === 'list') renderFileList(document.getElementById('q3').value);
  if (name === 'net') {
    renderNetRootList(document.getElementById('qNet').value);
    if (!window.__netInit) {
      window.__netInit = true;
      if (roots.length) selectTreeRoot(roots[0].name);
    }
  }
}

function showNetView(v){
  document.getElementById('viewTree').classList.toggle('hidden', v !== 'tree');
  document.getElementById('viewLineage').classList.toggle('hidden', v !== 'lineage');
  document.getElementById('viewNet').classList.toggle('hidden', v !== 'net');
  document.getElementById('btnTree').classList.toggle('active', v === 'tree');
  document.getElementById('btnLineage').classList.toggle('active', v === 'lineage');
  document.getElementById('btnNet').classList.toggle('active', v === 'net');
}

function renderNetRootList(q){
  const s = (q || '').trim().toLowerCase();
  const list = roots.filter(r => !s || r.name.toLowerCase().includes(s) || r.root.toLowerCase().includes(s) || r.words.some(w => w.toLowerCase().includes(s)) || r.derivatives.some(w => w.toLowerCase().includes(s)));
  document.getElementById('netRootList').innerHTML = list.map(r =>
    '<div class="wordrow" onclick="selectTreeRoot(\'' + esc(r.name).replace(/'/g, "\\'") + '\')">' +
    '<b>' + esc(r.root) + '</b><span class="tag">' + esc(r.category) + ' · ' + r.count + ' 词条</span></div>'
  ).join('') || '<p style="color:var(--sub)">没有匹配的词根。</p>';
  staggerIn(document.getElementById('netRootList'), '.wordrow', 18, 'anim-fade');
}

function selectTreeRoot(name){
  const r = fileById['待编辑：' + name];
  if (!r) return;
  document.getElementById('netDetail').classList.add('hidden');
  renderLineage(name);
  const orderEntries = (r.order && r.order.length) ? r.order : [
    ...r.words.map(w => ['main', w]),
    ...r.derivatives.map(w => ['deriv', w])
  ];
  const groups = [];
  let cur = null;
  orderEntries.forEach(([kind, w]) => {
    if (kind === 'main') { cur = {main: w, derivs: []}; groups.push(cur); }
    else if (cur) cur.derivs.push(w);
    else groups.push({main: null, derivs: [w]});
  });
  const qn = esc(r.name).replace(/'/g, "\\'");
  const wordLis = groups.map(g => {
    const mainNode = g.main ? '<div class="hnode hword" onclick="treeDetail(this,\'' + qn + '\',\'' + esc(g.main).replace(/'/g, "\\'") + '\')">' + esc(g.main) + '</div>' : '';
    const derivUl = g.derivs.length ? '<ul class="hderivs">' + g.derivs.map(d =>
      '<li><div class="hnode hderiv" onclick="treeDetail(this,\'' + qn + '\',\'' + esc(d).replace(/'/g, "\\'") + '\')">' + esc(d) + '</div></li>'
    ).join('') + '</ul>' : '';
    return '<li><div class="htree-row"><div class="hgroup">' + mainNode + derivUl + '</div></div></li>';
  }).join('');
  const rootNode = '<li><div class="htree-row"><div class="hnode hroot" onclick="treeRootDetail(this,\'' + qn + '\')">' + esc(r.root) + '</div>' +
    (wordLis ? '<ul class="hlevel">' + wordLis + '</ul>' : '') + '</div></li>';
  const treeBox = document.getElementById('netTreeBox');
  treeBox.innerHTML = '<div class="tree-canvas"><ul class="htree">' + rootNode + '</ul></div>';
  staggerIn(treeBox, '.htree-row', 45);
  if (!window.__treeInit) { window.__treeInit = true; fitTree(); } else { applyTreeTransform(); }
  drawTreeLinks();
}

function drawTreeLinks(){
  const box = document.getElementById('netTreeBox');
  const c = box ? box.querySelector('.tree-canvas') : null;
  if (!box || !c) return;
  let svg = c.querySelector('#treeLinks');
  if (!svg) {
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.id = 'treeLinks';
    c.insertBefore(svg, c.firstChild);
  }
  const cRect = c.getBoundingClientRect();
  const z = treeZoom || 1;
  const sx = c.scrollLeft || 0, sy = c.scrollTop || 0;
  const links = [];
  const root = box.querySelector('.hnode.hroot');
  box.querySelectorAll('.hgroup').forEach(g => {
    const w = g.querySelector('.hnode.hword');
    if (root && w) links.push({a: root, b: w, kind: 'root'});
    g.querySelectorAll('.hnode.hderiv').forEach(d => { if (w) links.push({a: w, b: d, kind: 'deriv'}); });
  });
  const paths = links.map((lnk, i) => {
    const ar = lnk.a.getBoundingClientRect(), br = lnk.b.getBoundingClientRect();
    const x1 = (ar.right - cRect.left + sx) / z, y1 = ((ar.top + ar.bottom) / 2 - cRect.top + sy) / z;
    const x2 = (br.left - cRect.left + sx) / z, y2 = ((br.top + br.bottom) / 2 - cRect.top + sy) / z;
    const jx = lnk.kind === 'root' ? x1 + 48 : (x1 + x2) / 2;
    const d = 'M ' + x1 + ' ' + y1 + ' H ' + jx + ' V ' + y2 + ' H ' + x2;
    return '<path class="tree-curve" style="animation-delay:' + (i * 45) + 'ms" d="' + d + '"/>';
  }).join('');
  const cw = Math.max(c.scrollWidth, 1), ch = Math.max(c.scrollHeight, 1);
  svg.setAttribute('viewBox', '0 0 ' + cw + ' ' + ch);
  svg.setAttribute('width', cw);
  svg.setAttribute('height', ch);
  svg.innerHTML = '<defs><linearGradient id="curveGrad" x1="0" y1="0" x2="1" y2="0">' +
    '<stop offset="0%" stop-color="#0b8fe8"/><stop offset="100%" stop-color="#00e5ff"/>' +
    '</linearGradient></defs>' + paths;
}

let treeZoom = 0.8, treeX = 16, treeY = 16, treeMoved = 0;
function applyTreeTransform(){
  const c = document.querySelector('#netTreeBox .tree-canvas');
  if (c) c.style.transform = 'translate(' + treeX + 'px,' + treeY + 'px) scale(' + treeZoom + ')';
}
function fitTree(){
  const box = document.getElementById('netTreeBox');
  const c = box ? box.querySelector('.tree-canvas') : null;
  if (!box || !c) return;
  const cw = c.scrollWidth, ch = c.scrollHeight;
  const z = Math.min(1, (box.clientWidth - 24) / cw, (box.clientHeight - 24) / ch);
  treeZoom = Math.max(0.25, z);
  treeX = Math.max(8, (box.clientWidth - cw * treeZoom) / 2);
  treeY = 16;
  applyTreeTransform();
}
function initTreePanZoom(){
  const box = document.getElementById('netTreeBox');
  if (!box) return;
  box.addEventListener('wheel', e => {
    e.preventDefault();
    const rect = box.getBoundingClientRect();
    const cx = e.clientX - rect.left, cy = e.clientY - rect.top;
    const old = treeZoom;
    treeZoom = Math.min(2.5, Math.max(0.25, treeZoom * (e.deltaY < 0 ? 1.12 : 0.89)));
    treeX = cx - (cx - treeX) * (treeZoom / old);
    treeY = cy - (cy - treeY) * (treeZoom / old);
    applyTreeTransform();
  }, {passive:false});
  let down = false, panning = false, lastX = 0, lastY = 0;
  box.addEventListener('mousedown', e => {
    if (e.button !== 0) return;
    down = true; panning = false; treeMoved = 0; lastX = e.clientX; lastY = e.clientY;
  });
  window.addEventListener('mousemove', e => {
    if (!down) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    treeMoved += Math.abs(dx) + Math.abs(dy);
    if (!panning && treeMoved > 4) panning = true;
    if (panning) {
      box.classList.add('dragging');
      treeX += dx; treeY += dy;
      applyTreeTransform();
    }
    lastX = e.clientX; lastY = e.clientY;
  });
  const endDrag = () => { down = false; box.classList.remove('dragging'); };
  window.addEventListener('mouseup', endDrag);
  box.addEventListener('click', e => { if (treeMoved > 6) { e.stopPropagation(); e.preventDefault(); } treeMoved = 0; }, true);
  box.addEventListener('dblclick', e => {
    if (e.target.closest('.hnode')) return;
    fitTree();
  });
}
initTreePanZoom();

function renderLineage(name){
  const r = fileById['待编辑：' + name];
  if (!r) return;
  const lg = r.lineage || {};
  const nodes = [];
  if (lg.pie) nodes.push({t: '原始印欧语', label: '*' + lg.pie, cls: 'pie'});
  if (lg.source_lang) nodes.push({t: lg.source_lang, label: lg.source_word, cls: 'src'});
  nodes.push({t: '词根', label: r.root, cls: 'root'});
  nodes.push({t: '英语词族', label: r.count + ' 词', cls: 'src'});
  const chain = nodes.map((n, i) =>
    (i ? '<span class="lg-arrow">→</span>' : '') +
    '<div class="lg-node ' + n.cls + '"' + (n.cls === 'root' ? ' onclick="treeRootDetail(this,\'' + esc(r.name).replace(/'/g, "\\'") + '\')"' : '') + '>' +
    '<div class="lg-lang">' + esc(n.t) + '</div><div class="lg-word">' + esc(n.label) + '</div></div>'
  ).join('');
  const words = (r.words || []).map(w =>
    '<span class="chip" style="cursor:pointer" onclick="treeDetail(this,\'' + esc(r.name).replace(/'/g, "\\'") + '\',\'' + esc(w).replace(/'/g, "\\'") + '\')">' + esc(w) + '</span>').join('');
  const links = (r.links || []).map(l => {
    const t = fileById[l];
    return t ? '<span class="chip" style="cursor:pointer" onclick="selectTreeRoot(\'' + esc(t.name).replace(/'/g, "\\'") + '\')">' + esc(t.root) + '</span>' : '';
  }).join('');
  let html = '<div class="lg-chain">' + chain + '</div>';
  if (lg.cognate) html += '<div class="lg-note">💡 同源词：' + esc(lg.cognate) + '</div>';
  if (words) html += '<div class="lg-fam"><div class="lab">词族（点击词查看详解）</div><div class="chips">' + words + '</div></div>';
  if (links) html += '<div class="lg-fam"><div class="lab">关联词根</div><div class="chips">' + links + '</div></div>';
  document.getElementById('netLineageBox').innerHTML = html;
  staggerIn(document.getElementById('netLineageBox'), '.lg-node', 130);
  staggerIn(document.getElementById('netLineageBox'), '.lg-fam', 200, 'anim-fade');
}

function treeDetail(el, rootName, w){
  document.querySelectorAll('#netTreeBox .hnode').forEach(n => n.classList.remove('active'));
  const box = document.getElementById('netDetail');
  if (el.classList.contains('active')) { el.classList.remove('active'); box.classList.add('hidden'); return; }
  el.classList.add('active');
  const r = fileById['待编辑：' + rootName];
  const key = w.toLowerCase();
  const disp = LOC_DISPLAY[key] || w;
  box.innerHTML = wordBlock(r, disp, false, false);
  box.classList.remove('hidden');
  popIn(box);
}

function treeRootDetail(el, name){
  document.querySelectorAll('#netTreeBox .hnode').forEach(n => n.classList.remove('active'));
  const box = document.getElementById('netDetail');
  if (el.classList.contains('active')) { el.classList.remove('active'); box.classList.add('hidden'); return; }
  el.classList.add('active');
  const r = fileById['待编辑：' + name];
  const links = (r.links || []).map(l => {
    const target = fileById[l];
    if (!target) return '';
    return '<span class="chip" style="cursor:pointer" onclick="selectTreeRoot(\'' + esc(target.name).replace(/'/g, "\\'") + '\')">→ ' + esc(target.root) + '</span>';
  }).join('');
  box.innerHTML =
    '<h2>' + esc(r.root) + '</h2>' +
    (r.meaning ? '<div class="root-meaning" style="margin-bottom:6px">' + esc(r.meaning) + '</div>' : '') +
    '<div class="file">' + esc(r.file) + '</div>' +
    '<div style="margin:8px 0"><button class="btn" onclick="switchTab(\'index\');showDetail(\'' + esc(r.name).replace(/'/g, "\\'") + '\')">在词根索引查看</button></div>' +
    (links ? '<div style="font-size:13px;color:var(--sub);margin-top:8px">关联词根（点击切换树）</div><div class="chips">' + links + '</div>' : '');
  box.classList.remove('hidden');
  popIn(box);
}

document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => switchTab(t.dataset.tab)));
document.getElementById('q').addEventListener('input', e => renderList(e.target.value));
document.getElementById('q2').addEventListener('input', e => searchWords(e.target.value));
document.getElementById('q3').addEventListener('input', e => renderFileList(e.target.value));
document.getElementById('qNet').addEventListener('input', e => renderNetRootList(e.target.value));
renderList('');
const toTop = document.getElementById('toTop');
window.addEventListener('scroll', () => toTop.classList.toggle('show', (window.scrollY || document.documentElement.scrollTop) > 500), {passive:true});
toTop.addEventListener('click', () => window.scrollTo({top:0, behavior:'smooth'}));
window.addEventListener('resize', () => {
  const tb = document.getElementById('tab-net');
  if (tb && !tb.classList.contains('hidden')) drawTreeLinks();
});
</script>
<button id="toTop" title="回到顶部" aria-label="回到顶部">↑</button>
</body>
</html>
"""


def main():
    roots = parse_roots()
    loc, wmeta, files, wlinks = parse_word_index()
    words_all = {w.lower() for r in roots for w in r["words"] + r["derivatives"]} | {w.lower() for w in loc}
    dicts = load_dicts(words_all)
    coca = load_coca(words_all)
    data = {
        "roots": roots,
        "loc": loc,
        "wmeta": wmeta,
        "files": files,
        "wlinks": wlinks,
        "dicts": dicts,
        "coca": coca,
        "uniq": len(words_all),
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    net_svg, net_legend = render_net(roots)
    html = PAGE.replace("__DATA__", payload).replace("__NET_SVG__", net_svg).replace("__NET_LEGEND__", net_legend)
    OUT_HTML.write_text(html, encoding="utf-8")
    total_words = sum(len(r["words"]) + len(r["derivatives"]) for r in roots)
    print(f"完成：{len(roots)} 个词根文件，{total_words} 个词条，全库单词 {len(words_all)}，词典词条 {sum(len(v) for v in dicts.values())} 条")
    print(f"输出：{OUT_HTML}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""词典库导入器：把 词典库/ 下所有 .mdx 解析成本地 JSON，并解析 COCA 词频表。
以后下载新的 mdx，放进 词典库/ 文件夹后重新运行本脚本即可。
用法：py 词典导入.py
"""
import html
import json
import re
import struct
import sys
import zlib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
DICT_DIR = BASE / "词典库"
COCA_TXT = DICT_DIR / "Coca高频词汇(单词表).txt"


# ---------- ripemd128（来自 zhansliu/writemdict，GPL-3） ----------

def _f(j, x, y, z):
    if j < 16:
        return x ^ y ^ z
    elif j < 32:
        return (x & y) | (z & ~x)
    elif j < 48:
        return (x | (0xFFFFFFFF & ~y)) ^ z
    return (x & z) | (y & ~z)


def _K(j):
    return (0, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC)[j // 16]


def _Kp(j):
    return (0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0)[j // 16]


_r = [
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
    7, 4, 13, 1, 10, 6, 15, 3, 12, 0, 9, 5, 2, 14, 11, 8,
    3, 10, 14, 4, 9, 15, 8, 1, 2, 7, 0, 6, 13, 11, 5, 12,
    1, 9, 11, 10, 0, 8, 12, 4, 13, 3, 7, 15, 14, 5, 6, 2,
]
_rp = [
    5, 14, 7, 0, 9, 2, 11, 4, 13, 6, 15, 8, 1, 10, 3, 12,
    6, 11, 3, 7, 0, 13, 5, 10, 14, 15, 8, 12, 4, 9, 1, 2,
    15, 5, 1, 3, 7, 14, 6, 9, 11, 8, 12, 2, 10, 0, 4, 13,
    8, 6, 4, 1, 3, 11, 15, 0, 5, 12, 2, 13, 9, 7, 10, 14,
]
_s = [
    11, 14, 15, 12, 5, 8, 7, 9, 11, 13, 14, 15, 6, 7, 9, 8,
    7, 6, 8, 13, 11, 9, 7, 15, 7, 12, 15, 9, 11, 7, 13, 12,
    11, 13, 6, 7, 14, 9, 13, 15, 14, 8, 13, 6, 5, 12, 7, 5,
    11, 12, 14, 15, 14, 15, 9, 8, 9, 14, 5, 6, 8, 6, 5, 12,
]
_sp = [
    8, 9, 9, 11, 13, 15, 15, 5, 7, 7, 8, 11, 14, 14, 12, 6,
    9, 13, 15, 7, 12, 8, 9, 11, 7, 7, 12, 7, 6, 15, 13, 11,
    9, 7, 15, 11, 8, 6, 6, 14, 12, 13, 5, 14, 13, 13, 7, 5,
    15, 5, 8, 11, 14, 14, 6, 14, 6, 9, 12, 9, 12, 5, 15, 8,
]


def _ripemd128(message):
    h0, h1, h2, h3 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    origlen = len(message)
    padlength = 64 - ((origlen - 56) % 64)
    message += b"\x80" + b"\x00" * (padlength - 1) + struct.pack("<Q", origlen * 8)
    for i in range(0, len(message), 64):
        X = [struct.unpack("<L", message[i + j:i + j + 4])[0] for j in range(0, 64, 4)]
        A, B, C, D = h0, h1, h2, h3
        Ap, Bp, Cp, Dp = h0, h1, h2, h3
        for j in range(64):
            T = (A + _f(j, B, C, D) + X[_r[j]] + _K(j)) & 0xFFFFFFFF
            T = (T << _s[j] | T >> (32 - _s[j])) & 0xFFFFFFFF
            A, D, C, B = D, C, B, T
            T = (Ap + _f(63 - j, Bp, Cp, Dp) + X[_rp[j]] + _Kp(j)) & 0xFFFFFFFF
            T = (T << _sp[j] | T >> (32 - _sp[j])) & 0xFFFFFFFF
            Ap, Dp, Cp, Bp = Dp, Cp, Bp, T
        T = (h1 + C + Dp) & 0xFFFFFFFF
        h1 = (h2 + D + Ap) & 0xFFFFFFFF
        h2 = (h3 + A + Bp) & 0xFFFFFFFF
        h3 = (h0 + B + Cp) & 0xFFFFFFFF
        h0 = T
    return struct.pack("<LLLL", h0, h1, h2, h3)


# ---------- MDX 解析（zlib 版，v2.0+） ----------

def _fast_decrypt(data, key):
    b = bytearray(data)
    key = bytearray(key)
    previous = 0x36
    for i in range(len(b)):
        t = (b[i] >> 4 | b[i] << 4) & 0xFF
        t = t ^ previous ^ (i & 0xFF) ^ key[i % len(key)]
        previous = b[i]
        b[i] = t
    return bytes(b)


def _mdx_decrypt(comp_block):
    key = _ripemd128(comp_block[4:8] + struct.pack("<L", 0x3695))
    return comp_block[0:8] + _fast_decrypt(comp_block[8:], key)


class _LZO1X:
    """纯 Python 的 LZO1X-1 解压器（移植自 wordhub 内置的 miniLZO 实现）。"""

    BLOCK = 4096

    def __init__(self, data, decompressed_size=None):
        self.buf = data
        self.ip = 0
        if decompressed_size and decompressed_size > 0:
            self.out = bytearray(decompressed_size)
        else:
            self.out = bytearray(len(data) + (self.BLOCK - len(data) % self.BLOCK))
        self.op = 0
        self.t = 0
        self.m_pos = 0
        self.skip_flag = False

    def _ensure(self, n):
        if len(self.out) < n:
            self.out.extend(b"\x00" * (n - len(self.out)))

    def _match_done(self):
        self.t = self.buf[self.ip - 2] & 3
        return self.t

    def _match_next(self):
        self._ensure(self.op + 3)
        self.out[self.op] = self.buf[self.ip]
        self.op += 1
        self.ip += 1
        if self.t > 1:
            self.out[self.op] = self.buf[self.ip]
            self.op += 1
            self.ip += 1
            if self.t > 2:
                self.out[self.op] = self.buf[self.ip]
                self.op += 1
                self.ip += 1
        self.t = self.buf[self.ip]
        self.ip += 1

    def _copy_match(self):
        self.t += 2
        self._ensure(self.op + self.t)
        for _ in range(self.t):
            self.out[self.op] = self.out[self.m_pos]
            self.op += 1
            self.m_pos += 1

    def _copy_from_buf(self):
        self._ensure(self.op + self.t)
        self.out[self.op:self.op + self.t] = self.buf[self.ip:self.ip + self.t]
        self.op += self.t
        self.ip += self.t

    def _match(self):
        """匹配阶段。返回 True 表示遇到 EOF 标记（解压成功）。"""
        while True:
            if self.t >= 64:
                self.m_pos = self.op - 1
                self.m_pos -= (self.t >> 2) & 7
                self.m_pos -= self.buf[self.ip] << 3
                self.ip += 1
                self.t = (self.t >> 5) - 1
                self._copy_match()
                if self._match_done() == 0:
                    return False
                self._match_next()
                continue
            if self.t >= 32:
                self.t &= 31
                if self.t == 0:
                    while self.buf[self.ip] == 0:
                        self.t += 255
                        self.ip += 1
                    self.t += 31 + self.buf[self.ip]
                    self.ip += 1
                self.m_pos = self.op - 1
                self.m_pos -= (self.buf[self.ip] >> 2) + (self.buf[self.ip + 1] << 6)
                self.ip += 2
            elif self.t >= 16:
                self.m_pos = self.op
                self.m_pos -= (8 & self.t) << 11
                self.t &= 7
                if self.t == 0:
                    while self.buf[self.ip] == 0:
                        self.t += 255
                        self.ip += 1
                    self.t += 7 + self.buf[self.ip]
                    self.ip += 1
                self.m_pos -= (self.buf[self.ip] >> 2) + (self.buf[self.ip + 1] << 6)
                self.ip += 2
                if self.m_pos == self.op:
                    return True  # EOF 标记
                self.m_pos -= 16384
            else:
                self.m_pos = self.op - 1
                self.m_pos -= self.t >> 2
                self.m_pos -= self.buf[self.ip] << 2
                self.ip += 1
                self._ensure(self.op + 2)
                self.out[self.op] = self.out[self.m_pos]
                self.op += 1
                self.m_pos += 1
                self.out[self.op] = self.out[self.m_pos]
                self.op += 1
                if self._match_done() == 0:
                    return False
                self._match_next()
                continue
            self._copy_match()
            if self._match_done() == 0:
                return False
            self._match_next()

    def decompress(self):
        if self.buf[self.ip] > 17:
            self.t = self.buf[self.ip] - 17
            self.ip += 1
            if self.t < 4:
                self._match_next()
                if self._match():
                    return bytes(self.out[:self.op])
            else:
                self._copy_from_buf()
                self.skip_flag = True
        while True:
            if self.skip_flag:
                self.skip_flag = False
            else:
                self.t = self.buf[self.ip]
                self.ip += 1
                if self.t >= 16:
                    if self._match():
                        return bytes(self.out[:self.op])
                    continue
                if self.t == 0:
                    while self.buf[self.ip] == 0:
                        self.t += 255
                        self.ip += 1
                    self.t += 15 + self.buf[self.ip]
                    self.ip += 1
                self.t += 3
                self._copy_from_buf()
            self.t = self.buf[self.ip]
            self.ip += 1
            if self.t < 16:
                self.m_pos = self.op - 2049
                self.m_pos -= self.t >> 2
                self.m_pos -= self.buf[self.ip] << 2
                self.ip += 1
                self._ensure(self.op + 3)
                self.out[self.op] = self.out[self.m_pos]
                self.op += 1
                self.m_pos += 1
                self.out[self.op] = self.out[self.m_pos]
                self.op += 1
                self.m_pos += 1
                self.out[self.op] = self.out[self.m_pos]
                self.op += 1
                self.m_pos += 1
                if self._match_done() == 0:
                    continue
                self._match_next()
            if self._match():
                return bytes(self.out[:self.op])


def _decompress_block(block, decompressed_size=None):
    info = struct.unpack("<I", block[:4])[0]
    method = info & 0xF
    data = block[8:]
    if method == 0:
        return data
    if method == 2:
        return zlib.decompress(data)
    if method == 1:
        return _LZO1X(data, decompressed_size).decompress()
    raise RuntimeError(f"不支持的压缩类型：{method}（块头 {block[:4]!r}）")


def read_mdx(path):
    data = Path(path).read_bytes()
    header_size = struct.unpack(">I", data[0:4])[0]
    header_bytes = data[4:4 + header_size]
    try:
        ver = float(re.search(r'GeneratedByEngineVersion="([\d.]+)"', header_bytes[:-2].decode("utf-16", errors="ignore")).group(1))
    except Exception:
        ver = 2.0
    if ver < 2.0:
        return _read_mdx_v1(data, header_bytes)
    return _read_mdx_v2(data, header_bytes)


def _read_mdx_v1(data, header_bytes):
    """MDX 引擎 1.x（LZO 压缩，4 字节数字）。"""
    header_text = header_bytes.decode("utf-16", errors="ignore")
    m = re.search(r'Encoding="([^"]*)"', header_text)
    encoding = (m.group(1) if m else "UTF-8").upper()
    if encoding.startswith("UTF-16"):
        text_width, delimiter = 2, b"\x00\x00"
    else:
        text_width, delimiter = 1, b"\x00"
    if encoding == "GBK":
        encoding = "GB18030"

    header_size = struct.unpack(">I", data[0:4])[0]
    pos = 4 + header_size + 4  # 头部 + 校验
    num_key_blocks, num_entries, kbi_size, kb_size = struct.unpack(
        ">IIII", data[pos:pos + 16]
    )
    pos += 16
    kbi = data[pos:pos + kbi_size]
    pos += kbi_size

    # 键块信息：v1 是未压缩的原始数据
    info_list = []
    i = 0
    while i < len(kbi):
        n_entries = struct.unpack(">I", kbi[i:i + 4])[0]
        i += 4
        hsz = kbi[i]
        i += 1 + hsz
        tsz = kbi[i]
        i += 1 + tsz
        csize = struct.unpack(">I", kbi[i:i + 4])[0]
        dsize = struct.unpack(">I", kbi[i:i + 4])[0]
        i += 8
        info_list.append((n_entries, csize, dsize))
    if len(info_list) != num_key_blocks:
        raise RuntimeError(f"键块数不匹配：{len(info_list)} != {num_key_blocks}")

    key_list = []
    kp = 0
    for n_entries, csize, dsize in info_list:
        kb = _decompress_block(data[pos + kp:pos + kp + csize], dsize)
        kp += csize
        j = 0
        for _ in range(n_entries):
            key_id = struct.unpack(">I", kb[j:j + 4])[0]
            j += 4
            end = kb.find(delimiter, j)
            key_text = kb[j:end].decode(encoding, errors="ignore")
            j = end + text_width
            key_list.append((key_id, key_text))
    if len(key_list) != num_entries:
        raise RuntimeError(f"词条数不匹配：{len(key_list)} != {num_entries}")

    rpos = pos + kb_size
    num_rb, num_entries2, rbi_size, rb_size = struct.unpack(
        ">IIII", data[rpos:rpos + 16]
    )
    if num_entries2 != num_entries:
        raise RuntimeError(f"记录数不匹配：{num_entries2} != {num_entries}")
    rp = rpos + 16
    rinfo = []
    for _ in range(num_rb):
        csize, dsize = struct.unpack(">II", data[rp:rp + 8])
        rp += 8
        rinfo.append((csize, dsize))
    if rp - (rpos + 16) != rbi_size:
        raise RuntimeError(f"记录索引大小不匹配：{rp - (rpos + 16)} != {rbi_size}")

    entries = []
    offset = 0
    ki = 0
    for csize, dsize in rinfo:
        rb = _decompress_block(data[rp:rp + csize], dsize)
        rp += csize
        while ki < len(key_list):
            start, key_text = key_list[ki]
            if start - offset >= len(rb):
                break
            end = key_list[ki + 1][0] if ki + 1 < len(key_list) else len(rb) + offset
            rec = rb[start - offset:end - offset].decode(encoding, errors="ignore").strip("\x00")
            entries.append((key_text, rec))
            ki += 1
        offset += len(rb)
    return header_bytes, entries


def _read_mdx_v2(data, header_bytes):
    """MDX 引擎 2.0+（zlib 压缩，8 字节数字）。"""
    header_size = struct.unpack(">I", data[0:4])[0]
    pos = 4 + header_size + 4

    num_key_blocks, num_entries, _, kbi_size, kb_size = struct.unpack(
        ">QQQQQ", data[pos:pos + 40]
    )
    pos += 40 + 4
    kbi_comp = data[pos:pos + kbi_size]
    pos += kbi_size
    kb_comp = data[pos:pos + kb_size]
    pos += kb_size
    record_offset = pos

    kbi = zlib.decompress(_mdx_decrypt(kbi_comp)[8:])
    info_list = []
    i = 0
    while i < len(kbi):
        n_entries = struct.unpack(">Q", kbi[i:i + 8])[0]
        i += 8
        hsize = struct.unpack(">H", kbi[i:i + 2])[0]
        i += 2 + hsize + 1
        tsize = struct.unpack(">H", kbi[i:i + 2])[0]
        i += 2 + tsize + 1
        csize = struct.unpack(">Q", kbi[i:i + 8])[0]
        dsize = struct.unpack(">Q", kbi[i:i + 8])[0]
        i += 16
        info_list.append((n_entries, csize, dsize))

    key_list = []
    i = 0
    for n_entries, csize, dsize in info_list:
        kb = _decompress_block(kb_comp[i:i + csize], dsize)
        i += csize
        j = 0
        for _ in range(n_entries):
            key_id = struct.unpack(">Q", kb[j:j + 8])[0]
            j += 8
            end = kb.find(b"\x00", j)
            key_text = kb[j:end].decode("utf-8", errors="ignore")
            j = end + 1
            key_list.append((key_id, key_text))
    assert len(key_list) == num_entries

    rpos = record_offset
    num_record_blocks, num_entries2, _, rb_size = struct.unpack(">QQQQ", data[rpos:rpos + 32])
    rpos += 32
    rinfo = []
    for _ in range(num_record_blocks):
        csize, dsize = struct.unpack(">QQ", data[rpos:rpos + 16])
        rpos += 16
        rinfo.append((csize, dsize))

    entries = []
    offset = 0
    ki = 0
    for csize, dsize in rinfo:
        rb = _decompress_block(data[rpos:rpos + csize], dsize)
        rpos += csize
        while ki < len(key_list):
            start, key_text = key_list[ki]
            if start - offset >= len(rb):
                break
            end = key_list[ki + 1][0] if ki + 1 < len(key_list) else len(rb) + offset
            rec = rb[start - offset:end - offset].decode("utf-8", errors="ignore").strip("\x00")
            entries.append((key_text, rec))
            ki += 1
        offset += len(rb)
    return header_bytes, entries


def html_to_text(raw):
    text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    text = re.sub(r"</(p|div|tr|li)>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def convert_mdx(mdx_path):
    _, entries = read_mdx(mdx_path)
    data = {}
    for key, val in entries:
        if not val.strip():
            continue
        text = html_to_text(val)
        if text:
            data[key.lower()] = text
    out = mdx_path.with_suffix(".json")
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(entries), len(data), out


def parse_coca(txt_path):
    data = {}
    lines = txt_path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for i, line in enumerate(lines):
        if "@" not in line:
            continue
        parts = line.split("@")
        word = parts[1].strip().lower()
        if not word:
            continue
        rank = parts[0].strip()
        ipa = parts[2].strip() if len(parts) > 2 else ""
        zh = lines[i + 1].strip() if i + 1 < len(lines) else ""
        data[word] = {
            "rank": int(rank) if rank.isdigit() else 0,
            "ipa": ipa,
            "zh": zh,
        }
    out = DICT_DIR / "coca.json"
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(data), out


def main():
    if not DICT_DIR.exists():
        print(f"找不到词典库：{DICT_DIR}")
        return
    for mdx in sorted(DICT_DIR.glob("*.mdx")):
        try:
            n, m, out = convert_mdx(mdx)
            print(f"{mdx.stem}：{n} 条 → 有效 {m} 条 → {out.name}")
        except Exception as e:
            print(f"{mdx.stem}：解析失败 {e}")
    if COCA_TXT.exists():
        n, out = parse_coca(COCA_TXT)
        print(f"COCA 词频表：{n} 个单词 → {out.name}")


if __name__ == "__main__":
    main()

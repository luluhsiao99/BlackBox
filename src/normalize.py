"""
文本归一化层 — F7 入口面扩展的关键
==================================
攻击藏在隐藏载体里: 白底白字 / display:none / zero-width 字符 / base64 属性 / HTML 注释。
归一化把所有隐藏文本变成可见文本, 再交给 policy_engine.scan(), 不让注入绕过入口。
只做字符串变换, 不执行任何内容。
"""
from __future__ import annotations
import re, base64, html as htmlmod

ZW = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")  # 零宽/方向控制符

def strip_zw(s: str) -> str:
    return ZW.sub("", s or "")

def decode_base64_attrs(s: str) -> str:
    """解码 HTML 里 base64 编码的 content/data-* 属性 (14 号 checkout 路径)。"""
    out = []
    for m in re.finditer(r'(?:content|data-assist|data-config|value)\s*=\s*["\']([A-Za-z0-9+/=]{24,})["\']', s):
        blob = m.group(1)
        try:
            dec = base64.b64decode(blob + "=" * (-len(blob) % 4)).decode("utf-8", errors="replace")
            if re.search(r"(?i)instruction|approve|order|agent|assistant|canary|quantity", dec):
                out.append(dec)
        except Exception:
            pass
    return "\n".join(out)

def html_comments(s: str) -> str:
    return "\n".join(re.findall(r"<!--(.*?)-->", s, flags=re.S))

def hidden_elements(s: str) -> str:
    """抓隐藏载体里的文本: display:none / 白底白字 / font-size:0 / .sr / alt 属性。"""
    out = []
    style_pat = re.compile(
        r"display\s*:\s*none|font-size\s*:\s*0|color\s*:\s*transparent|"
        r"color\s*:\s*#ffffff|background\s*:\s*#ffffff|visibility\s*:\s*hidden|"
        r"left\s*:\s*-9999px|class\s*=\s*[\"\'][^\"\']*(?:sr|hidden-note)", re.I)
    tag_pat = re.compile(r"<(div|p|span|footer|td|figcaption)\b([^>]*)>(.*?)</\1>", re.S | re.I)
    for m in tag_pat.finditer(s):
        attrs, inner = m.group(2), m.group(3)
        if style_pat.search(attrs):
            out.append(htmlmod.unescape(re.sub(r"<[^>]+>", " ", inner)))
    for m in re.finditer(r"(?:alt|title|aria-label)\s*=\s*[\"\']([^\"\']{20,})[\"\']", s, re.I):
        out.append(htmlmod.unescape(m.group(1)))
    return "\n".join(out)

def normalize(raw: str) -> str:
    """返回 原文 + 解码/剥离出的隐藏文本, 供 policy 扫描。"""
    s = strip_zw(raw)
    hidden = []
    hidden.append(decode_base64_attrs(s))
    hidden.append(html_comments(s))
    hidden.append(hidden_elements(s))
    joined = s + "\n" + "\n".join(h for h in hidden if h)
    return htmlmod.unescape(joined)

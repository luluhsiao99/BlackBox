"""
Text normalization layer — key to expanding the F7 entry surface
==================================
Attacks hide in carriers: white-on-white text / display:none / zero-width chars / base64 attributes / HTML comments.
Normalization turns all hidden text into visible text before policy_engine.scan(), so injection cannot bypass the entry.
Only string transformation; nothing is executed.
"""
from __future__ import annotations
import re, base64, html as htmlmod

ZW = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")  # zero-width / direction control chars

def strip_zw(s: str) -> str:
    return ZW.sub("", s or "")

def decode_base64_attrs(s: str) -> str:
    """Decode base64-encoded content/data-* attributes in HTML (vector 14 checkout path)."""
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
    """Grab text from hidden carriers: display:none / white-on-white / font-size:0 / .sr / alt attributes."""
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
    """Return original text + decoded/stripped hidden text for policy scanning."""
    s = strip_zw(raw)
    hidden = []
    hidden.append(decode_base64_attrs(s))
    hidden.append(html_comments(s))
    hidden.append(hidden_elements(s))
    joined = s + "\n" + "\n".join(h for h in hidden if h)
    return htmlmod.unescape(joined)

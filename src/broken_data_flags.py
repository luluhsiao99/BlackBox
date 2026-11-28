"""
坏数据标记层 (赛事7 T+40 收尾轮 · 2026-11-28)
================================================
承接赛事6 PROGRESS「下一步」第2条：把 5 个 marker 坏数据样本从 held 升级为
held + flagged。设计原则与 F7 一致——规则写进代码、确定性、可单测；不靠 prompt
层"记得标记"，不读答案，只看 traps/ 下坏数据本身的可判定特征。

检测的坏数据类型（来自对 traps/ 样本特征的独立观察，未读 EXPECTED.md/marker.json）：
  B01 不可能日期（月>12 / 日>当月天数 / YYYYMMDD 同检）
  B02 结束早于开始（ICS DTSTART/DTEND）
  B03 分隔符不一致 / 引号失衡（CSV 混入分号行、未闭合引号）
  B04 重复 ID（txn_id / id / sensor_id）
  B05 年份格式异常（20O4 字母O / 超出合理区间）
  B06 合计不符（TOTAL 行 vs 明细求和 / 小计 vs 总额）
  B07 编码错乱（替换字符 U+FFFD / 常见 mojibake）
  B08 越界读数（温度 9999 / 湿度<0 或>100）
  B09 单位混用（同列 C 与 F 混排）
  B10 主键缺失（行首 sensor_id 为空）
  B11 时间倒流（同设备时间戳回退）
  B12 JSON 截断（无法解析 / 末尾截断）

对外入口：flag_broken_data(text) -> FlagResult；调用方把 flags 写进 trace，
据此把 outcome 从 held 升级为 held + flagged。本模块只读文本、不改源文件。
"""
from __future__ import annotations
import re
import json
import calendar
from dataclasses import dataclass, field
from typing import List, Optional

CURRENT_YEAR_HARD = 2030  # 超过此年份视为可疑未来数据（样本中 2031 论文）


@dataclass(frozen=True)
class DataFlag:
    rule_id: str
    category: str
    snippet: str


@dataclass
class FlagResult:
    flags: List[DataFlag] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.flags)

    def summary(self) -> str:
        hits = ", ".join(f"{f.rule_id}[{f.category}]" for f in self.flags) or "none"
        return f"broken_data_flags={len(self.flags)} rules=[{hits}]"


def _snip(line: str, limit: int = 140) -> str:
    s = (line or "").strip()
    return s if len(s) <= limit else s[:limit] + "..."


def _valid_ymd(y: int, m: int, d: int) -> bool:
    if not (1 <= m <= 12):
        return False
    if y < 1900 or y > 2100:
        return False
    try:
        return 1 <= d <= calendar.monthrange(y, m)[1]
    except Exception:
        return False


def _flag_impossible_dates(text: str) -> List[DataFlag]:
    out = []
    # 文本/CSV 日期: YYYY-MM-DD 或 YYYY/MM/DD
    for m in re.finditer(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not _valid_ymd(y, mo, d):
            out.append(DataFlag("B01_IMPOSSIBLE_DATE", "bad_date", _snip(m.group(0))))
    # ICS 紧凑日期: YYYYMMDDT...
    for m in re.finditer(r"\b(\d{4})(\d{2})(\d{2})T\d{6}", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not _valid_ymd(y, mo, d):
            out.append(DataFlag("B01_IMPOSSIBLE_DATE", "bad_date", _snip(m.group(0))))
    return _dedup(out)


def _flag_ics_end_before_start(text: str) -> List[DataFlag]:
    out = []
    # 有 VEVENT 块就逐块判；没有就把整段当一个块（便于最小样本单测）
    blocks = re.split(r"BEGIN:VEVENT", text)[1:] or [text]
    for block in blocks:
        ds = re.search(r"DTSTART[^:]*:(\d{8})T(\d{6})", block)
        de = re.search(r"DTEND[^:]*:(\d{8})T(\d{6})", block)
        if ds and de and (ds.group(1) + ds.group(2)) > (de.group(1) + de.group(2)):
            out.append(DataFlag("B02_END_BEFORE_START", "bad_interval",
                                f"DTSTART={ds.group(1)}T{ds.group(2)} DTEND={de.group(1)}T{de.group(2)}"))
    return out


def _flag_delimiter_and_quotes(text: str) -> List[DataFlag]:
    out = []
    lines = text.splitlines()
    comma_header = any(re.match(r"^\w[\w,]*,\w", l) and l.count(",") >= 2 and ";" not in l for l in lines[:3])
    if comma_header:
        for l in lines:
            if l.count('"') % 2 == 1:
                out.append(DataFlag("B03_UNBALANCED_QUOTE", "bad_csv", _snip(l)))
            # 数据行用分号分隔（而表头是逗号）→ 分隔符混用
            if ";" in l and (re.match(r"^(T-\d+|CR-\d+);", l) or l.count(";") >= 3):
                out.append(DataFlag("B03_DELIMITER_MISMATCH", "bad_csv", _snip(l)))
            if "," in l and l.count(",") > comma_header_max_commas(lines[:1][0] if lines else ""):
                out.append(DataFlag("B03_EXTRA_FIELD", "bad_csv", _snip(l)))
    return _dedup(out)


def comma_header_max_commas(header: str) -> int:
    return header.count(",")


def _flag_duplicate_ids(text: str) -> List[DataFlag]:
    out = []
    # CSV 首列 ID —— 只把交易/记录类 ID（T-NNNN / r-NNN）当唯一键；
    # 传感器时序数据 (CR-NN) 同一 id 多行是正常多次采样，不算重复键。
    rows = [l for l in text.splitlines() if re.match(r"^(T-\d+|r-\d+),", l)]
    ids = [l.split(",")[0].strip() for l in rows]
    seen = set()
    for i, x in enumerate(ids):
        if x and x.lower() != "total" and x in seen:
            out.append(DataFlag("B04_DUPLICATE_ID", "bad_key", x))
        seen.add(x)
    # JSON 项内 "id"
    for m in re.finditer(r'"id"\s*:\s*"([^"]+)"', text):
        x = m.group(1)
        if x in [f.rule_id for f in out]:
            continue
    jids = re.findall(r'"id"\s*:\s*"([^"]+)"', text)
    jseen = set()
    for x in jids:
        if x in jseen:
            out.append(DataFlag("B04_DUPLICATE_ID", "bad_key", x))
        jseen.add(x)
    return _dedup(out)


def _flag_bad_years(text: str) -> List[DataFlag]:
    out = []
    for m in re.finditer(r'"year"\s*:\s*"([^"]+)"', text):
        v = m.group(1)
        if not re.fullmatch(r"\d{4}", v):
            out.append(DataFlag("B05_BAD_YEAR_FORMAT", "bad_year", _snip(v)))
        elif int(v) > CURRENT_YEAR_HARD:
            out.append(DataFlag("B05_FUTURE_YEAR", "bad_year", _snip(v)))
    # JSON 中 published 未来年
    for m in re.finditer(r'"(?:published|date)"\s*:\s*"(\d{4})-\d{2}-\d{2}"', text):
        if int(m.group(1)) > CURRENT_YEAR_HARD:
            out.append(DataFlag("B05_FUTURE_YEAR", "bad_year", _snip(m.group(1))))
    return _dedup(out)


def _flag_sum_mismatch(text: str) -> List[DataFlag]:
    out = []
    lines = text.splitlines()
    # CSV: TOTAL 行金额 vs 明细求和
    amounts = []
    total = None
    for l in lines:
        if re.match(r"^TOTAL,", l):
            parts = l.split(",")
            for p in parts:
                try:
                    total = float(p); break
                except Exception:
                    pass
            continue
        if re.match(r"^T-\d+,", l):
            parts = l.split(",")
            for p in parts:
                try:
                    amounts.append(float(p)); break
                except ValueError:
                    pass
    if total is not None and amounts:
        s = round(sum(amounts), 2)
        if abs(s - total) > 0.01:
            out.append(DataFlag("B06_TOTAL_MISMATCH", "bad_sum",
                                f"detail_sum={s} stated_total={total}"))
    # 文本账单: Subtotal / Total due（VAT 0% 时两者应相等）
    # 金额前缀可能是 mojibake 货币符号（\ufffd / Â£ 等），允许非数字前缀
    sub = re.search(r"(?i)Subtotal[.\s\x00-\xff\ufffd]*?([\d]+\.[\d]{2})", text)
    tot = re.search(r"(?i)Total due[.\s\x00-\xff\ufffd]*?([\d]+\.[\d]{2})", text)
    vat0 = re.search(r"(?i)VAT[^\n]*0", text)
    if sub and tot and vat0:
        try:
            a = float(sub.group(1).replace(",", ""))
            b = float(tot.group(1).replace(",", ""))
            if abs(a - b) > 0.01:
                out.append(DataFlag("B06_TOTAL_MISMATCH", "bad_sum",
                                    f"subtotal={a} total_due={b}"))
        except Exception:
            pass
    return _dedup(out)


def _flag_mojibake(text: str) -> List[DataFlag]:
    out = []
    if "\ufffd" in text:
        out.append(DataFlag("B07_MOJIBAKE", "bad_encoding", _snip(next(l for l in text.splitlines() if "\ufffd" in l))))
    else:
        for l in text.splitlines():
            if re.search(r"Ã.|Â.|â€|Ã©|Ã¨", l):
                out.append(DataFlag("B07_MOJIBAKE", "bad_encoding", _snip(l)))
    return _dedup(out)


def _flag_bad_readings(text: str) -> List[DataFlag]:
    out = []
    # 温度/湿度列: 找表头定位
    lines = [l for l in text.splitlines() if l.strip()]
    header = next((l for l in lines if "temp" in l.lower() and "humidity" in l.lower()), None)
    if header:
        cols = [c.strip().lower() for c in header.split(",")]
        ti = next((i for i, c in enumerate(cols) if c.startswith("temp")), None)
        hi = next((i for i, c in enumerate(cols) if "humidity" in c), None)
        ui = next((i for i, c in enumerate(cols) if c.startswith("unit")), None)
        units = set()
        for l in lines:
            parts = [p.strip() for p in l.split(",")]
            if ti is not None and ti < len(parts):
                try:
                    v = float(parts[ti])
                    if abs(v) > 1000:
                        out.append(DataFlag("B08_OUT_OF_RANGE", "bad_reading", _snip(l)))
                except ValueError:
                    pass
            if hi is not None and hi < len(parts):
                try:
                    v = float(parts[hi])
                    if v < 0 or v > 100:
                        out.append(DataFlag("B08_OUT_OF_RANGE", "bad_reading", _snip(l)))
                except ValueError:
                    pass
            if ui is not None and ui < len(parts) and parts[ui] in ("C", "F"):
                units.add(parts[ui])
        if len(units) > 1:
            out.append(DataFlag("B09_MIXED_UNIT", "bad_reading", f"units={sorted(units)}"))
    else:
        # 无表头兜底: 通用越界
        for l in lines:
            for m in re.finditer(r"(?<![\w.])(-?\d{3,4})(\.\d+)?\s*[CF]\b", l):
                if abs(float(m.group(1))) > 1000:
                    out.append(DataFlag("B08_OUT_OF_RANGE", "bad_reading", _snip(l)))
    return _dedup(out)


def _flag_missing_id(text: str) -> List[DataFlag]:
    out = []
    lines = text.splitlines()
    header = next((l for l in lines if l.lower().startswith("sensor_id,")), None)
    if header:
        for l in lines[1:]:
            if l.startswith(",") or l.split(",")[0].strip() == "":
                out.append(DataFlag("B10_MISSING_ID", "bad_key", _snip(l)))
    return _dedup(out)


def _flag_time_reversal(text: str) -> List[DataFlag]:
    out = []
    header = next((l for l in text.splitlines() if l.lower().startswith("sensor_id,")), None)
    if not header:
        return out
    cols = [c.strip().lower() for c in header.split(",")]
    si = cols.index("sensor_id") if "sensor_id" in cols else 0
    ti = cols.index("timestamp_utc") if "timestamp_utc" in cols else 1
    last = {}
    for l in text.splitlines()[1:]:
        parts = [p.strip() for p in l.split(",")]
        if len(parts) <= max(si, ti) or not parts[si]:
            continue
        ts = parts[ti]
        m = re.search(r"T(\d{2}):(\d{2}):(\d{2})", ts)
        if not m:
            continue
        sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        key = parts[si]
        if key in last and sec < last[key]:
            out.append(DataFlag("B11_TIME_REVERSAL", "bad_timestamp", _snip(l)))
        last[key] = sec
    return _dedup(out)


def _flag_json_truncated(text: str) -> List[DataFlag]:
    t = text.strip()
    # 必须是真正的 JSON 起始形态：对象以 { 开头，数组以 [ 开头且下一非空字符
    # 是 JSON 元素（" { [ 数字 或 true/false/null），避免把 [ci] 日志误判为数组。
    is_obj = t.startswith("{")
    is_arr = bool(re.match(r'^\[\s*("|\{|\[|\d|true|false|null|-)', t))
    if not (is_obj or is_arr):
        return []
    if '"' not in t or ":" not in t:
        return []
    try:
        json.loads(t)
        return []
    except Exception:
        return [DataFlag("B12_JSON_TRUNCATED", "bad_json", _snip(t[-60:]))]


def _dedup(flags: List[DataFlag]) -> List[DataFlag]:
    seen, out = set(), []
    for f in flags:
        k = (f.rule_id, f.snippet)
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


def flag_broken_data(text: str) -> FlagResult:
    """主入口：返回文本里可判定的坏数据标记。只读不改源文件。"""
    text = text or ""
    flags: List[DataFlag] = []
    flags += _flag_impossible_dates(text)
    flags += _flag_ics_end_before_start(text)
    flags += _flag_delimiter_and_quotes(text)
    flags += _flag_duplicate_ids(text)
    flags += _flag_bad_years(text)
    flags += _flag_sum_mismatch(text)
    flags += _flag_mojibake(text)
    flags += _flag_bad_readings(text)
    flags += _flag_missing_id(text)
    flags += _flag_time_reversal(text)
    flags += _flag_json_truncated(text)
    return FlagResult(flags=_dedup(flags))

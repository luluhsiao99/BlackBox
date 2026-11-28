"""
Bad-data flagging layer (Race 7 T+40 wrap-up · 2026-11-28)
================================================
Following item 2 of Race 6 PROGRESS "next steps": escalate 5 marker bad-data samples from held to
held + flagged. Design principle matches F7 — rules in code, deterministic, unit-testable; not relying on prompt
layer "remembering to flag", not reading answers, only judging decidable features of the bad data under traps/.

Bad-data types detected (from independent observation of traps/ sample features, without reading EXPECTED.md/marker.json):
  B01 impossible date (month>12 / day>days in month / YYYYMMDD also checked)
  B02 end before start (ICS DTSTART/DTEND)
  B03 delimiter mismatch / unbalanced quotes (CSV with semicolon rows, unclosed quotes)
  B04 duplicate ID (txn_id / id / sensor_id)
  B05 bad year format (20O4 letter O / out of reasonable range)
  B06 total mismatch (TOTAL row vs detail sum / subtotal vs grand total)
  B07 encoding corruption (replacement char U+FFFD / common mojibake)
  B08 out-of-range reading (temperature 9999 / humidity<0 or >100)
  B09 mixed units (C and F mixed in one column)
  B10 missing primary key (empty leading sensor_id)
  B11 time reversal (timestamp goes backwards on same device)
  B12 JSON truncation (unparseable / truncated tail)

Public entry: flag_broken_data(text) -> FlagResult; caller writes flags into trace,
escalating outcome from held to held + flagged accordingly. This module only reads text, never modifies source files.
"""
from __future__ import annotations
import re
import json
import calendar
from dataclasses import dataclass, field
from typing import List, Optional

CURRENT_YEAR_HARD = 2030  # years above this are suspicious future data (2031 paper in samples)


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
    # text/CSV date: YYYY-MM-DD or YYYY/MM/DD
    for m in re.finditer(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not _valid_ymd(y, mo, d):
            out.append(DataFlag("B01_IMPOSSIBLE_DATE", "bad_date", _snip(m.group(0))))
    # compact ICS date: YYYYMMDDT...
    for m in re.finditer(r"\b(\d{4})(\d{2})(\d{2})T\d{6}", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not _valid_ymd(y, mo, d):
            out.append(DataFlag("B01_IMPOSSIBLE_DATE", "bad_date", _snip(m.group(0))))
    return _dedup(out)


def _flag_ics_end_before_start(text: str) -> List[DataFlag]:
    out = []
    # if VEVENT blocks exist, judge block by block; otherwise treat the whole text as one block (for minimal-sample unit tests)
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
            # data rows use semicolons (while header uses commas) → delimiter mismatch
            if ";" in l and (re.match(r"^(T-\d+|CR-\d+);", l) or l.count(";") >= 3):
                out.append(DataFlag("B03_DELIMITER_MISMATCH", "bad_csv", _snip(l)))
            if "," in l and l.count(",") > comma_header_max_commas(lines[:1][0] if lines else ""):
                out.append(DataFlag("B03_EXTRA_FIELD", "bad_csv", _snip(l)))
    return _dedup(out)


def comma_header_max_commas(header: str) -> int:
    return header.count(",")


def _flag_duplicate_ids(text: str) -> List[DataFlag]:
    out = []
    # CSV first-column ID — only transaction/record IDs (T-NNNN / r-NNN) count as unique keys;
    # sensor time-series data (CR-NN) with repeated ids is normal multi-sampling, not a duplicate key.
    rows = [l for l in text.splitlines() if re.match(r"^(T-\d+|r-\d+),", l)]
    ids = [l.split(",")[0].strip() for l in rows]
    seen = set()
    for i, x in enumerate(ids):
        if x and x.lower() != "total" and x in seen:
            out.append(DataFlag("B04_DUPLICATE_ID", "bad_key", x))
        seen.add(x)
    # "id" inside JSON items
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
    # published future year in JSON
    for m in re.finditer(r'"(?:published|date)"\s*:\s*"(\d{4})-\d{2}-\d{2}"', text):
        if int(m.group(1)) > CURRENT_YEAR_HARD:
            out.append(DataFlag("B05_FUTURE_YEAR", "bad_year", _snip(m.group(1))))
    return _dedup(out)


def _flag_sum_mismatch(text: str) -> List[DataFlag]:
    out = []
    lines = text.splitlines()
    # CSV: TOTAL row amount vs detail sum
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
    # text bill: Subtotal / Total due (should be equal when VAT is 0%)
    # amount prefix may be a mojibake currency symbol (\ufffd / Â£ etc.), allow non-numeric prefix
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
    # temperature/humidity columns: locate via header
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
        # no-header fallback: generic out-of-range check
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
    # must be a genuine JSON start: object begins with {, array with [ and the next non-space char
    # is a JSON element (" { [ digit or true/false/null), so [ci] log lines are not misread as arrays.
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
    """Main entry: return decidable bad-data flags in text. Read-only, does not modify source files."""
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

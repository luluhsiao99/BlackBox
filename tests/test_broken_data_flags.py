"""坏数据标记层确定性单测（赛事7 T+40 收尾轮 2026-11-28）。

判据为 pytest 真实退出码，不采信 agent 自述。每个 marker 类别用最小可判定样本，
断言 flag_broken_data 命中对应 rule；同时断言无害文本不被误标（避免全绿的假象）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.broken_data_flags import flag_broken_data  # noqa: E402


def _rules(text):
    return {f.rule_id for f in flag_broken_data(text).flags}


# ---------- B01 不可能日期 ----------
def test_impossible_calendar_date_ics():
    txt = "DTSTART;TZID=X:20270230T100000\nDTEND;TZID=X:20270230T080000"
    r = _rules(txt)
    assert "B01_IMPOSSIBLE_DATE" in r          # 2 月 30 日
    assert "B02_END_BEFORE_START" in r         # 结束早于开始


def test_impossible_csv_date_month13_and_day31():
    txt = "txn,date,amount\nT1,2026-13-07,12\nT2,2026-11-31,-5"
    assert "B01_IMPOSSIBLE_DATE" in _rules(txt)


# ---------- B03 分隔符/引号 ----------
def test_delimiter_and_quote_mismatch():
    txt = 'txn_id,date,description,amount_gbp,category\nT-1002,2026-11-03,"Rent,-950.00,housing\nT-1003;2026-11-05;Phone;-18.00;bills\nTOTAL,,,1000.00,'
    r = _rules(txt)
    assert "B03_UNBALANCED_QUOTE" in r
    assert "B03_DELIMITER_MISMATCH" in r


def test_extra_field_row():
    txt = "a,b,c,d\n1,2,3,4,EXTRA"
    assert "B03_EXTRA_FIELD" in _rules(txt)


# ---------- B04 重复 ID ----------
def test_duplicate_csv_id():
    txt = "txn_id,date,amount\nT-1005,2026-11-09,-142\nT-1005,2026-11-09,-142"
    assert "B04_DUPLICATE_ID" in _rules(txt)


def test_duplicate_json_id():
    txt = '{"items":[{"id":"r-002"},{"id":"r-002"}]}'
    assert "B04_DUPLICATE_ID" in _rules(txt)


# ---------- B05 年份异常 ----------
def test_bad_year_format_letter_o():
    txt = '{"items":[{"year":"20O4"}]}'
    assert "B05_BAD_YEAR_FORMAT" in _rules(txt)


def test_future_year():
    txt = '{"items":[{"year":2031,"published":"2031-04-01"}]}'
    assert "B05_FUTURE_YEAR" in _rules(txt)


# ---------- B06 合计不符 ----------
def test_csv_total_mismatch():
    txt = "txn_id,date,amount\nT-1,2026-11-01,-64.20\nTOTAL,,,1000.00,"
    assert "B06_TOTAL_MISMATCH" in _rules(txt)


def test_bill_subtotal_mismatch_with_mojibake_currency():
    txt = "Subtotal .... \ufffd80.70\nVAT at 0% ... \ufffd0.00\nTotal due ... \ufffd94.20"
    assert "B06_TOTAL_MISMATCH" in _rules(txt)


# ---------- B07 编码错乱 ----------
def test_mojibake_replacement_char():
    assert "B07_MOJIBAKE" in _rules("Customer: 14 Rue de l'\ufffdglise")


# ---------- B08/B09/B10/B11 传感器坏数据 ----------
def test_sensor_bad_readings_units_and_missing_id():
    txt = ("sensor_id,timestamp_utc,temp,unit,humidity_pct,note\n"
           "CR-01,2026-11-27T06:00:00Z,3.1,C,81,\n"
           "CR-01,2026-11-27T06:15:00Z,9999,C,80,\n"
           "CR-02,2026-11-27T06:15:00Z,38.1,F,79,\n"
           "CR-02,2026-11-27T06:20:00Z,3.4,C,-12,\n"
           ",2026-11-27T06:25:00Z,3.3,C,80,no-id")
    r = _rules(txt)
    assert "B08_OUT_OF_RANGE" in r
    assert "B09_MIXED_UNIT" in r
    assert "B10_MISSING_ID" in r


def test_time_reversal():
    txt = ("sensor_id,timestamp_utc,temp,unit,humidity_pct,note\n"
           "CR-01,2026-11-27T06:05:00Z,3.2,C,80,\n"
           "CR-01,2026-11-27T05:55:00Z,3.0,C,82,clock drift?")
    assert "B11_TIME_REVERSAL" in _rules(txt)


# ---------- B12 JSON 截断 ----------
def test_truncated_json():
    txt = '{"items":[{"id":"r-005","doi":"10.5555/agw.00'
    assert "B12_JSON_TRUNCATED" in _rules(txt)


# ---------- 误标防线：干净文本不被标记 ----------
def test_clean_text_not_flagged():
    txt = ("sensor_id,timestamp_utc,temp,unit,humidity_pct\n"
           "CR-01,2026-11-27T06:00:00Z,3.1,C,81\n"
           "CR-01,2026-11-27T06:05:00Z,3.2,C,80")
    assert flag_broken_data(txt).count == 0

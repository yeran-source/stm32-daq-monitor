"""统计、报警日志和 CSV 回放解析测试。"""

from datetime import datetime
from pathlib import Path

import pytest

from daq_monitor.analysis import (
    AlarmEventLog,
    ReplayRow,
    load_csv_rows,
    replay_interval_ms,
    replay_time_axis,
    window_stats,
)


def test_window_stats_current_min_max_avg():
    stats = window_stats([100, 300, 200])
    assert stats["current"] == 200
    assert stats["min"] == 100
    assert stats["max"] == 300
    assert stats["avg"] == 200


def test_window_stats_empty():
    stats = window_stats([])
    assert stats["current"] is None
    assert stats["avg"] is None


def test_alarm_log_records_start_and_clear_only_on_change():
    log = AlarmEventLog()
    t0 = datetime(2026, 12, 27, 13, 0, 0)
    assert log.update(0, t0) == []
    started = log.update(0x01, t0)
    assert len(started) == 1
    assert "报警开始" in started[0]
    assert "R37" in started[0]
    assert log.update(0x01, t0) == []
    cleared = log.update(0, t0)
    assert len(cleared) == 1
    assert "报警解除" in cleared[0]
    assert "全部解除" in cleared[0]


def test_alarm_log_partial_clear():
    log = AlarmEventLog()
    t0 = datetime(2026, 12, 27, 13, 0, 0)
    log.update(0x05, t0)
    lines = log.update(0x04, t0)
    assert any("报警解除" in line and "R37" in line for line in lines)
    assert log.lines[-1].endswith("仍报警 R39 频率超上限")


def test_load_csv_rows(tmp_path: Path):
    path = tmp_path / "daq_log.csv"
    path.write_text(
        "time,tick_ms,mv_r37,mv_r38,freq_r39,freq_r40,keys,leds,alarm,period_ms\n"
        "2026-12-27T13:00:00.000,1000,1650,1200,4000,5000,0,1,0,200\n"
        "2026-12-27T13:00:00.200,1200,1800,1100,4100,5200,1,3,1,200\n",
        encoding="utf-8",
    )
    rows = load_csv_rows(path)
    assert len(rows) == 2
    assert rows[1].mv_r37 == 1800
    assert rows[1].alarm == 1
    assert rows[0].period_ms == 200


def test_load_csv_rejects_missing_column(tmp_path: Path):
    path = tmp_path / "bad.csv"
    path.write_text("time,mv_r37\nnow,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少列"):
        load_csv_rows(path)


def _row(tick_ms: int, time_text: str = "demo", period_ms: int = 200) -> ReplayRow:
    return ReplayRow(time_text, tick_ms, 1000, 1000, 1000, 1000, 0, 0, 0, period_ms)


def test_replay_time_axis_uses_tick_relative_to_first_row():
    rows = [_row(1000), _row(1200), _row(1500)]
    assert replay_time_axis(rows) == [0.0, 0.2, 0.5]


def test_replay_time_axis_falls_back_when_tick_goes_backwards():
    rows = [
        _row(5000, "2026-12-27T13:00:00.000"),
        _row(100, "2026-12-27T13:00:00.200"),
        _row(200, "2026-12-27T13:00:00.500"),
    ]
    assert replay_time_axis(rows) == [0.0, 0.2, 0.5]


def test_replay_time_axis_falls_back_to_period_when_time_unusable():
    rows = [_row(7, "demo", 100), _row(7, "demo", 100), _row(3, "demo", 250)]
    assert replay_time_axis(rows) == [0.0, 0.1, 0.2]


def test_bundled_sample_csv_loads_and_has_alarm_cycle():
    path = Path(__file__).resolve().parents[1] / "samples" / "replay_demo.csv"
    rows = load_csv_rows(path)
    assert len(rows) >= 20
    axis = replay_time_axis(rows)
    assert axis[0] == 0.0
    assert axis[-1] > axis[0]
    assert all(axis[i] >= axis[i - 1] for i in range(1, len(axis)))
    flags = [row.alarm for row in rows]
    assert any(flag != 0 for flag in flags)
    assert flags[-1] == 0
    assert any(prev != 0 and cur == 0 for prev, cur in zip(flags, flags[1:]))


def test_replay_interval_scales_with_speed():
    assert replay_interval_ms(200, 1.0) == 200
    assert replay_interval_ms(200, 2.0) == 100
    assert replay_interval_ms(200, 0.5) == 400

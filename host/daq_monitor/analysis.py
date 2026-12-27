"""上位机里不依赖界面的统计、报警日志和 CSV 回放解析。"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# 与 MainWindow.toggle_csv() 写出的表头保持一致
CSV_COLUMNS = [
    "time",
    "tick_ms",
    "mv_r37",
    "mv_r38",
    "freq_r39",
    "freq_r40",
    "keys",
    "leds",
    "alarm",
    "period_ms",
]

ALARM_BITS = (
    (0x01, "R37 电压超上限"),
    (0x02, "R38 电压超上限"),
    (0x04, "R39 频率超上限"),
    (0x08, "R40 频率超上限"),
)


def window_stats(values: list[float] | list[int]) -> dict[str, float | None]:
    """计算当前窗口的当前值、最小值、最大值和平均值。空窗口返回 None。"""
    if not values:
        return {"current": None, "min": None, "max": None, "avg": None}
    nums = [float(v) for v in values]
    return {
        "current": nums[-1],
        "min": min(nums),
        "max": max(nums),
        "avg": sum(nums) / len(nums),
    }


def describe_alarm(flags: int) -> str:
    names = [name for bit, name in ALARM_BITS if flags & bit]
    return "、".join(names) if names else "无"


class AlarmEventLog:
    """只在报警开始或解除时记一条，避免每个采样点都刷屏。"""

    def __init__(self) -> None:
        self._active = 0
        self.lines: list[str] = []

    def reset(self) -> None:
        self._active = 0
        self.lines.clear()

    def update(self, flags: int, when: datetime | None = None) -> list[str]:
        flags &= 0x0F
        if flags == self._active:
            return []
        stamp = (when or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
        new_lines: list[str] = []
        started = flags & ~self._active
        cleared = self._active & ~flags
        if started:
            new_lines.append(f"{stamp}  报警开始  {describe_alarm(started)}  flags=0x{flags:02X}")
        if cleared:
            state = "全部解除" if flags == 0 else f"仍报警 {describe_alarm(flags)}"
            new_lines.append(f"{stamp}  报警解除  {describe_alarm(cleared)}  {state}")
        self._active = flags
        self.lines.extend(new_lines)
        return new_lines


@dataclass
class ReplayRow:
    time_text: str
    tick_ms: int
    mv_r37: int
    mv_r38: int
    freq_r39: int
    freq_r40: int
    keys: int
    leds: int
    alarm: int
    period_ms: int


def load_csv_rows(path: str | Path) -> list[ReplayRow]:
    """读取本上位机保存的 CSV。表头或数字不对时抛出 ValueError。"""
    path = Path(path)
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("CSV 是空文件")
        missing = [name for name in CSV_COLUMNS if name not in reader.fieldnames]
        if missing:
            raise ValueError("CSV 缺少列: " + ", ".join(missing))
        rows: list[ReplayRow] = []
        for index, raw in enumerate(reader, start=2):
            try:
                rows.append(
                    ReplayRow(
                        time_text=raw["time"],
                        tick_ms=int(raw["tick_ms"]),
                        mv_r37=int(raw["mv_r37"]),
                        mv_r38=int(raw["mv_r38"]),
                        freq_r39=int(raw["freq_r39"]),
                        freq_r40=int(raw["freq_r40"]),
                        keys=int(raw["keys"]),
                        leds=int(raw["leds"]),
                        alarm=int(raw["alarm"]),
                        period_ms=int(raw["period_ms"]),
                    )
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(f"CSV 第 {index} 行数字无效") from exc
    if not rows:
        raise ValueError("CSV 没有数据行")
    return rows


def _parse_time_column(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _tick_axis_ok(rows: list[ReplayRow]) -> bool:
    if len(rows) < 2:
        return True
    ticks = [row.tick_ms for row in rows]
    if any(tick < 0 for tick in ticks):
        return False
    # 全部相同，或中间出现回退，都不能当时间轴。
    if len(set(ticks)) == 1:
        return False
    return all(ticks[i] >= ticks[i - 1] for i in range(1, len(ticks)))


def _time_axis_ok(rows: list[ReplayRow]) -> bool:
    parsed = [_parse_time_column(row.time_text) for row in rows]
    if any(item is None for item in parsed):
        return False
    stamps = [item for item in parsed if item is not None]
    if len(stamps) >= 2 and len(set(stamps)) == 1:
        return False
    return all(stamps[i] >= stamps[i - 1] for i in range(1, len(stamps)))


def replay_time_axis(rows: list[ReplayRow]) -> list[float]:
    """回放曲线的横轴，单位秒，从第一行记为 0。

    优先用 tick_ms 相对第一行的差值。tick 不可用或回退时，改用 CSV 的 time 列。
    再不行就按行号乘以该行之前的 period_ms 累加。播放速度只影响出点快慢，不改变这条时间轴。
    """
    if not rows:
        return []
    if _tick_axis_ok(rows):
        base = rows[0].tick_ms
        return [(row.tick_ms - base) / 1000.0 for row in rows]
    if _time_axis_ok(rows):
        parsed = [_parse_time_column(row.time_text) for row in rows]
        base = parsed[0]
        assert base is not None
        return [((item - base).total_seconds() if item is not None else 0.0) for item in parsed]

    axis = [0.0]
    elapsed = 0.0
    for row in rows[:-1]:
        period = row.period_ms if row.period_ms > 0 else 200
        elapsed += period / 1000.0
        axis.append(elapsed)
    return axis


def replay_interval_ms(period_ms: int, speed: float) -> int:
    """按记录时的采样周期和回放倍速，计算下一行的等待时间。"""
    if speed <= 0:
        raise ValueError("回放速度必须大于 0")
    base = period_ms if period_ms > 0 else 200
    return max(20, int(base / speed))

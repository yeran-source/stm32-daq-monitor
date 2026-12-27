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


def replay_interval_ms(period_ms: int, speed: float) -> int:
    """按记录时的采样周期和回放倍速，计算下一行的等待时间。"""
    if speed <= 0:
        raise ValueError("回放速度必须大于 0")
    base = period_ms if period_ms > 0 else 200
    return max(20, int(base / speed))

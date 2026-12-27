#!/usr/bin/env python3
"""启动上位机。

示例：
  python run.py
  python run.py --simulator
  python run.py --simulator --screenshot ../docs/screenshots
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 保证直接 python run.py 时能找到包
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    parser = argparse.ArgumentParser(description="STM32G431 数据采集上位机")
    parser.add_argument("--simulator", action="store_true", help="启动后自动进入模拟器模式")
    parser.add_argument("--screenshot", type=str, default="", help="保存截图的目录（演示用）")
    parser.add_argument("--screenshot-delay-ms", type=int, default=2500)
    args = parser.parse_args()

    if args.screenshot:
        capture_screenshots(Path(args.screenshot), args.simulator or True, args.screenshot_delay_ms)
        return

    from daq_monitor.main_window import run_app
    run_app(simulator=args.simulator)


def capture_screenshots(out_dir: Path, simulator: bool, delay_ms: int) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import pyqtgraph as pg
    from daq_monitor.main_window import MainWindow

    out_dir.mkdir(parents=True, exist_ok=True)
    pg.setConfigOptions(antialias=True)
    app = QApplication(sys.argv)
    from daq_monitor.main_window import _apply_cjk_font
    _apply_cjk_font(app)
    win = MainWindow(start_simulator=simulator)
    win.show()

    csv_path = out_dir / "_replay_demo.csv"

    def shot(name: str) -> None:
        pix = win.grab()
        pix.save(str(out_dir / name))

    def step1() -> None:
        shot("host_simulator_live.png")
        win.led_checks[0].setChecked(True)
        win.led_checks[1].setChecked(True)
        win.cmd_set_led()
        win.spin_period.setValue(100)
        win.cmd_set_period()
        win.spin_v37.setValue(1800)
        win.spin_v38.setValue(1800)
        win.spin_f39.setValue(5000)
        win.spin_f40.setValue(5000)
        win.cmd_set_alarm()
        QTimer.singleShot(1800, step2)

    def step2() -> None:
        shot("host_simulator_alarm_commands.png")
        win.inject_bad()
        QTimer.singleShot(800, step3)

    def step3() -> None:
        shot("host_simulator_raw_and_checksum.png")
        win.toggle_plot_pause()
        QTimer.singleShot(400, step4)

    def step4() -> None:
        shot("host_simulator_pause_stats.png")
        win.toggle_plot_pause()
        # 把阈值调高，让报警解除也写进日志，再单独截一张报警记录。
        win.spin_v37.setValue(3300)
        win.spin_v38.setValue(3300)
        win.spin_f39.setValue(20000)
        win.spin_f40.setValue(20000)
        win.cmd_set_alarm()
        QTimer.singleShot(600, step4b)

    def step4b() -> None:
        win.alarm_view.setFocus()
        shot("host_simulator_alarm_log.png")
        # 用当前窗口数据写一份 CSV，再回放，证明回放不依赖开发板。
        _write_demo_csv(csv_path, win)
        win.disconnect_device()
        win.load_replay_file(str(csv_path))
        win.speed_combo.setCurrentIndex(3)  # 4x 只加快出点，横轴仍用记录时间
        win.toggle_replay()
        QTimer.singleShot(2200, step5)

    def step5() -> None:
        shot("host_simulator_csv_replay.png")
        win.plots.grab().save(str(out_dir / "host_plots_export.png"))
        if csv_path.exists():
            csv_path.unlink()
        app.quit()

    QTimer.singleShot(delay_ms, step1)
    app.exec()


def _write_demo_csv(path: Path, win) -> None:
    import csv
    rows = list(zip(win.v37_hist, win.v38_hist, win.f39_hist, win.f40_hist))
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["time", "tick_ms", "mv_r37", "mv_r38", "freq_r39", "freq_r40", "keys", "leds", "alarm", "period_ms"]
        )
        ticks = list(win.t_hist)
        base = ticks[0] if ticks else 0.0
        for i, (v37, v38, f39, f40) in enumerate(rows):
            tick_ms = int(round((ticks[i] - base) * 1000.0)) if i < len(ticks) else i * 100
            writer.writerow(["demo", tick_ms, int(v37), int(v38), int(f39), int(f40), 0, 0, 0, 100])


if __name__ == "__main__":
    main()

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
    from daq_monitor.protocol import pack_set_alarm, pack_set_led, pack_set_period, AlarmConfig

    out_dir.mkdir(parents=True, exist_ok=True)
    pg.setConfigOptions(antialias=True)
    app = QApplication(sys.argv)
    from daq_monitor.main_window import _apply_cjk_font
    _apply_cjk_font(app)
    win = MainWindow(start_simulator=simulator)
    win.show()

    def shot(name: str) -> None:
        pix = win.grab()
        pix.save(str(out_dir / name))

    def step1() -> None:
        shot("host_simulator_live.png")
        # 点亮几颗 LED、改周期、把阈值调低以触发报警显示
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
        app.quit()

    QTimer.singleShot(delay_ms, step1)
    app.exec()


if __name__ == "__main__":
    main()

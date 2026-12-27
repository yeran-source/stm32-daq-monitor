"""PySide6 上位机主窗口。"""

from __future__ import annotations

import csv
import time
from collections import deque
from datetime import datetime
from pathlib import Path
import pyqtgraph as pg
import serial
from serial.tools import list_ports
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .analysis import (
    AlarmEventLog,
    ReplayRow,
    load_csv_rows,
    replay_interval_ms,
    replay_time_axis,
    window_stats,
)
from .protocol import (
    TYPE_ACK,
    TYPE_PONG,
    TYPE_SAMPLE,
    AlarmConfig,
    FrameParser,
    Sample,
    pack_get_status,
    pack_ping,
    pack_set_alarm,
    pack_set_led,
    pack_set_period,
)
from .simulator import FakeDevice

HISTORY = 400


def _hexdump(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)


class MainWindow(QMainWindow):
    def __init__(self, start_simulator: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("STM32G431 数据采集与上位机监控")
        self.resize(1440, 920)

        self.ser: serial.Serial | None = None
        self.fake: FakeDevice | None = None
        self.parser = FrameParser()
        self.csv_file = None
        self.csv_writer = None
        self.t_hist: deque[float] = deque(maxlen=HISTORY)
        self.v37_hist: deque[float] = deque(maxlen=HISTORY)
        self.v38_hist: deque[float] = deque(maxlen=HISTORY)
        self.f39_hist: deque[float] = deque(maxlen=HISTORY)
        self.f40_hist: deque[float] = deque(maxlen=HISTORY)
        self.t0 = time.monotonic()
        self.last_sample: Sample | None = None
        self._led_edit_hold = False
        self._plots_paused = False
        self._replaying = False
        self._replay_rows: list[ReplayRow] = []
        self._replay_times: list[float] = []
        self._replay_index = 0
        self.alarm_log = AlarmEventLog()

        self._build_ui()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._poll_rx)
        self.poll.start(30)
        self.replay_timer = QTimer(self)
        self.replay_timer.timeout.connect(self._replay_step)

        self.refresh_ports()
        if start_simulator:
            self.chk_sim.setChecked(True)
            self.connect_device()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        layout.addWidget(self._build_conn_bar())

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_left())
        splitter.addWidget(self._build_right())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        self.statusBar().showMessage("未连接")

    def _build_conn_bar(self) -> QWidget:
        box = QGroupBox("串口连接")
        row = QHBoxLayout(box)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(180)
        btn_refresh = QPushButton("刷新端口")
        btn_refresh.clicked.connect(self.refresh_ports)

        self.baud_combo = QComboBox()
        for b in ("9600", "115200", "230400"):
            self.baud_combo.addItem(b)
        self.baud_combo.setCurrentText("115200")

        self.chk_sim = QCheckBox("模拟器模式（无开发板）")
        self.btn_conn = QPushButton("连接")
        self.btn_conn.clicked.connect(self.toggle_connect)

        self.lbl_link = QLabel("● 断开")
        self.lbl_link.setStyleSheet("color:#b00020; font-weight:bold;")

        row.addWidget(QLabel("端口"))
        row.addWidget(self.port_combo)
        row.addWidget(btn_refresh)
        row.addWidget(QLabel("波特率"))
        row.addWidget(self.baud_combo)
        row.addWidget(self.chk_sim)
        row.addWidget(self.btn_conn)
        row.addWidget(self.lbl_link)
        row.addStretch(1)
        return box

    def _build_left(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        tool = QHBoxLayout()
        self.btn_pause = QPushButton("暂停曲线")
        self.btn_pause.clicked.connect(self.toggle_plot_pause)
        btn_export = QPushButton("导出曲线 PNG")
        btn_export.clicked.connect(self.export_plots)
        btn_reset_stats = QPushButton("重置统计")
        btn_reset_stats.clicked.connect(self.reset_stats)
        self.lbl_pause = QLabel("曲线：运行中")
        tool.addWidget(self.btn_pause)
        tool.addWidget(btn_export)
        tool.addWidget(btn_reset_stats)
        tool.addWidget(self.lbl_pause)
        tool.addStretch(1)
        v.addLayout(tool)

        self.plots = QSplitter(Qt.Vertical)
        plots = self.plots
        self.plot_v = pg.PlotWidget(title="电压 (mV)")
        self.plot_v.addLegend()
        self.plot_v.showGrid(x=True, y=True, alpha=0.3)
        self.curve_v37 = self.plot_v.plot(pen=pg.mkPen("#1f77b4", width=2), name="R37 / PB15")
        self.curve_v38 = self.plot_v.plot(pen=pg.mkPen("#ff7f0e", width=2), name="R38 / PB12")
        plots.addWidget(self.plot_v)

        self.plot_f = pg.PlotWidget(title="频率 (Hz)")
        self.plot_f.addLegend()
        self.plot_f.showGrid(x=True, y=True, alpha=0.3)
        self.curve_f39 = self.plot_f.plot(pen=pg.mkPen("#2ca02c", width=2), name="R39 / PB4")
        self.curve_f40 = self.plot_f.plot(pen=pg.mkPen("#d62728", width=2), name="R40 / PA15")
        plots.addWidget(self.plot_f)
        v.addWidget(plots, 3)

        raw_box = QGroupBox("原始收发（文本 / 十六进制）")
        rv = QVBoxLayout(raw_box)
        self.raw_view = QTextEdit()
        self.raw_view.setReadOnly(True)
        self.raw_view.setFont(QFont("Consolas", 10))
        rv.addWidget(self.raw_view)
        send_row = QHBoxLayout()
        self.edit_send = QLineEdit()
        self.edit_send.setPlaceholderText("发送文本，或勾选十六进制后输入 AA 55 ...")
        self.chk_hex = QCheckBox("按十六进制发送")
        btn_send = QPushButton("发送")
        btn_send.clicked.connect(self.send_raw)
        send_row.addWidget(self.edit_send, 1)
        send_row.addWidget(self.chk_hex)
        send_row.addWidget(btn_send)
        rv.addLayout(send_row)
        v.addWidget(raw_box, 2)
        return w

    def _build_right(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        val = QGroupBox("当前值")
        grid = QGridLayout(val)
        self.lbl_v37 = QLabel("--")
        self.lbl_v38 = QLabel("--")
        self.lbl_f39 = QLabel("--")
        self.lbl_f40 = QLabel("--")
        self.lbl_keys = QLabel("--")
        self.lbl_leds = QLabel("--")
        self.lbl_period = QLabel("--")
        self.lbl_alarm = QLabel("正常")
        self.lbl_alarm.setStyleSheet("color:green; font-weight:bold;")
        self.lbl_frames = QLabel("0")
        self.lbl_chkerr = QLabel("0")
        items = [
            ("R37 电压", self.lbl_v37),
            ("R38 电压", self.lbl_v38),
            ("R39 频率", self.lbl_f39),
            ("R40 频率", self.lbl_f40),
            ("按键", self.lbl_keys),
            ("LED", self.lbl_leds),
            ("采样周期", self.lbl_period),
            ("报警", self.lbl_alarm),
            ("有效帧", self.lbl_frames),
            ("校验错误", self.lbl_chkerr),
        ]
        for i, (name, lab) in enumerate(items):
            grid.addWidget(QLabel(name), i, 0)
            grid.addWidget(lab, i, 1)
        v.addWidget(val)

        cmd = QGroupBox("命令面板")
        form = QFormLayout(cmd)
        led_row = QHBoxLayout()
        self.led_checks = []
        for i in range(8):
            cb = QCheckBox(f"LD{i+1}")
            cb.clicked.connect(self._mark_led_edit)
            self.led_checks.append(cb)
            led_row.addWidget(cb)
        btn_led = QPushButton("设置 LED")
        btn_led.clicked.connect(self.cmd_set_led)
        led_row.addWidget(btn_led)
        form.addRow("LED", led_row)

        self.spin_period = QSpinBox()
        self.spin_period.setRange(50, 2000)
        self.spin_period.setValue(200)
        self.spin_period.setSuffix(" ms")
        btn_period = QPushButton("设置采样周期")
        btn_period.clicked.connect(self.cmd_set_period)
        prow = QHBoxLayout()
        prow.addWidget(self.spin_period)
        prow.addWidget(btn_period)
        form.addRow("周期", prow)

        self.chk_alarm_en = QCheckBox("启用报警")
        self.chk_alarm_en.setChecked(True)
        self.spin_v37 = QSpinBox(); self.spin_v37.setRange(0, 3300); self.spin_v37.setValue(3000); self.spin_v37.setSuffix(" mV")
        self.spin_v38 = QSpinBox(); self.spin_v38.setRange(0, 3300); self.spin_v38.setValue(3000); self.spin_v38.setSuffix(" mV")
        self.spin_f39 = QSpinBox(); self.spin_f39.setRange(0, 20000); self.spin_f39.setValue(10000); self.spin_f39.setSuffix(" Hz")
        self.spin_f40 = QSpinBox(); self.spin_f40.setRange(0, 20000); self.spin_f40.setValue(10000); self.spin_f40.setSuffix(" Hz")
        form.addRow(self.chk_alarm_en)
        form.addRow("R37 上限", self.spin_v37)
        form.addRow("R38 上限", self.spin_v38)
        form.addRow("R39 上限", self.spin_f39)
        form.addRow("R40 上限", self.spin_f40)
        btn_alarm = QPushButton("下发报警阈值")
        btn_alarm.clicked.connect(self.cmd_set_alarm)
        form.addRow(btn_alarm)

        btn_row = QHBoxLayout()
        btn_ping = QPushButton("PING")
        btn_ping.clicked.connect(lambda: self._write(pack_ping(), "PING"))
        btn_status = QPushButton("读取状态")
        btn_status.clicked.connect(lambda: self._write(pack_get_status(), "GET_STATUS"))
        btn_bad = QPushButton("注入一次坏校验")
        btn_bad.clicked.connect(self.inject_bad)
        btn_row.addWidget(btn_ping)
        btn_row.addWidget(btn_status)
        btn_row.addWidget(btn_bad)
        form.addRow(btn_row)
        v.addWidget(cmd)

        log = QGroupBox("CSV 记录")
        lv = QHBoxLayout(log)
        self.btn_csv = QPushButton("开始记录")
        self.btn_csv.clicked.connect(self.toggle_csv)
        self.lbl_csv = QLabel("未记录")
        lv.addWidget(self.btn_csv)
        lv.addWidget(self.lbl_csv, 1)
        v.addWidget(log)

        stats = QGroupBox("窗口统计（当前 / 最小 / 最大 / 平均）")
        sg = QGridLayout(stats)
        self.lbl_stat_v37 = QLabel("--")
        self.lbl_stat_v38 = QLabel("--")
        self.lbl_stat_f39 = QLabel("--")
        self.lbl_stat_f40 = QLabel("--")
        for i, (name, lab) in enumerate(
            (("R37 mV", self.lbl_stat_v37), ("R38 mV", self.lbl_stat_v38),
             ("R39 Hz", self.lbl_stat_f39), ("R40 Hz", self.lbl_stat_f40))
        ):
            sg.addWidget(QLabel(name), i, 0)
            sg.addWidget(lab, i, 1)
        v.addWidget(stats)

        alarm_box = QGroupBox("报警事件")
        av = QVBoxLayout(alarm_box)
        self.alarm_view = QTextEdit()
        self.alarm_view.setReadOnly(True)
        self.alarm_view.setMinimumHeight(90)
        self.alarm_view.setMaximumHeight(140)
        btn_save_alarm = QPushButton("保存报警日志")
        btn_save_alarm.clicked.connect(self.save_alarm_log)
        av.addWidget(self.alarm_view)
        av.addWidget(btn_save_alarm)
        v.addWidget(alarm_box)

        replay = QGroupBox("CSV 回放（无需开发板）")
        rv = QVBoxLayout(replay)
        row1 = QHBoxLayout()
        btn_open = QPushButton("打开 CSV")
        btn_open.clicked.connect(self.open_replay_csv)
        self.btn_replay = QPushButton("播放")
        self.btn_replay.clicked.connect(self.toggle_replay)
        self.speed_combo = QComboBox()
        for text, speed in (("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0), ("4x", 4.0)):
            self.speed_combo.addItem(text, speed)
        self.speed_combo.setCurrentIndex(1)
        row1.addWidget(btn_open)
        row1.addWidget(self.btn_replay)
        row1.addWidget(QLabel("速度"))
        row1.addWidget(self.speed_combo)
        self.lbl_replay = QLabel("未加载 CSV")
        rv.addLayout(row1)
        rv.addWidget(self.lbl_replay)
        v.addWidget(replay)
        v.addStretch(1)
        return w

    def refresh_ports(self) -> None:
        current = self.port_combo.currentText()
        self.port_combo.clear()
        ports = list(list_ports.comports())
        for p in ports:
            self.port_combo.addItem(f"{p.device}  {p.description}", p.device)
        if not ports:
            self.port_combo.addItem("(未发现串口)", "")
        idx = self.port_combo.findText(current)
        if idx >= 0:
            self.port_combo.setCurrentIndex(idx)

    def toggle_connect(self) -> None:
        if self.ser or self.fake:
            self.disconnect_device()
        else:
            self.connect_device()

    def connect_device(self) -> None:
        self.parser = FrameParser()
        self.t_hist.clear(); self.v37_hist.clear(); self.v38_hist.clear()
        self.f39_hist.clear(); self.f40_hist.clear()
        self.t0 = time.monotonic()
        try:
            if self.chk_sim.isChecked():
                self.fake = FakeDevice()
                self._set_connected(True, "模拟器")
            else:
                port = self.port_combo.currentData()
                if not port:
                    QMessageBox.warning(self, "串口", "请选择有效串口，或勾选模拟器模式。")
                    return
                self.ser = serial.Serial(
                    port=port,
                    baudrate=int(self.baud_combo.currentText()),
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=0,
                    write_timeout=1,
                )
                self._set_connected(True, port)
        except Exception as exc:
            self.ser = None
            self.fake = None
            QMessageBox.critical(self, "连接失败", str(exc))

    def disconnect_device(self) -> None:
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.fake = None
        self._set_connected(False, "")

    def _set_connected(self, on: bool, name: str) -> None:
        if on:
            self.btn_conn.setText("断开")
            self.lbl_link.setText(f"● 已连接 {name}")
            self.lbl_link.setStyleSheet("color:#1b7f3a; font-weight:bold;")
            self.statusBar().showMessage(f"已连接：{name}")
        else:
            self.btn_conn.setText("连接")
            self.lbl_link.setText("● 断开")
            self.lbl_link.setStyleSheet("color:#b00020; font-weight:bold;")
            self.statusBar().showMessage("未连接")

    def _write(self, data: bytes, note: str = "") -> None:
        if not (self.ser or self.fake):
            QMessageBox.information(self, "未连接", "请先连接开发板或打开模拟器。")
            return
        try:
            if self.fake:
                self.fake.write(data)
            else:
                assert self.ser is not None
                self.ser.write(data)
        except Exception as exc:
            self.statusBar().showMessage(f"串口发送失败: {exc}")
            self.disconnect_device()
            return
        self._append_raw("TX", data, note)

    def send_raw(self) -> None:
        text = self.edit_send.text().strip()
        if not text:
            return
        try:
            if self.chk_hex.isChecked():
                data = bytes(int(x, 16) for x in text.replace(",", " ").split())
            else:
                data = text.encode("utf-8")
        except ValueError:
            QMessageBox.warning(self, "格式错误", "十六进制格式不正确，例如：AA 55 00 13 13")
            return
        self._write(data, "RAW")

    def _mark_led_edit(self) -> None:
        # 用户正在改勾选时，不要被周期上报立刻改回去。
        self._led_edit_hold = True

    def cmd_set_led(self) -> None:
        mask = 0
        for i, cb in enumerate(self.led_checks):
            if cb.isChecked():
                mask |= 1 << i
        self._led_edit_hold = False
        self._write(pack_set_led(mask), "SET_LED")

    def cmd_set_period(self) -> None:
        self._write(pack_set_period(self.spin_period.value()), "SET_PERIOD")

    def cmd_set_alarm(self) -> None:
        cfg = AlarmConfig(
            enable=1 if self.chk_alarm_en.isChecked() else 0,
            v37_high_mv=self.spin_v37.value(),
            v38_high_mv=self.spin_v38.value(),
            f39_high_hz=self.spin_f39.value(),
            f40_high_hz=self.spin_f40.value(),
        )
        self._write(pack_set_alarm(cfg), "SET_ALARM")

    def inject_bad(self) -> None:
        if self.fake:
            self.fake.inject_bad_checksum = True
            self.statusBar().showMessage("模拟器将在下一帧故意写错校验字节")
        else:
            QMessageBox.information(self, "仅模拟器", "坏校验注入只在模拟器模式下可用。")

    def toggle_csv(self) -> None:
        if self.csv_file:
            self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None
            self.btn_csv.setText("开始记录")
            self.lbl_csv.setText("未记录")
            return
        path, _ = QFileDialog.getSaveFileName(self, "保存 CSV", "daq_log.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            self.csv_file = open(path, "w", newline="", encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "无法记录", str(exc))
            return
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow(
            ["time", "tick_ms", "mv_r37", "mv_r38", "freq_r39", "freq_r40", "keys", "leds", "alarm", "period_ms"]
        )
        self.btn_csv.setText("停止记录")
        self.lbl_csv.setText(path)

    def _poll_rx(self) -> None:
        data = b""
        if self.fake:
            data = self.fake.read()
        elif self.ser:
            try:
                n = self.ser.in_waiting
                if n:
                    data = self.ser.read(n)
            except Exception as exc:
                self.statusBar().showMessage(f"串口读取失败: {exc}")
                self.disconnect_device()
                return
        if not data:
            self.lbl_chkerr.setText(str(self.parser.checksum_errors))
            return
        self._append_raw("RX", data)
        for frame in self.parser.feed(data):
            self._on_frame(frame.typ, frame.payload)
        self.lbl_frames.setText(str(self.parser.frames_ok))
        self.lbl_chkerr.setText(str(self.parser.checksum_errors))

    def _on_frame(self, typ: int, payload: bytes) -> None:
        if typ == TYPE_SAMPLE:
            try:
                sample = Sample.from_payload(payload)
            except ValueError:
                return
            # 回放期间右侧数值、曲线和报警日志都跟 CSV，避免实时采样把回放值盖掉。
            if not self._replaying:
                self._show_sample(sample)
        elif typ == TYPE_ACK and len(payload) >= 2:
            self.statusBar().showMessage(f"ACK cmd=0x{payload[0]:02X} status={payload[1]}")
        elif typ == TYPE_PONG and len(payload) >= 6:
            tick = int.from_bytes(payload[0:4], "little")
            ver = int.from_bytes(payload[4:6], "little")
            self.statusBar().showMessage(f"PONG tick={tick} fw=0x{ver:04X}")

    def _update_live_labels(self, s: Sample, replay: bool = False) -> None:
        self.last_sample = s
        raw37 = "回放" if replay else f"raw {s.raw_r37}"
        raw38 = "回放" if replay else f"raw {s.raw_r38}"
        self.lbl_v37.setText(f"{s.mv_r37} mV   ({raw37})")
        self.lbl_v38.setText(f"{s.mv_r38} mV   ({raw38})")
        self.lbl_f39.setText(f"{s.freq_r39} Hz")
        self.lbl_f40.setText(f"{s.freq_r40} Hz")
        keys = "".join("1" if s.keys & (1 << i) else "0" for i in range(4))
        self.lbl_keys.setText(f"B1-B4 = {keys}")
        self.lbl_leds.setText(f"0x{s.leds:02X}")
        if not self._led_edit_hold:
            for i, cb in enumerate(self.led_checks):
                cb.blockSignals(True)
                cb.setChecked(bool(s.leds & (1 << i)))
                cb.blockSignals(False)
        self.lbl_period.setText(f"{s.period_ms} ms   流发送={'开' if s.stream_on else '关'}")
        if s.alarm:
            self.lbl_alarm.setText(f"报警  flags=0x{s.alarm:02X}")
            self.lbl_alarm.setStyleSheet("color:#b00020; font-weight:bold;")
        else:
            self.lbl_alarm.setText("正常")
            self.lbl_alarm.setStyleSheet("color:green; font-weight:bold;")
        for line in self.alarm_log.update(s.alarm):
            if replay:
                line = "回放 " + line
                self.alarm_log.lines[-1] = line
            self.alarm_view.append(line)

    def _show_sample(self, s: Sample, replay: bool = False) -> None:
        self._update_live_labels(s, replay=replay)
        # 暂停时仍接收数据，但曲线和窗口统计停在当前画面，方便看某一时刻。
        if self._plots_paused and not replay:
            return

        if replay:
            t = self._replay_times[self._replay_index]
        else:
            t = time.monotonic() - self.t0
        self.t_hist.append(t)
        self.v37_hist.append(s.mv_r37)
        self.v38_hist.append(s.mv_r38)
        self.f39_hist.append(s.freq_r39)
        self.f40_hist.append(s.freq_r40)
        xs = list(self.t_hist)
        self.curve_v37.setData(xs, list(self.v37_hist))
        self.curve_v38.setData(xs, list(self.v38_hist))
        self.curve_f39.setData(xs, list(self.f39_hist))
        self.curve_f40.setData(xs, list(self.f40_hist))
        self._refresh_stats()

        if self.csv_writer and not replay:
            self.csv_writer.writerow(
                [datetime.now().isoformat(timespec="milliseconds"), s.tick_ms, s.mv_r37, s.mv_r38,
                 s.freq_r39, s.freq_r40, s.keys, s.leds, s.alarm, s.period_ms]
            )
            self.csv_file.flush()

    def _refresh_stats(self) -> None:
        def fmt(values, unit: str) -> str:
            st = window_stats(list(values))
            if st["current"] is None:
                return "--"
            return (
                f"{st['current']:.0f} / {st['min']:.0f} / {st['max']:.0f} / {st['avg']:.1f} {unit}"
            )

        self.lbl_stat_v37.setText(fmt(self.v37_hist, "mV"))
        self.lbl_stat_v38.setText(fmt(self.v38_hist, "mV"))
        self.lbl_stat_f39.setText(fmt(self.f39_hist, "Hz"))
        self.lbl_stat_f40.setText(fmt(self.f40_hist, "Hz"))

    def toggle_plot_pause(self) -> None:
        self._plots_paused = not self._plots_paused
        if self._plots_paused:
            self.btn_pause.setText("继续曲线")
            self.lbl_pause.setText("曲线：已暂停")
        else:
            self.btn_pause.setText("暂停曲线")
            self.lbl_pause.setText("曲线：运行中")

    def reset_stats(self) -> None:
        self.t_hist.clear()
        self.v37_hist.clear()
        self.v38_hist.clear()
        self.f39_hist.clear()
        self.f40_hist.clear()
        self.t0 = time.monotonic()
        self.curve_v37.setData([], [])
        self.curve_v38.setData([], [])
        self.curve_f39.setData([], [])
        self.curve_f40.setData([], [])
        self._refresh_stats()

    def export_plots(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出曲线", "plots.png", "PNG (*.png)")
        if not path:
            return
        self.plots.grab().save(path)
        self.statusBar().showMessage(f"已导出曲线：{path}")

    def save_alarm_log(self) -> None:
        if not self.alarm_log.lines:
            QMessageBox.information(self, "报警日志", "还没有报警开始或解除记录。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "保存报警日志", "alarm_log.txt", "文本 (*.txt)")
        if not path:
            return
        Path(path).write_text("\n".join(self.alarm_log.lines) + "\n", encoding="utf-8")
        self.statusBar().showMessage(f"已保存报警日志：{path}")

    def open_replay_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开回放 CSV", "", "CSV (*.csv)")
        if not path:
            return
        self.load_replay_file(path)

    def load_replay_file(self, path: str) -> None:
        try:
            rows = load_csv_rows(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "无法回放", str(exc))
            return
        self.replay_timer.stop()
        self._replay_rows = rows
        self._replay_times = replay_time_axis(rows)
        self._replay_index = 0
        self._replaying = False
        self.btn_replay.setText("播放")
        self.lbl_replay.setText(f"已加载 {len(rows)} 行：{path}")

    def toggle_replay(self) -> None:
        if not self._replay_rows:
            QMessageBox.information(self, "CSV 回放", "请先打开一份本软件记录的 CSV。")
            return
        if self.replay_timer.isActive():
            self.replay_timer.stop()
            self.btn_replay.setText("播放")
            self.lbl_replay.setText(f"已暂停，下一行 {self._replay_index + 1}/{len(self._replay_rows)}")
            return
        if self._replay_index >= len(self._replay_rows) or self._replay_index == 0:
            self._replay_index = 0
            self.reset_stats()
            self.alarm_log.reset()
            self.alarm_view.clear()
        self._replaying = True
        self.btn_replay.setText("暂停回放")
        self._replay_step()

    def _replay_step(self) -> None:
        if self._replay_index >= len(self._replay_rows):
            self.replay_timer.stop()
            self._replaying = False
            self.btn_replay.setText("播放")
            self.lbl_replay.setText("回放结束")
            return
        row = self._replay_rows[self._replay_index]
        sample = Sample(
            tick_ms=row.tick_ms,
            raw_r37=0,
            raw_r38=0,
            mv_r37=row.mv_r37,
            mv_r38=row.mv_r38,
            freq_r39=row.freq_r39,
            freq_r40=row.freq_r40,
            keys=row.keys,
            leds=row.leds,
            alarm=row.alarm,
            stream_on=1,
            period_ms=row.period_ms,
        )
        self._show_sample(sample, replay=True)
        self._replay_index += 1
        self.lbl_replay.setText(f"回放 {self._replay_index}/{len(self._replay_rows)}")
        speed = float(self.speed_combo.currentData())
        self.replay_timer.start(replay_interval_ms(row.period_ms, speed))

    def _append_raw(self, direction: str, data: bytes, note: str = "") -> None:
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
        extra = f" {note}" if note else ""
        line = f"{direction}{extra}  HEX: {_hexdump(data)}\n     TXT: {text}"
        self.raw_view.append(line)
        # 防止文本框无限增长
        if self.raw_view.document().blockCount() > 400:
            cursor = self.raw_view.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start)
            cursor.select(cursor.SelectionType.BlockUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.replay_timer.stop()
        if self.csv_file:
            self.csv_file.close()
        self.disconnect_device()
        super().closeEvent(event)


def _apply_cjk_font(app) -> None:
    """Windows 优先微软雅黑；Linux 演示环境使用系统中的中文字体。"""
    families = set(QFontDatabase.families())
    for name in ("Microsoft YaHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "Source Han Sans SC"):
        if name in families:
            app.setFont(QFont(name, 10))
            return


def run_app(simulator: bool = False) -> None:
    import sys
    from PySide6.QtWidgets import QApplication

    pg.setConfigOptions(antialias=True)
    app = QApplication(sys.argv)
    _apply_cjk_font(app)
    win = MainWindow(start_simulator=simulator)
    win.show()
    sys.exit(app.exec())

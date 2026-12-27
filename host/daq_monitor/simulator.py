"""进程内虚拟下位机。Windows 上无需虚拟串口驱动，勾选“模拟器”即可演示。"""

from __future__ import annotations

import math
import time
from collections import deque

from .protocol import (
    ACK_BAD_LEN,
    ACK_BAD_VALUE,
    ACK_OK,
    TYPE_ACK,
    TYPE_GET_STATUS,
    TYPE_PING,
    TYPE_PONG,
    TYPE_SAMPLE,
    TYPE_SET_ALARM,
    TYPE_SET_LED,
    TYPE_SET_PERIOD,
    AlarmConfig,
    FrameParser,
    Sample,
    pack_frame,
)


class FakeDevice:
    """行为尽量接近真机固件：周期上报 SAMPLE，响应上位机命令。"""

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.period_ms = 200
        self.stream_on = 1
        self.leds = 0
        self.keys = 0
        self.alarm_cfg = AlarmConfig(1, 3000, 3000, 10000, 10000)
        self._parser = FrameParser()
        self._tx = deque()
        self._last_sample = 0.0
        self.inject_bad_checksum = False

    def write(self, data: bytes) -> None:
        for frame in self._parser.feed(data):
            self._handle(frame.typ, frame.payload)

    def read(self, _n: int = 4096) -> bytes:
        """界面定时来取数据。到了采样周期就生成一帧 SAMPLE。"""
        self._maybe_sample()
        if not self._tx:
            return b""
        chunks = []
        while self._tx:
            chunks.append(self._tx.popleft())
        return b"".join(chunks)

    def _now_ms(self) -> int:
        return int((time.monotonic() - self.t0) * 1000)

    def _wave(self) -> tuple[int, int, int, int]:
        t = time.monotonic() - self.t0
        # 两路电压：缓慢正弦 + 少量抖动，范围大约 0.4~2.9 V
        v37 = 1.65 + 1.15 * math.sin(t * 0.7)
        v38 = 1.65 + 1.05 * math.sin(t * 0.45 + 1.2)
        mv37 = max(0, min(3300, int(v37 * 1000)))
        mv38 = max(0, min(3300, int(v38 * 1000)))
        # 两路频率：模拟 555 电位器，大约 800~12000 Hz
        f39 = int(4000 + 3200 * math.sin(t * 0.33))
        f40 = int(5500 + 2800 * math.sin(t * 0.51 + 0.6))
        return mv37, mv38, max(0, f39), max(0, f40)

    def _sample(self) -> Sample:
        mv37, mv38, f39, f40 = self._wave()
        raw37 = int(mv37 * 4095 / 3300)
        raw38 = int(mv38 * 4095 / 3300)
        alarm = 0
        if self.alarm_cfg.enable:
            if mv37 > self.alarm_cfg.v37_high_mv:
                alarm |= 0x01
            if mv38 > self.alarm_cfg.v38_high_mv:
                alarm |= 0x02
            if f39 > self.alarm_cfg.f39_high_hz:
                alarm |= 0x04
            if f40 > self.alarm_cfg.f40_high_hz:
                alarm |= 0x08
        leds = self.leds
        if alarm:
            leds |= 0x10
        else:
            leds &= ~0x10
        self.leds = leds
        return Sample(
            tick_ms=self._now_ms(),
            raw_r37=raw37,
            raw_r38=raw38,
            mv_r37=mv37,
            mv_r38=mv38,
            freq_r39=f39,
            freq_r40=f40,
            keys=self.keys,
            leds=leds,
            alarm=alarm,
            stream_on=self.stream_on,
            period_ms=self.period_ms,
        )

    def _emit(self, typ: int, payload: bytes) -> None:
        frame = bytearray(pack_frame(typ, payload))
        if self.inject_bad_checksum:
            frame[-1] ^= 0xFF
            self.inject_bad_checksum = False
        self._tx.append(bytes(frame))

    def _ack(self, cmd: int, status: int) -> None:
        self._emit(TYPE_ACK, bytes([cmd, status]))

    def _maybe_sample(self) -> None:
        now = time.monotonic()
        if not self.stream_on:
            return
        if (now - self._last_sample) * 1000.0 >= self.period_ms:
            self._last_sample = now
            self._emit(TYPE_SAMPLE, self._sample().to_payload())

    def _handle(self, typ: int, payload: bytes) -> None:
        if typ == TYPE_SET_LED:
            if len(payload) != 1:
                self._ack(typ, ACK_BAD_LEN)
                return
            self.leds = payload[0]
            self._ack(typ, ACK_OK)
        elif typ == TYPE_SET_PERIOD:
            if len(payload) != 2:
                self._ack(typ, ACK_BAD_LEN)
                return
            period = int.from_bytes(payload, "little")
            if period < 50 or period > 2000:
                self._ack(typ, ACK_BAD_VALUE)
            else:
                self.period_ms = period
                self._ack(typ, ACK_OK)
        elif typ == TYPE_SET_ALARM:
            try:
                self.alarm_cfg = AlarmConfig.from_payload(payload)
            except ValueError:
                self._ack(typ, ACK_BAD_LEN)
                return
            self._ack(typ, ACK_OK)
        elif typ == TYPE_PING:
            t = self._now_ms()
            payload = t.to_bytes(4, "little") + (0x0100).to_bytes(2, "little")
            self._emit(TYPE_PONG, payload)
        elif typ == TYPE_GET_STATUS:
            self._emit(TYPE_SAMPLE, self._sample().to_payload())
            self._ack(typ, ACK_OK)
        else:
            self._ack(typ, ACK_BAD_VALUE)

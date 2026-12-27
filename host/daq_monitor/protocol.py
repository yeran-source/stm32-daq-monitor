"""串口帧编解码。与 firmware/BSP/protocol.c 以及 docs/protocol.md 保持一致。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

SOF0 = 0xAA
SOF1 = 0x55
MAX_PAYLOAD = 64

TYPE_SAMPLE = 0x01
TYPE_ACK = 0x02
TYPE_PONG = 0x03
TYPE_SET_LED = 0x10
TYPE_SET_PERIOD = 0x11
TYPE_SET_ALARM = 0x12
TYPE_PING = 0x13
TYPE_GET_STATUS = 0x14

ACK_OK = 0
ACK_BAD_LEN = 1
ACK_BAD_VALUE = 2

SAMPLE_PAYLOAD_LEN = 26
ALARM_PAYLOAD_LEN = 13


def checksum(length: int, typ: int, payload: bytes) -> int:
    chk = (length ^ typ) & 0xFF
    for b in payload:
        chk ^= b
    return chk


def pack_frame(typ: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too long")
    length = len(payload)
    chk = checksum(length, typ, payload)
    return bytes([SOF0, SOF1, length, typ]) + payload + bytes([chk])


def _u16(n: int) -> bytes:
    return int(n).to_bytes(2, "little")


def _u32(n: int) -> bytes:
    return int(n).to_bytes(4, "little")


@dataclass
class Sample:
    tick_ms: int
    raw_r37: int
    raw_r38: int
    mv_r37: int
    mv_r38: int
    freq_r39: int
    freq_r40: int
    keys: int
    leds: int
    alarm: int
    stream_on: int
    period_ms: int

    def to_payload(self) -> bytes:
        return (
            _u32(self.tick_ms)
            + _u16(self.raw_r37)
            + _u16(self.raw_r38)
            + _u16(self.mv_r37)
            + _u16(self.mv_r38)
            + _u32(self.freq_r39)
            + _u32(self.freq_r40)
            + bytes([self.keys & 0xFF, self.leds & 0xFF, self.alarm & 0xFF, self.stream_on & 0xFF])
            + _u16(self.period_ms)
        )

    @classmethod
    def from_payload(cls, payload: bytes) -> "Sample":
        if len(payload) != SAMPLE_PAYLOAD_LEN:
            raise ValueError(f"SAMPLE payload length {len(payload)} != {SAMPLE_PAYLOAD_LEN}")
        return cls(
            tick_ms=int.from_bytes(payload[0:4], "little"),
            raw_r37=int.from_bytes(payload[4:6], "little"),
            raw_r38=int.from_bytes(payload[6:8], "little"),
            mv_r37=int.from_bytes(payload[8:10], "little"),
            mv_r38=int.from_bytes(payload[10:12], "little"),
            freq_r39=int.from_bytes(payload[12:16], "little"),
            freq_r40=int.from_bytes(payload[16:20], "little"),
            keys=payload[20],
            leds=payload[21],
            alarm=payload[22],
            stream_on=payload[23],
            period_ms=int.from_bytes(payload[24:26], "little"),
        )


@dataclass
class AlarmConfig:
    enable: int
    v37_high_mv: int
    v38_high_mv: int
    f39_high_hz: int
    f40_high_hz: int

    def to_payload(self) -> bytes:
        return (
            bytes([self.enable & 0xFF])
            + _u16(self.v37_high_mv)
            + _u16(self.v38_high_mv)
            + _u32(self.f39_high_hz)
            + _u32(self.f40_high_hz)
        )

    @classmethod
    def from_payload(cls, payload: bytes) -> "AlarmConfig":
        if len(payload) != ALARM_PAYLOAD_LEN:
            raise ValueError("ALARM payload length mismatch")
        return cls(
            enable=payload[0],
            v37_high_mv=int.from_bytes(payload[1:3], "little"),
            v38_high_mv=int.from_bytes(payload[3:5], "little"),
            f39_high_hz=int.from_bytes(payload[5:9], "little"),
            f40_high_hz=int.from_bytes(payload[9:13], "little"),
        )


def pack_set_led(mask: int) -> bytes:
    return pack_frame(TYPE_SET_LED, bytes([mask & 0xFF]))


def pack_set_period(period_ms: int) -> bytes:
    return pack_frame(TYPE_SET_PERIOD, _u16(period_ms))


def pack_set_alarm(cfg: AlarmConfig) -> bytes:
    return pack_frame(TYPE_SET_ALARM, cfg.to_payload())


def pack_ping() -> bytes:
    return pack_frame(TYPE_PING)


def pack_get_status() -> bytes:
    return pack_frame(TYPE_GET_STATUS)


@dataclass
class Frame:
    typ: int
    payload: bytes

    @property
    def raw(self) -> bytes:
        return pack_frame(self.typ, self.payload)


class FrameParser:
    """流式解析器：可一次喂入任意长度字节，吐出完整帧。"""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.checksum_errors = 0
        self.frames_ok = 0
        self.resync_bytes = 0

    def feed(self, data: bytes) -> list[Frame]:
        """喂入任意长度字节。串口一次读到的不一定刚好是一整帧。"""
        self._buf.extend(data)
        frames: list[Frame] = []
        while True:
            frame = self._try_pop()
            if frame is None:
                break
            frames.append(frame)
        return frames

    def _try_pop(self) -> Optional[Frame]:
        buf = self._buf
        while True:
            if len(buf) < 2:
                return None
            # 寻找帧头
            start = 0
            found = False
            while start + 1 < len(buf):
                if buf[start] == SOF0 and buf[start + 1] == SOF1:
                    found = True
                    break
                start += 1
                self.resync_bytes += 1
            if not found:
                # 保留最后一个字节，它可能是下一帧的 0xAA
                if buf and buf[-1] == SOF0:
                    del buf[:-1]
                else:
                    buf.clear()
                return None
            if start:
                del buf[:start]
            if len(buf) < 4:
                return None
            length = buf[2]
            typ = buf[3]
            if length > MAX_PAYLOAD:
                self.checksum_errors += 1
                del buf[0]
                continue
            total = 5 + length
            if len(buf) < total:
                return None
            payload = bytes(buf[4 : 4 + length])
            chk = buf[4 + length]
            del buf[:total]
            if chk != checksum(length, typ, payload):
                self.checksum_errors += 1
                # 错误校验字节可能正好是下一帧帧头 0xAA，放回去继续同步。
                if chk == SOF0:
                    buf.insert(0, SOF0)
                continue
            self.frames_ok += 1
            return Frame(typ=typ, payload=payload)

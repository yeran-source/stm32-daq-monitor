"""协议编解码测试。运行：在 host/ 目录执行 pytest。"""

from daq_monitor.protocol import (
    TYPE_SAMPLE,
    TYPE_SET_ALARM,
    AlarmConfig,
    FrameParser,
    Sample,
    checksum,
    pack_frame,
    pack_set_alarm,
    pack_set_led,
    pack_set_period,
)
from daq_monitor.simulator import FakeDevice


def test_checksum_known_vector():
    payload = bytes([0x01, 0x02, 0x03])
    # LEN=3, TYPE=0x10, 3^0x10=0x13, 0x13^1^2^3=0x13
    assert checksum(3, 0x10, payload) == 0x13


def test_pack_and_parse_roundtrip():
    raw = pack_set_led(0xA5)
    parser = FrameParser()
    frames = parser.feed(raw)
    assert len(frames) == 1
    assert frames[0].typ == 0x10
    assert frames[0].payload == bytes([0xA5])
    assert parser.checksum_errors == 0
    assert parser.frames_ok == 1


def test_sample_payload_roundtrip():
    s = Sample(
        tick_ms=123456,
        raw_r37=2048,
        raw_r38=1024,
        mv_r37=1650,
        mv_r38=825,
        freq_r39=1234,
        freq_r40=5678,
        keys=0b0101,
        leds=0b10000001,
        alarm=0b0010,
        stream_on=1,
        period_ms=200,
    )
    payload = s.to_payload()
    assert len(payload) == 26
    back = Sample.from_payload(payload)
    assert back == s

    parser = FrameParser()
    frames = parser.feed(pack_frame(TYPE_SAMPLE, payload))
    assert frames[0].typ == TYPE_SAMPLE
    assert Sample.from_payload(frames[0].payload) == s


def test_parser_handles_split_and_noise():
    frame = pack_set_period(350)
    parser = FrameParser()
    assert parser.feed(b"\x00\x11" + frame[:3]) == []
    frames = parser.feed(frame[3:])
    assert len(frames) == 1
    assert frames[0].payload == (350).to_bytes(2, "little")


def test_bad_checksum_counted():
    raw = bytearray(pack_set_led(0x01))
    raw[-1] ^= 0xFF
    parser = FrameParser()
    frames = parser.feed(bytes(raw))
    assert frames == []
    assert parser.checksum_errors == 1
    assert parser.frames_ok == 0


def test_parser_recovers_after_bad_frame():
    bad = bytearray(pack_set_led(0x01))
    bad[-1] ^= 0xFF
    good = pack_set_period(250)
    parser = FrameParser()
    frames = parser.feed(bytes(bad) + good)
    assert parser.checksum_errors == 1
    assert len(frames) == 1
    assert frames[0].payload == (250).to_bytes(2, "little")


def test_bad_checksum_byte_can_be_next_sof():
    bad = bytearray(pack_set_led(0x02))
    bad[-1] = 0xAA  # 故意让错误校验字节等于下一帧帧头
    good = pack_set_led(0x03)
    parser = FrameParser()
    frames = parser.feed(bytes(bad) + good[1:])  # good 自己的 AA 被 bad 的末字节顶替
    assert any(f.payload == bytes([0x03]) for f in frames)


def test_alarm_pack():
    cfg = AlarmConfig(1, 3000, 2800, 9000, 11000)
    raw = pack_set_alarm(cfg)
    parser = FrameParser()
    frames = parser.feed(raw)
    assert frames[0].typ == TYPE_SET_ALARM
    assert AlarmConfig.from_payload(frames[0].payload) == cfg


def test_simulator_responds_to_ping_and_period():
    dev = FakeDevice()
    from daq_monitor.protocol import pack_ping, TYPE_PONG, TYPE_ACK

    dev.write(pack_ping())
    parser = FrameParser()
    frames = parser.feed(dev.read())
    assert any(f.typ == TYPE_PONG for f in frames)

    dev.write(pack_set_period(100))
    frames = parser.feed(dev.read())
    acks = [f for f in frames if f.typ == TYPE_ACK]
    assert acks and acks[0].payload[1] == 0
    assert dev.period_ms == 100

    dev.write(pack_set_period(10))
    frames = parser.feed(dev.read())
    acks = [f for f in frames if f.typ == TYPE_ACK]
    assert acks and acks[-1].payload[1] == 2
    assert dev.period_ms == 100

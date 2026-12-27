#include "protocol.h"
#include <string.h>

enum {
    ST_SOF0 = 0,
    ST_SOF1,
    ST_LEN,
    ST_TYPE,
    ST_PAYLOAD,
    ST_CHK
};

uint8_t Proto_Checksum(uint8_t len, uint8_t type, const uint8_t *payload)
{
    uint8_t chk = (uint8_t)(len ^ type);
    for (uint8_t i = 0; i < len; i++) {
        chk ^= payload[i];
    }
    return chk;
}

uint16_t Proto_Pack(uint8_t type, const uint8_t *payload, uint8_t len,
                    uint8_t *out, uint16_t out_max)
{
    uint16_t total = (uint16_t)(5u + len); /* SOF0 SOF1 LEN TYPE CHK + payload */
    if (len > PROTO_MAX_PAYLOAD || out_max < total) {
        return 0;
    }
    out[0] = PROTO_SOF0;
    out[1] = PROTO_SOF1;
    out[2] = len;
    out[3] = type;
    if (len > 0u && payload != NULL) {
        memcpy(&out[4], payload, len);
    }
    out[4u + len] = Proto_Checksum(len, type, payload);
    return total;
}

static void put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)(v >> 8);
}

static void put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint16_t get_u16(const uint8_t *p)
{
    return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static uint32_t get_u32(const uint8_t *p)
{
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

void Proto_PackSample(const SamplePayload *s, uint8_t *payload)
{
    put_u32(&payload[0], s->tick_ms);
    put_u16(&payload[4], s->raw_r37);
    put_u16(&payload[6], s->raw_r38);
    put_u16(&payload[8], s->mv_r37);
    put_u16(&payload[10], s->mv_r38);
    put_u32(&payload[12], s->freq_r39);
    put_u32(&payload[16], s->freq_r40);
    payload[20] = s->keys;
    payload[21] = s->leds;
    payload[22] = s->alarm;
    payload[23] = s->stream_on;
    put_u16(&payload[24], s->period_ms);
}

void Proto_UnpackSample(const uint8_t *payload, SamplePayload *s)
{
    s->tick_ms   = get_u32(&payload[0]);
    s->raw_r37   = get_u16(&payload[4]);
    s->raw_r38   = get_u16(&payload[6]);
    s->mv_r37    = get_u16(&payload[8]);
    s->mv_r38    = get_u16(&payload[10]);
    s->freq_r39  = get_u32(&payload[12]);
    s->freq_r40  = get_u32(&payload[16]);
    s->keys      = payload[20];
    s->leds      = payload[21];
    s->alarm     = payload[22];
    s->stream_on = payload[23];
    s->period_ms = get_u16(&payload[24]);
}

void Proto_PackAlarm(const AlarmConfig *a, uint8_t *payload)
{
    payload[0] = a->enable;
    put_u16(&payload[1], a->v37_high_mv);
    put_u16(&payload[3], a->v38_high_mv);
    put_u32(&payload[5], a->f39_high_hz);
    put_u32(&payload[9], a->f40_high_hz);
}

int Proto_UnpackAlarm(const uint8_t *payload, uint8_t len, AlarmConfig *a)
{
    if (len != ALARM_PAYLOAD_LEN) {
        return -1;
    }
    a->enable      = payload[0];
    a->v37_high_mv = get_u16(&payload[1]);
    a->v38_high_mv = get_u16(&payload[3]);
    a->f39_high_hz = get_u32(&payload[5]);
    a->f40_high_hz = get_u32(&payload[9]);
    return 0;
}

void ProtoParser_Init(ProtoParser *p)
{
    memset(p, 0, sizeof(*p));
}

int ProtoParser_Feed(ProtoParser *p, uint8_t byte)
{
    switch (p->state) {
    case ST_SOF0:
        if (byte == PROTO_SOF0) {
            p->state = ST_SOF1;
        }
        break;
    case ST_SOF1:
        if (byte == PROTO_SOF1) {
            p->state = ST_LEN;
        } else if (byte != PROTO_SOF0) {
            p->state = ST_SOF0;
        }
        break;
    case ST_LEN:
        if (byte > PROTO_MAX_PAYLOAD) {
            p->checksum_errors++;
            p->state = ST_SOF0;
        } else {
            p->len = byte;
            p->state = ST_TYPE;
        }
        break;
    case ST_TYPE:
        p->type = byte;
        p->idx = 0;
        p->state = (p->len == 0u) ? ST_CHK : ST_PAYLOAD;
        break;
    case ST_PAYLOAD:
        p->payload[p->idx++] = byte;
        if (p->idx >= p->len) {
            p->state = ST_CHK;
        }
        break;
    case ST_CHK:
        if (byte == Proto_Checksum(p->len, p->type, p->payload)) {
            p->state = ST_SOF0;
            p->frames_ok++;
            return 1;
        }
        p->checksum_errors++;
        /* 校验字节本身可能正好是下一帧的 0xAA，不能直接丢掉。 */
        p->state = (byte == PROTO_SOF0) ? ST_SOF1 : ST_SOF0;
        break;
    default:
        p->state = ST_SOF0;
        break;
    }
    return 0;
}

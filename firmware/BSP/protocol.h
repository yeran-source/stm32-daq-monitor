#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stdint.h>
#include <stddef.h>

/*
 * 串口帧格式（详见 docs/protocol.md）
 *   AA 55 | LEN | TYPE | PAYLOAD[LEN] | CHK
 * CHK = LEN XOR TYPE XOR payload 各字节
 */

#define PROTO_SOF0           0xAAu
#define PROTO_SOF1           0x55u
#define PROTO_MAX_PAYLOAD    64u

/* MCU -> PC */
#define PROTO_TYPE_SAMPLE    0x01u
#define PROTO_TYPE_ACK       0x02u
#define PROTO_TYPE_PONG      0x03u

/* PC -> MCU */
#define PROTO_TYPE_SET_LED   0x10u
#define PROTO_TYPE_SET_PERIOD 0x11u
#define PROTO_TYPE_SET_ALARM 0x12u
#define PROTO_TYPE_PING      0x13u
#define PROTO_TYPE_GET_STATUS 0x14u

#define PROTO_ACK_OK         0u
#define PROTO_ACK_BAD_LEN    1u
#define PROTO_ACK_BAD_VALUE  2u

#define SAMPLE_PAYLOAD_LEN   26u
#define ALARM_PAYLOAD_LEN    13u

typedef struct {
    uint32_t tick_ms;
    uint16_t raw_r37;
    uint16_t raw_r38;
    uint16_t mv_r37;
    uint16_t mv_r38;
    uint32_t freq_r39;
    uint32_t freq_r40;
    uint8_t  keys;
    uint8_t  leds;
    uint8_t  alarm;
    uint8_t  stream_on;
    uint16_t period_ms;
} SamplePayload;

typedef struct {
    uint8_t  enable;
    uint16_t v37_high_mv;
    uint16_t v38_high_mv;
    uint32_t f39_high_hz;
    uint32_t f40_high_hz;
} AlarmConfig;

uint8_t Proto_Checksum(uint8_t len, uint8_t type, const uint8_t *payload);
uint16_t Proto_Pack(uint8_t type, const uint8_t *payload, uint8_t len,
                    uint8_t *out, uint16_t out_max);

void Proto_PackSample(const SamplePayload *s, uint8_t *payload);
void Proto_UnpackSample(const uint8_t *payload, SamplePayload *s);
void Proto_PackAlarm(const AlarmConfig *a, uint8_t *payload);
int  Proto_UnpackAlarm(const uint8_t *payload, uint8_t len, AlarmConfig *a);

/* 逐字节喂入解析器。收齐一帧且校验正确时返回 1。 */
typedef struct {
    uint8_t state;
    uint8_t len;
    uint8_t type;
    uint8_t idx;
    uint8_t payload[PROTO_MAX_PAYLOAD];
    uint32_t checksum_errors;
    uint32_t frames_ok;
} ProtoParser;

void ProtoParser_Init(ProtoParser *p);
int  ProtoParser_Feed(ProtoParser *p, uint8_t byte);

#endif

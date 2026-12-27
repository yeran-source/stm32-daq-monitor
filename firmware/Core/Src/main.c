/*
 * 基于 STM32G431 的数据采集与上位机监控 — 下位机固件
 * 开发板：国信长天 CT117E-M4
 *
 * 主循环做四件事：
 *   1. 按采样周期读取 ADC / 频率 / 按键
 *   2. 按协议打包，经 USART1 发给电脑
 *   3. 解析电脑下发的命令（LED、周期、报警阈值）
 *   4. 刷新 LCD 状态
 */
#include "main.h"
#include "board_gpio.h"
#include "board_adc.h"
#include "board_freq.h"
#include "board_uart.h"
#include "protocol.h"
#include "lcd.h"
#include <stdio.h>
#include <string.h>

#define FW_VERSION          0x0100u
#define PERIOD_MIN_MS       50u
#define PERIOD_MAX_MS       2000u
#define PERIOD_DEFAULT_MS   200u

static uint16_t g_period_ms = PERIOD_DEFAULT_MS;
static uint8_t  g_stream_on = 1;
static AlarmConfig g_alarm = {
    .enable = 1,
    .v37_high_mv = 3000,
    .v38_high_mv = 3000,
    .f39_high_hz = 10000,
    .f40_high_hz = 10000,
};

static SamplePayload g_sample;
static ProtoParser g_parser;

static void SystemClock_Config(void);
static void App_HandleCommand(uint8_t type, const uint8_t *payload, uint8_t len);
static void App_SendAck(uint8_t cmd, uint8_t status);
static void App_SampleOnce(void);
static void App_SendSample(void);
static void App_UpdateAlarmAndLed(void);
static void App_UpdateLcd(void);
static void App_HandleKeys(void);

int main(void)
{
    HAL_Init();
    SystemClock_Config();

    Board_GPIO_Init();
    LCD_Init();
    Board_ADC_Init();
    Board_FREQ_Init();
    Board_UART_Init();
    ProtoParser_Init(&g_parser);

    LCD_SetBackColor(LCD_BLACK);
    LCD_SetTextColor(LCD_CYAN);
    LCD_ShowLine(0, "STM32G431 DAQ Monitor");
    LCD_SetTextColor(LCD_WHITE);
    LCD_ShowLine(1, "CT117E-M4  USART1 115200");

    uint32_t last_sample = 0;
    uint32_t last_lcd = 0;

    while (1) {
        uint8_t byte;
        /* 中断只负责把字节放进缓冲区，这里再逐字节拆帧。 */
        while (UART_ReadByte(&byte)) {
            if (ProtoParser_Feed(&g_parser, byte)) {
                App_HandleCommand(g_parser.type, g_parser.payload, g_parser.len);
            }
        }

        App_HandleKeys();
        FREQ_PollTimeout();

        if ((HAL_GetTick() - last_sample) >= g_period_ms) {
            last_sample = HAL_GetTick();
            App_SampleOnce();
            App_UpdateAlarmAndLed();
            if (g_stream_on) {
                App_SendSample();
            }
        }

        if ((HAL_GetTick() - last_lcd) >= 200u) {
            last_lcd = HAL_GetTick();
            App_UpdateLcd();
        }
    }
}

static void App_SampleOnce(void)
{
    g_sample.tick_ms   = HAL_GetTick();
    g_sample.raw_r37   = ADC_ReadR37();
    g_sample.raw_r38   = ADC_ReadR38();
    g_sample.mv_r37    = ADC_RawToMilliVolt(g_sample.raw_r37);
    g_sample.mv_r38    = ADC_RawToMilliVolt(g_sample.raw_r38);
    g_sample.freq_r39  = FREQ_GetR39();
    g_sample.freq_r40  = FREQ_GetR40();
    g_sample.keys      = KEY_ReadRaw();
    g_sample.leds      = LED_Read();
    g_sample.stream_on = g_stream_on;
    g_sample.period_ms = g_period_ms;
}

static void App_UpdateAlarmAndLed(void)
{
    uint8_t alarm = 0;
    uint8_t leds = LED_Read();

    if (g_alarm.enable) {
        if (g_sample.mv_r37 > g_alarm.v37_high_mv) alarm |= 0x01;
        if (g_sample.mv_r38 > g_alarm.v38_high_mv) alarm |= 0x02;
        if (g_sample.freq_r39 > g_alarm.f39_high_hz) alarm |= 0x04;
        if (g_sample.freq_r40 > g_alarm.f40_high_hz) alarm |= 0x08;
    }
    g_sample.alarm = alarm;

    /* LD5 作为总报警灯：有任意超限就点亮，不覆盖用户对其他灯的设置 */
    if (alarm) {
        leds |= 0x10;  /* LD5 */
    } else {
        leds &= (uint8_t)~0x10;
    }
    LED_Write(leds);
    g_sample.leds = LED_Read();
}

static void App_SendSample(void)
{
    uint8_t payload[SAMPLE_PAYLOAD_LEN];
    uint8_t frame[5 + SAMPLE_PAYLOAD_LEN];
    uint16_t n;
    Proto_PackSample(&g_sample, payload);
    n = Proto_Pack(PROTO_TYPE_SAMPLE, payload, SAMPLE_PAYLOAD_LEN, frame, sizeof(frame));
    UART_Write(frame, n);
}

static void App_SendAck(uint8_t cmd, uint8_t status)
{
    uint8_t payload[2] = { cmd, status };
    uint8_t frame[8];
    uint16_t n = Proto_Pack(PROTO_TYPE_ACK, payload, 2, frame, sizeof(frame));
    UART_Write(frame, n);
}

static void App_HandleCommand(uint8_t type, const uint8_t *payload, uint8_t len)
{
    switch (type) {
    case PROTO_TYPE_SET_LED:
        if (len != 1u) {
            App_SendAck(type, PROTO_ACK_BAD_LEN);
            break;
        }
        LED_Write(payload[0]);
        App_SendAck(type, PROTO_ACK_OK);
        break;

    case PROTO_TYPE_SET_PERIOD:
        if (len != 2u) {
            App_SendAck(type, PROTO_ACK_BAD_LEN);
            break;
        }
        {
            uint16_t p = (uint16_t)(payload[0] | ((uint16_t)payload[1] << 8));
            if (p < PERIOD_MIN_MS || p > PERIOD_MAX_MS) {
                App_SendAck(type, PROTO_ACK_BAD_VALUE);
            } else {
                g_period_ms = p;
                App_SendAck(type, PROTO_ACK_OK);
            }
        }
        break;

    case PROTO_TYPE_SET_ALARM:
        if (Proto_UnpackAlarm(payload, len, &g_alarm) != 0) {
            App_SendAck(type, PROTO_ACK_BAD_LEN);
        } else {
            App_SendAck(type, PROTO_ACK_OK);
        }
        break;

    case PROTO_TYPE_PING: {
        uint8_t pong[6];
        uint8_t frame[12];
        uint32_t t = HAL_GetTick();
        pong[0] = (uint8_t)(t);
        pong[1] = (uint8_t)(t >> 8);
        pong[2] = (uint8_t)(t >> 16);
        pong[3] = (uint8_t)(t >> 24);
        pong[4] = (uint8_t)(FW_VERSION);
        pong[5] = (uint8_t)(FW_VERSION >> 8);
        UART_Write(frame, Proto_Pack(PROTO_TYPE_PONG, pong, 6, frame, sizeof(frame)));
        break;
    }

    case PROTO_TYPE_GET_STATUS:
        App_SampleOnce();
        App_UpdateAlarmAndLed();
        App_SendSample();
        App_SendAck(type, PROTO_ACK_OK);
        break;

    default:
        App_SendAck(type, PROTO_ACK_BAD_VALUE);
        break;
    }
}

static void App_HandleKeys(void)
{
    uint8_t edge = KEY_ScanPressed();
    uint8_t leds = LED_Read();

    if (edge & 0x01) { /* B1：翻转 LD1 */
        leds ^= 0x01;
        LED_Write(leds);
    }
    if (edge & 0x02) { /* B2：采样周期减小 50 ms */
        if (g_period_ms > PERIOD_MIN_MS + 50u) {
            g_period_ms = (uint16_t)(g_period_ms - 50u);
        } else {
            g_period_ms = PERIOD_MIN_MS;
        }
    }
    if (edge & 0x04) { /* B3：采样周期增大 50 ms */
        if (g_period_ms + 50u < PERIOD_MAX_MS) {
            g_period_ms = (uint16_t)(g_period_ms + 50u);
        } else {
            g_period_ms = PERIOD_MAX_MS;
        }
    }
    if (edge & 0x08) { /* B4：开关向上位机连续发送 */
        g_stream_on ^= 1u;
    }
}

static void App_UpdateLcd(void)
{
    char line[42];

    LCD_SetTextColor(LCD_WHITE);
    snprintf(line, sizeof(line), "R37:%4umV  R38:%4umV", g_sample.mv_r37, g_sample.mv_r38);
    LCD_ShowLine(3, line);
    snprintf(line, sizeof(line), "R39:%5luHz R40:%5luHz",
             (unsigned long)g_sample.freq_r39, (unsigned long)g_sample.freq_r40);
    LCD_ShowLine(4, line);
    snprintf(line, sizeof(line), "KEY:%X LED:%02X T:%4ums",
             g_sample.keys, g_sample.leds, g_period_ms);
    LCD_ShowLine(5, line);
    snprintf(line, sizeof(line), "STREAM:%s ALARM:%02X",
             g_stream_on ? "ON " : "OFF", g_sample.alarm);
    LCD_ShowLine(6, line);
    snprintf(line, sizeof(line), "CHKERR:%lu LCD:%04X",
             (unsigned long)g_parser.checksum_errors, LCD_GetID());
    LCD_ShowLine(7, line);

    LCD_SetTextColor(g_sample.alarm ? LCD_RED : LCD_GREEN);
    LCD_ShowLine(8, g_sample.alarm ? "ALARM: threshold exceeded" : "ALARM: normal              ");
    LCD_SetTextColor(LCD_GRAY);
    LCD_ShowLine(9, "B1 LED  B2/B3 Period  B4 TX");
}

static void SystemClock_Config(void)
{
    RCC_OscInitTypeDef osc = {0};
    RCC_ClkInitTypeDef clk = {0};

    HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1);

    /* 优先使用板载 24 MHz 晶振；失败则退回内部 16 MHz HSI，保证能跑起来 */
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_ON;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM = RCC_PLLM_DIV3; /* 24/3=8 MHz */
    osc.PLL.PLLN = 20;            /* 8*20=160 MHz VCO */
    osc.PLL.PLLP = RCC_PLLP_DIV2;
    osc.PLL.PLLQ = RCC_PLLQ_DIV2;
    osc.PLL.PLLR = RCC_PLLR_DIV2; /* 80 MHz SYSCLK */
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
        osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
        osc.HSIState = RCC_HSI_ON;
        osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
        osc.PLL.PLLState = RCC_PLL_ON;
        osc.PLL.PLLSource = RCC_PLLSOURCE_HSI;
        osc.PLL.PLLM = RCC_PLLM_DIV2;
        osc.PLL.PLLN = 20;
        osc.PLL.PLLP = RCC_PLLP_DIV2;
        osc.PLL.PLLQ = RCC_PLLQ_DIV2;
        osc.PLL.PLLR = RCC_PLLR_DIV2;
        if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
            Error_Handler();
        }
    }

    clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK
                  | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV1;
    clk.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_3) != HAL_OK) {
        Error_Handler();
    }
}

void Error_Handler(void)
{
    __disable_irq();
    /* 时钟初始化失败时 GPIO 可能还没准备好，先打开端口再闪灯。 */
    Board_GPIO_Init();
    while (1) {
        /* 出错时让 LD8 快闪，方便真机排查 */
        LED_Write(0x80);
        for (volatile uint32_t i = 0; i < 200000u; i++) {}
        LED_Write(0x00);
        for (volatile uint32_t i = 0; i < 200000u; i++) {}
    }
}

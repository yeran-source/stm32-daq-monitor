#include "board_gpio.h"

static uint8_t s_led_mask = 0;
static uint8_t s_key_stable = 0;
static uint8_t s_key_last_raw = 0;
static uint32_t s_key_change_tick = 0;

void Board_GPIO_Init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    __HAL_RCC_GPIOD_CLK_ENABLE();

    /* LCD 数据口 PC0-PC15、控制线，先配成推挽输出 */
    gpio.Pin = GPIO_PIN_All;
    gpio.Mode = GPIO_MODE_OUTPUT_PP;
    gpio.Pull = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIOC, &gpio);
    HAL_GPIO_WritePin(GPIOC, GPIO_PIN_All, GPIO_PIN_SET);

    /* LCD: CS=PB9 RS=PB8 WR=PB5 ；RD=PA8 */
    gpio.Pin = GPIO_PIN_5 | GPIO_PIN_8 | GPIO_PIN_9;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIOB, &gpio);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5 | GPIO_PIN_8 | GPIO_PIN_9, GPIO_PIN_SET);

    gpio.Pin = GPIO_PIN_8;
    HAL_GPIO_Init(GPIOA, &gpio);
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_SET);

    /* LED 锁存器 LE = PD2，默认锁存（低电平） */
    gpio.Pin = LED_LATCH_PIN;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(LED_LATCH_PORT, &gpio);
    HAL_GPIO_WritePin(LED_LATCH_PORT, LED_LATCH_PIN, GPIO_PIN_RESET);

    /* 按键：B1=PB0 B2=PB1 B3=PB2 B4=PA0，板上 10k 上拉，按下为低 */
    gpio.Mode = GPIO_MODE_INPUT;
    gpio.Pull = GPIO_PULLUP;
    gpio.Pin = GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_2;
    HAL_GPIO_Init(GPIOB, &gpio);
    gpio.Pin = GPIO_PIN_0;
    HAL_GPIO_Init(GPIOA, &gpio);

    LED_Write(0x00); /* 上电全灭 */
}

void LED_Write(uint8_t mask_on)
{
    uint16_t odr;
    uint16_t high;

    s_led_mask = mask_on;

    /* LED 低电平点亮：亮的位写 0，灭的位写 1，放到 PC8-PC15 */
    high = (uint16_t)((~mask_on) & 0xFFu) << 8;

    /* PD2 拉高时锁存器透明，写入 PC8-PC15；再拉低，LED 状态被锁住。
     * 只改高 8 位，避免把 LCD 正在使用的低 8 位数据清掉。 */
    HAL_GPIO_WritePin(LED_LATCH_PORT, LED_LATCH_PIN, GPIO_PIN_SET);
    odr = (uint16_t)(GPIOC->ODR & 0x00FFu);
    GPIOC->ODR = (uint16_t)(odr | high);
    HAL_GPIO_WritePin(LED_LATCH_PORT, LED_LATCH_PIN, GPIO_PIN_RESET);
}

uint8_t LED_Read(void)
{
    return s_led_mask;
}

uint8_t KEY_ReadRaw(void)
{
    uint8_t k = 0;
    if (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_0) == GPIO_PIN_RESET) k |= 0x01; /* B1 */
    if (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_1) == GPIO_PIN_RESET) k |= 0x02; /* B2 */
    if (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_2) == GPIO_PIN_RESET) k |= 0x04; /* B3 */
    if (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_0) == GPIO_PIN_RESET) k |= 0x08; /* B4 */
    return k;
}

uint8_t KEY_ScanPressed(void)
{
    uint8_t raw = KEY_ReadRaw();
    uint8_t pressed_edge = 0;
    uint32_t now = HAL_GetTick();

    if (raw != s_key_last_raw) {
        s_key_last_raw = raw;
        s_key_change_tick = now;
        return 0;
    }
    if ((now - s_key_change_tick) < 20u) {
        return 0; /* 消抖 20 ms */
    }
    pressed_edge = (uint8_t)(raw & (uint8_t)~s_key_stable);
    s_key_stable = raw;
    return pressed_edge;
}

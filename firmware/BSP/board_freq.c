#include "board_freq.h"

/*
 * 测频方法：输入捕获 + 计数器清零。
 * 定时器时钟 80 MHz，预分频 80-1 后计数频率 1 MHz，即 1 us/格。
 * 频率 Hz = 1 000 000 / 捕获周期。
 *
 * PA15 -> TIM2_CH1 (AF1)，对应板上 R40 / J10
 * PB4  -> TIM3_CH1 (AF2)，对应板上 R39 / J9
 * 注意：PB4 复位后是 JTAG NJTRST，本工程只用 SWD，并把该脚配成定时器输入。
 */

static TIM_HandleTypeDef htim2;
static TIM_HandleTypeDef htim3;

static volatile uint32_t s_freq_r40 = 0; /* TIM2 / PA15 */
static volatile uint32_t s_freq_r39 = 0; /* TIM3 / PB4 */
static volatile uint32_t s_last_r40 = 0;
static volatile uint32_t s_last_r39 = 0;
static volatile uint8_t s_seen_r40 = 0;
static volatile uint8_t s_seen_r39 = 0;

static void TIM_IC_Common(TIM_HandleTypeDef *htim, TIM_TypeDef *inst, uint32_t period)
{
    TIM_IC_InitTypeDef ic = {0};

    htim->Instance = inst;
    htim->Init.Prescaler = 80u - 1u; /* 1 MHz */
    htim->Init.CounterMode = TIM_COUNTERMODE_UP;
    htim->Init.Period = period;
    htim->Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
    htim->Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
    if (HAL_TIM_IC_Init(htim) != HAL_OK) {
        Error_Handler();
    }

    ic.ICPolarity = TIM_INPUTCHANNELPOLARITY_RISING;
    ic.ICSelection = TIM_ICSELECTION_DIRECTTI;
    ic.ICPrescaler = TIM_ICPSC_DIV1;
    ic.ICFilter = 4;
    if (HAL_TIM_IC_ConfigChannel(htim, &ic, TIM_CHANNEL_1) != HAL_OK) {
        Error_Handler();
    }
}

void Board_FREQ_Init(void)
{
    TIM_IC_Common(&htim2, TIM2, 0xFFFFFFFFu); /* TIM2 是 32 位 */
    TIM_IC_Common(&htim3, TIM3, 0xFFFFu);     /* TIM3 是 16 位 */
    HAL_TIM_IC_Start_IT(&htim2, TIM_CHANNEL_1);
    HAL_TIM_IC_Start_IT(&htim3, TIM_CHANNEL_1);
}

void HAL_TIM_IC_MspInit(TIM_HandleTypeDef *htim)
{
    GPIO_InitTypeDef gpio = {0};

    if (htim->Instance == TIM2) {
        __HAL_RCC_TIM2_CLK_ENABLE();
        __HAL_RCC_GPIOA_CLK_ENABLE();
        gpio.Pin = GPIO_PIN_15;
        gpio.Mode = GPIO_MODE_AF_PP;
        gpio.Pull = GPIO_PULLDOWN;
        gpio.Speed = GPIO_SPEED_FREQ_HIGH;
        gpio.Alternate = GPIO_AF1_TIM2;
        HAL_GPIO_Init(GPIOA, &gpio);
        HAL_NVIC_SetPriority(TIM2_IRQn, 1, 0);
        HAL_NVIC_EnableIRQ(TIM2_IRQn);
    } else if (htim->Instance == TIM3) {
        __HAL_RCC_TIM3_CLK_ENABLE();
        __HAL_RCC_GPIOB_CLK_ENABLE();
        gpio.Pin = GPIO_PIN_4;
        gpio.Mode = GPIO_MODE_AF_PP;
        gpio.Pull = GPIO_PULLDOWN;
        gpio.Speed = GPIO_SPEED_FREQ_HIGH;
        gpio.Alternate = GPIO_AF2_TIM3;
        HAL_GPIO_Init(GPIOB, &gpio);
        HAL_NVIC_SetPriority(TIM3_IRQn, 1, 0);
        HAL_NVIC_EnableIRQ(TIM3_IRQn);
    }
}

void FREQ_OnCapture(TIM_HandleTypeDef *htim)
{
    uint32_t cap;
    uint32_t freq;
    uint8_t overflowed = 0;

    /* TIM3 是 16 位：1 MHz 计数约 65.5 ms 就会溢出。
     * 溢出后 CCR 不再代表完整周期，必须丢弃这一次测量。 */
    if (__HAL_TIM_GET_FLAG(htim, TIM_FLAG_UPDATE)) {
        overflowed = 1;
        __HAL_TIM_CLEAR_FLAG(htim, TIM_FLAG_UPDATE);
    }

    cap = HAL_TIM_ReadCapturedValue(htim, TIM_CHANNEL_1);
    __HAL_TIM_SET_COUNTER(htim, 0);

    if (overflowed) {
        return;
    }

    /* 第一次捕获只用来对齐边沿，此时计数器还没被清过，不能当周期。 */
    if (htim->Instance == TIM2) {
        if (!s_seen_r40) {
            s_seen_r40 = 1;
            return;
        }
    } else if (htim->Instance == TIM3) {
        if (!s_seen_r39) {
            s_seen_r39 = 1;
            return;
        }
    }

    if (cap < 20u) {
        return; /* 过窄脉冲当作干扰，约对应 50 kHz 以上 */
    }
    freq = 1000000u / cap;

    if (htim->Instance == TIM2) {
        s_freq_r40 = freq;
        s_last_r40 = HAL_GetTick();
    } else if (htim->Instance == TIM3) {
        s_freq_r39 = freq;
        s_last_r39 = HAL_GetTick();
    }
}

void FREQ_PollTimeout(void)
{
    uint32_t now = HAL_GetTick();
    /* 板上 555 大约 700 Hz 以上。超过 200 ms 没有新边沿，认为无信号或频率过低。 */
    if ((now - s_last_r40) > 200u) {
        s_freq_r40 = 0;
        s_seen_r40 = 0;
    }
    if ((now - s_last_r39) > 200u) {
        s_freq_r39 = 0;
        s_seen_r39 = 0;
    }
}

uint32_t FREQ_GetR39(void) { return s_freq_r39; }
uint32_t FREQ_GetR40(void) { return s_freq_r40; }

TIM_HandleTypeDef *Board_TIM2(void) { return &htim2; }
TIM_HandleTypeDef *Board_TIM3(void) { return &htim3; }

#include "board_adc.h"
#include "stm32g4xx_hal_adc_ex.h"

static ADC_HandleTypeDef hadc1;
static ADC_HandleTypeDef hadc2;

static void ADC_CommonInit(ADC_HandleTypeDef *hadc, ADC_TypeDef *inst)
{
    hadc->Instance = inst;
    hadc->Init.ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4;
    hadc->Init.Resolution = ADC_RESOLUTION_12B;
    hadc->Init.DataAlign = ADC_DATAALIGN_RIGHT;
    hadc->Init.GainCompensation = 0;
    hadc->Init.ScanConvMode = ADC_SCAN_DISABLE;
    hadc->Init.EOCSelection = ADC_EOC_SINGLE_CONV;
    hadc->Init.LowPowerAutoWait = DISABLE;
    hadc->Init.ContinuousConvMode = DISABLE;
    hadc->Init.NbrOfConversion = 1;
    hadc->Init.DiscontinuousConvMode = DISABLE;
    hadc->Init.ExternalTrigConv = ADC_SOFTWARE_START;
    hadc->Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE;
    hadc->Init.DMAContinuousRequests = DISABLE;
    hadc->Init.Overrun = ADC_OVR_DATA_OVERWRITTEN;
    hadc->Init.OversamplingMode = DISABLE;
    if (HAL_ADC_Init(hadc) != HAL_OK) {
        Error_Handler();
    }
}

void Board_ADC_Init(void)
{
    ADC_ChannelConfTypeDef ch = {0};

    ADC_CommonInit(&hadc1, ADC1);
    ADC_CommonInit(&hadc2, ADC2);

    /* 电位器源阻抗较高，采样时间取长一些更稳 */
    ch.Rank = ADC_REGULAR_RANK_1;
    ch.SamplingTime = ADC_SAMPLETIME_47CYCLES_5;
    ch.SingleDiff = ADC_SINGLE_ENDED;
    ch.OffsetNumber = ADC_OFFSET_NONE;
    ch.Offset = 0;

    ch.Channel = ADC_CHANNEL_11; /* PB12 = R38 */
    if (HAL_ADC_ConfigChannel(&hadc1, &ch) != HAL_OK) {
        Error_Handler();
    }
    ch.Channel = ADC_CHANNEL_15; /* PB15 = R37 */
    if (HAL_ADC_ConfigChannel(&hadc2, &ch) != HAL_OK) {
        Error_Handler();
    }

    if (HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_ADCEx_Calibration_Start(&hadc2, ADC_SINGLE_ENDED) != HAL_OK) {
        Error_Handler();
    }
}

void HAL_ADC_MspInit(ADC_HandleTypeDef *hadc)
{
    GPIO_InitTypeDef gpio = {0};
    RCC_PeriphCLKInitTypeDef clk = {0};

    clk.PeriphClockSelection = RCC_PERIPHCLK_ADC12;
    clk.Adc12ClockSelection = RCC_ADC12CLKSOURCE_SYSCLK;
    if (HAL_RCCEx_PeriphCLKConfig(&clk) != HAL_OK) {
        Error_Handler();
    }

    __HAL_RCC_ADC12_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();

    gpio.Mode = GPIO_MODE_ANALOG;
    gpio.Pull = GPIO_NOPULL;
    if (hadc->Instance == ADC1) {
        gpio.Pin = GPIO_PIN_12; /* PB12 */
        HAL_GPIO_Init(GPIOB, &gpio);
    } else if (hadc->Instance == ADC2) {
        gpio.Pin = GPIO_PIN_15; /* PB15 */
        HAL_GPIO_Init(GPIOB, &gpio);
    }
}

static uint16_t ADC_ReadOnce(ADC_HandleTypeDef *hadc)
{
    uint16_t v = 0;
    if (HAL_ADC_Start(hadc) != HAL_OK) {
        return 0;
    }
    if (HAL_ADC_PollForConversion(hadc, 10) == HAL_OK) {
        v = (uint16_t)HAL_ADC_GetValue(hadc);
    }
    HAL_ADC_Stop(hadc);
    return v;
}

static uint16_t ADC_ReadAvg(ADC_HandleTypeDef *hadc)
{
    uint32_t sum = 0;
    for (int i = 0; i < 8; i++) {
        sum += ADC_ReadOnce(hadc);
    }
    return (uint16_t)(sum / 8u);
}

uint16_t ADC_ReadR37(void)
{
    return ADC_ReadAvg(&hadc2);
}

uint16_t ADC_ReadR38(void)
{
    return ADC_ReadAvg(&hadc1);
}

uint16_t ADC_RawToMilliVolt(uint16_t raw)
{
    /* 12 位，参考电压按 3.3 V。竞赛例程常用 /4096，这里用 4095 更接近满量程。 */
    return (uint16_t)((uint32_t)raw * 3300u / 4095u);
}

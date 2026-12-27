#include "main.h"
#include "stm32g4xx_it.h"
#include "board_uart.h"
#include "board_freq.h"

void NMI_Handler(void) {}
void HardFault_Handler(void) { while (1) {} }
void MemManage_Handler(void) { while (1) {} }
void BusFault_Handler(void) { while (1) {} }
void UsageFault_Handler(void) { while (1) {} }
void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}

void SysTick_Handler(void)
{
    HAL_IncTick();
}

void USART1_IRQHandler(void)
{
    HAL_UART_IRQHandler(Board_UART_Handle());
}

void TIM2_IRQHandler(void)
{
    HAL_TIM_IRQHandler(Board_TIM2());
}

void TIM3_IRQHandler(void)
{
    HAL_TIM_IRQHandler(Board_TIM3());
}

void HAL_TIM_IC_CaptureCallback(TIM_HandleTypeDef *htim)
{
    FREQ_OnCapture(htim);
}

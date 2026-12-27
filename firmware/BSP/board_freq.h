#ifndef BOARD_FREQ_H
#define BOARD_FREQ_H

#include "main.h"
#include <stdint.h>

void Board_FREQ_Init(void);
void FREQ_OnCapture(TIM_HandleTypeDef *htim);
void FREQ_PollTimeout(void);
uint32_t FREQ_GetR39(void); /* PB4 / TIM3_CH1，电位器 R39 */
uint32_t FREQ_GetR40(void); /* PA15 / TIM2_CH1，电位器 R40 */
TIM_HandleTypeDef *Board_TIM2(void);
TIM_HandleTypeDef *Board_TIM3(void);

#endif

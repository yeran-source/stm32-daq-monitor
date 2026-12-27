#ifndef BOARD_ADC_H
#define BOARD_ADC_H

#include "main.h"
#include <stdint.h>

void Board_ADC_Init(void);
uint16_t ADC_ReadR37(void); /* PB15 / ADC2_IN15，电位器 R37 */
uint16_t ADC_ReadR38(void); /* PB12 / ADC1_IN11，电位器 R38 */
uint16_t ADC_RawToMilliVolt(uint16_t raw);

#endif

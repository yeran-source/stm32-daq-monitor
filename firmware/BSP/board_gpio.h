#ifndef BOARD_GPIO_H
#define BOARD_GPIO_H

#include "main.h"
#include <stdint.h>

/* CT117E-M4 引脚（原理图 SCH_CT117E_M4_V1.1 / V1.2 已核对） */
#define LED_LATCH_PORT   GPIOD
#define LED_LATCH_PIN    GPIO_PIN_2

void Board_GPIO_Init(void);
void LED_Write(uint8_t mask_on);     /* bit0=LD1 ... bit7=LD8，1=亮 */
uint8_t LED_Read(void);
uint8_t KEY_ReadRaw(void);           /* bit0=B1 ... bit3=B4，1=按下 */
uint8_t KEY_ScanPressed(void);       /* 返回本轮新按下的边沿，已消抖 */

#endif

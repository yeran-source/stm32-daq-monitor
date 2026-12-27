#ifndef BOARD_UART_H
#define BOARD_UART_H

#include "main.h"
#include <stdint.h>

void Board_UART_Init(void);
void UART_Write(const uint8_t *data, uint16_t len);
int  UART_ReadByte(uint8_t *out); /* 有数据返回 1 */
UART_HandleTypeDef *Board_UART_Handle(void);

#endif

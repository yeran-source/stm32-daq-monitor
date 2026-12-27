#ifndef LCD_H
#define LCD_H

#include "main.h"
#include <stdint.h>

#define LCD_WHITE   0xFFFF
#define LCD_BLACK   0x0000
#define LCD_RED     0xF800
#define LCD_GREEN   0x07E0
#define LCD_BLUE    0x001F
#define LCD_YELLOW  0xFFE0
#define LCD_CYAN    0x07FF
#define LCD_GRAY    0x8410

void LCD_Init(void);
void LCD_Clear(uint16_t color);
void LCD_SetTextColor(uint16_t color);
void LCD_SetBackColor(uint16_t color);
void LCD_ShowString(uint16_t x, uint16_t y, const char *s);
void LCD_ShowLine(uint8_t line, const char *s); /* line 0..9，每行 24 像素高 */
uint16_t LCD_GetID(void);

#endif

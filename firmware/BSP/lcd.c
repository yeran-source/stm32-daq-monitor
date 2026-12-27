/*
 * CT117E-M4 2.4 寸并口 LCD 简易驱动
 * 数据线 D0-D15 = PC0-PC15
 * CS=PB9  RS=PB8  WR=PB5  RD=PA8
 * 兼容 ILI9325 / ILI9328；若读到 ID=0x8230 则走 UC8230 初始化。
 * 本驱动为教学用精简实现，真机花屏时可对照赛点包官方 lcd.c。
 */
#include "lcd.h"
#include "font8x16.h"

static uint16_t s_text = LCD_WHITE;
static uint16_t s_back = LCD_BLACK;
static uint16_t s_id = 0;

static void LCD_Delay(volatile uint32_t n)
{
    while (n--) {
        __NOP();
    }
}

static void LCD_BusOut(void)
{
    GPIO_InitTypeDef gpio = {0};
    gpio.Pin = GPIO_PIN_All;
    gpio.Mode = GPIO_MODE_OUTPUT_PP;
    gpio.Pull = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIOC, &gpio);
}

static void LCD_BusIn(void)
{
    GPIO_InitTypeDef gpio = {0};
    gpio.Pin = GPIO_PIN_All;
    gpio.Mode = GPIO_MODE_INPUT;
    gpio.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOC, &gpio);
}

static void LCD_WriteBus(uint16_t v)
{
    GPIOC->ODR = v;
}

static uint16_t LCD_ReadBus(void)
{
    return (uint16_t)GPIOC->IDR;
}

static void LCD_WriteCmd(uint16_t cmd)
{
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_RESET); /* CS */
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_RESET); /* RS=0 命令 */
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_SET);   /* RD=1 */
    LCD_WriteBus(cmd);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5, GPIO_PIN_RESET); /* WR 下降 */
    LCD_Delay(8);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5, GPIO_PIN_SET);   /* WR 上升沿锁存 */
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_SET);
}

static void LCD_WriteData(uint16_t data)
{
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_SET);   /* RS=1 数据 */
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_SET);
    LCD_WriteBus(data);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5, GPIO_PIN_RESET);
    LCD_Delay(8);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_SET);
}

static uint16_t LCD_ReadData(void)
{
    uint16_t v;
    LCD_BusIn();
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_RESET); /* RD 低有效 */
    LCD_Delay(20);
    v = LCD_ReadBus();
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_SET);
    LCD_BusOut();
    return v;
}

static void LCD_WriteReg(uint16_t reg, uint16_t val)
{
    LCD_WriteCmd(reg);
    LCD_WriteData(val);
}

static uint16_t LCD_ReadReg(uint16_t reg)
{
    LCD_WriteCmd(reg);
    return LCD_ReadData();
}

static void LCD_Init932x(void)
{
    LCD_WriteReg(0xE3, 0x3008);
    LCD_WriteReg(0xE7, 0x0012);
    LCD_WriteReg(0xEF, 0x1231);
    LCD_WriteReg(0x01, 0x0000);
    LCD_WriteReg(0x02, 0x0700);
    LCD_WriteReg(0x03, 0x1030);
    LCD_WriteReg(0x04, 0x0000);
    LCD_WriteReg(0x08, 0x0207);
    LCD_WriteReg(0x09, 0x0000);
    LCD_WriteReg(0x0A, 0x0000);
    LCD_WriteReg(0x0C, 0x0000);
    LCD_WriteReg(0x0D, 0x0000);
    LCD_WriteReg(0x0F, 0x0000);
    LCD_WriteReg(0x10, 0x0000);
    LCD_WriteReg(0x11, 0x0007);
    LCD_WriteReg(0x12, 0x0000);
    LCD_WriteReg(0x13, 0x0000);
    HAL_Delay(200);
    LCD_WriteReg(0x10, 0x1690);
    LCD_WriteReg(0x11, 0x0227);
    HAL_Delay(50);
    LCD_WriteReg(0x12, 0x001D);
    HAL_Delay(50);
    LCD_WriteReg(0x13, 0x0800);
    LCD_WriteReg(0x29, 0x0014);
    LCD_WriteReg(0x2B, 0x000B);
    HAL_Delay(50);
    LCD_WriteReg(0x20, 0x0000);
    LCD_WriteReg(0x21, 0x0000);
    LCD_WriteReg(0x30, 0x0007);
    LCD_WriteReg(0x31, 0x0707);
    LCD_WriteReg(0x32, 0x0006);
    LCD_WriteReg(0x35, 0x0704);
    LCD_WriteReg(0x36, 0x1F04);
    LCD_WriteReg(0x37, 0x0004);
    LCD_WriteReg(0x38, 0x0000);
    LCD_WriteReg(0x39, 0x0706);
    LCD_WriteReg(0x3C, 0x0701);
    LCD_WriteReg(0x3D, 0x000F);
    LCD_WriteReg(0x50, 0x0000);
    LCD_WriteReg(0x51, 0x00EF);
    LCD_WriteReg(0x52, 0x0000);
    LCD_WriteReg(0x53, 0x013F);
    LCD_WriteReg(0x60, 0x2700);
    LCD_WriteReg(0x61, 0x0001);
    LCD_WriteReg(0x6A, 0x0000);
    LCD_WriteReg(0x80, 0x0000);
    LCD_WriteReg(0x81, 0x0000);
    LCD_WriteReg(0x82, 0x0000);
    LCD_WriteReg(0x83, 0x0000);
    LCD_WriteReg(0x84, 0x0000);
    LCD_WriteReg(0x85, 0x0000);
    LCD_WriteReg(0x90, 0x0010);
    LCD_WriteReg(0x92, 0x0000);
    LCD_WriteReg(0x93, 0x0003);
    LCD_WriteReg(0x95, 0x0110);
    LCD_WriteReg(0x97, 0x0000);
    LCD_WriteReg(0x98, 0x0000);
    LCD_WriteReg(0x03, 0x1018);
    LCD_WriteReg(0x07, 0x0173);
}

static void LCD_Init8230(void)
{
    LCD_WriteReg(0x0000, 0x0001);
    HAL_Delay(50);
    LCD_WriteReg(0x0001, 0x0000);
    LCD_WriteReg(0x0010, 0x1790);
    LCD_WriteReg(0x0060, 0x2700);
    LCD_WriteReg(0x0061, 0x0001);
    LCD_WriteReg(0x0046, 0x0002);
    LCD_WriteReg(0x0013, 0x8010);
    LCD_WriteReg(0x0012, 0x80FE);
    LCD_WriteReg(0x0002, 0x0500);
    LCD_WriteReg(0x0003, 0x1030);
    LCD_WriteReg(0x0030, 0x0303);
    LCD_WriteReg(0x0031, 0x0303);
    LCD_WriteReg(0x0032, 0x0303);
    LCD_WriteReg(0x0033, 0x0300);
    LCD_WriteReg(0x0034, 0x0003);
    LCD_WriteReg(0x0035, 0x0303);
    LCD_WriteReg(0x0036, 0x0014);
    LCD_WriteReg(0x0037, 0x0303);
    LCD_WriteReg(0x0038, 0x0303);
    LCD_WriteReg(0x0039, 0x0303);
    LCD_WriteReg(0x003A, 0x0300);
    LCD_WriteReg(0x003B, 0x0003);
    LCD_WriteReg(0x003C, 0x0303);
    LCD_WriteReg(0x003D, 0x1400);
    LCD_WriteReg(0x0092, 0x0200);
    LCD_WriteReg(0x0093, 0x0303);
    LCD_WriteReg(0x0090, 0x080D);
    LCD_WriteReg(0x0003, 0x1018);
    LCD_WriteReg(0x0007, 0x0173);
}

static void LCD_SetCursor(uint16_t x, uint16_t y)
{
    /* 与竞赛官方驱动相同：R32/R33 为 GRAM 地址，配合 0x1018 扫描方向 */
    LCD_WriteReg(0x20, x);
    LCD_WriteReg(0x21, y);
}

static void LCD_WriteRAM_Prepare(void)
{
    LCD_WriteCmd(0x22);
}

void LCD_Init(void)
{
    LCD_BusOut();
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_5 | GPIO_PIN_8 | GPIO_PIN_9, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_8, GPIO_PIN_SET);
    HAL_Delay(50);

    s_id = LCD_ReadReg(0x00);
    if (s_id == 0x8230u) {
        LCD_Init8230();
    } else {
        LCD_Init932x();
    }
    LCD_Clear(LCD_BLACK);
}

uint16_t LCD_GetID(void)
{
    return s_id;
}

void LCD_SetTextColor(uint16_t color) { s_text = color; }
void LCD_SetBackColor(uint16_t color) { s_back = color; }

void LCD_Clear(uint16_t color)
{
    uint32_t i;
    LCD_SetCursor(0, 0);
    LCD_WriteRAM_Prepare();
    for (i = 0; i < 240u * 320u; i++) {
        LCD_WriteData(color);
    }
}

static void LCD_DrawChar(uint16_t x, uint16_t y, char c)
{
    const uint8_t *glyph;
    uint8_t row, col;
    if (c < 32 || c > 126) {
        c = '?';
    }
    glyph = Font8x16[c - 32];
    /* 扫描方向与官方驱动一致：0x1018，GRAM 沿垂直方向自动加一。
     * 每个字形行只设一次光标，再连续写 8 个像素，避免逐点设坐标。 */
    for (row = 0; row < 16; row++) {
        uint8_t bits = glyph[row];
        LCD_SetCursor((uint16_t)(x + row), (uint16_t)(319u - y));
        LCD_WriteRAM_Prepare();
        for (col = 0; col < 8; col++) {
            uint16_t color = (bits & (0x80u >> col)) ? s_text : s_back;
            LCD_WriteData(color);
        }
    }
}

void LCD_ShowString(uint16_t x, uint16_t y, const char *s)
{
    while (*s) {
        LCD_DrawChar(x, y, *s++);
        y = (uint16_t)(y + 8u);
        if (y > 312u) {
            break;
        }
    }
}

void LCD_ShowLine(uint8_t line, const char *s)
{
    char buf[41];
    uint8_t i = 0;
    if (line > 9u) {
        return;
    }
    while (s[i] && i < 40u) {
        buf[i] = s[i];
        i++;
    }
    while (i < 40u) {
        buf[i++] = ' ';
    }
    buf[40] = 0;
    LCD_ShowString((uint16_t)(line * 24u + 4u), 0, buf);
}

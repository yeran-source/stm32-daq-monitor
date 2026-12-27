# 用 Keil MDK 打开本固件

蓝桥杯赛场使用 Keil。本仓库同时提供：

1. **Makefile + GCC**：适合自学和在本机验证能否编译。
2. **Keil 工程** `stm32_daq.uvprojx`：按官方例程的目录习惯整理，器件为 `STM32G431RBTx`。

## 方法 A：直接打开本仓库 Keil 工程

1. 安装 Keil MDK 5，并用 Pack Installer 安装 `Keil.STM32G4xx_DFP`。
2. 打开 `firmware/MDK-ARM/stm32_daq.uvprojx`。
3. 确认 Options → Target 中器件是 STM32G431RBTx。
4. Options → C/C++：
   - Define：`USE_HAL_DRIVER,STM32G431xx,HSE_VALUE=24000000`
   - Include Path 需包含：
     - `../Core/Inc`
     - `../BSP`
     - `../Drivers/STM32G4xx_HAL_Driver/Inc`
     - `../Drivers/CMSIS/Device/ST/STM32G4xx/Include`
     - `../Drivers/CMSIS/Include`
5. Options → Debug：选 **CMSIS-DAP Debugger**。开发板用 USB 线连接 **CN2**。
6. Options → Utilities：同样选 CMSIS-DAP，勾选下载后复位。
7. 编译（F7），下载（F8）。

如果工程提示找不到启动文件，把 `MDK-ARM/startup_stm32g431xx.s` 加进工程即可（这是 ARMCC 版本；GCC 用的是 `Startup/` 下的 GNU 版本，不要混用）。

## 方法 B：用 STM32CubeMX 重新生成 Keil 工程（更贴近比赛流程）

1. CubeMX 选择 MCU：`STM32G431RBTx`。
2. RCC：HSE 选 Crystal/Ceramic Resonator（板载 24 MHz）。
3. SYS：Debug 选 Serial Wire。
4. 时钟：HSE → PLL，SYSCLK = 80 MHz（PLLM=3，PLLN=20，PLLR=2）。
5. 引脚按 README 中的引脚表配置：
   - USART1：PA9 / PA10，115200
   - ADC1_IN11：PB12；ADC2_IN15：PB15
   - TIM2_CH1：PA15；TIM3_CH1：PB4，输入捕获
   - LED：PC8–PC15、PD2 输出
   - KEY：PB0、PB1、PB2、PA0 输入上拉
   - LCD：PC0–PC15、PB9、PB8、PB5、PA8
6. Project Manager：Toolchain 选 MDK-ARM，生成代码。
7. 把本仓库 `BSP/` 下的 `.c/.h` 加进工程，并在 `main.c` 中调用本项目的初始化与主循环逻辑。
8. 把赛点包里的官方 `lcd.c` 也可以替换本项目的精简 LCD 驱动（引脚一致）。

## 下载注意

- 使用板载 DAPLink 时，跳线 **J7/J8（V1.2 手册编号）或对应 SWD 跳线** 保持短接。
- 串口通信走同一根 USB 线，但下载和串口是两件事：Keil 下载用 CMSIS-DAP，上位机打开虚拟 COM 口。
- 测频前确认 **J9、J10** 已短接；测电压前确认 **J11、J12** 接到电位器一侧。

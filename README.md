# 基于 STM32G431 的数据采集与上位机监控系统

这是一个面向初学者的完整小项目，适合电子信息专业大二同学作为课程设计 / 简历项目，也覆盖蓝桥杯嵌入式常见模块：GPIO、ADC、定时器输入捕获、串口、LCD、按键和 LED。

系统分成两半：

- **下位机** `firmware/`：在国信长天 CT117E-M4（STM32G431RBT6）上周期采集两路电位器电压、两路 555 频率，读取按键，驱动 LED 和 LCD，并通过串口把数据发给电脑。
- **上位机** `host/`：用 Python 显示实时曲线、下发命令、记录 CSV。没有开发板时可以打开**模拟器模式**演示。

建议先看第 8 节“代码怎么读”，再按 [docs/learning_guide.md](docs/learning_guide.md) 逐模块学习。协议细节见 [docs/protocol.md](docs/protocol.md)。简历写法见 [docs/resume.md](docs/resume.md)。真机验收按 [docs/board_checklist.md](docs/board_checklist.md)，面试问答见 [docs/interview_qa.md](docs/interview_qa.md)。

---

## 1. 项目能做什么

1. 采集板载电位器 **R37、R38** 的电压（0～3.3 V）。
2. 测量板载 555 信号源 **R39、R40** 的频率。
3. 读取 4 个按键，控制 8 个 LED。
4. 在 LCD 上显示当前电压、频率、周期和报警状态。
5. 通过 USART1 把采样结果打成带校验的数据帧发给电脑。
6. 电脑可以设置 LED、采样周期、报警阈值，并把数据存成 CSV。
7. 上位机还能暂停曲线、查看窗口统计、记录报警开始/解除、回放 CSV，以及把曲线导出成 PNG。

按键本地功能：

| 按键 | 作用 |
| --- | --- |
| B1 | 翻转 LD1 |
| B2 | 采样周期减 50 ms |
| B3 | 采样周期加 50 ms |
| B4 | 打开/关闭向上位机连续发送 |

---

## 2. 硬件与接线

开发板：**国信长天（GXCT / 四梯）CT117E-M4**，MCU 为 **STM32G431RBT6**。  
电脑只需要一根 USB 线接到板子的 **CN2**（下载口）。板载 DAPLink 会同时提供：

- CMSIS-DAP 下载 / 调试
- USB 虚拟串口（USART1）

本项目**全部使用板载资源，不需要额外杜邦线**。但下面这些跳线必须接到正确位置：

| 跳线 | 作用 | 本项目要求 |
| --- | --- | --- |
| J9 | R39 的 555 输出 → PB4 | 短接 |
| J10 | R40 的 555 输出 → PA15 | 短接 |
| J11 | R37 电位器 → PB15 | V1.1：短接；V1.2：1-2 接通（电位器），不要接到 SPI Flash |
| J12 | R38 电位器 → PB12 | V1.1：短接；V1.2：1-2 接通 |
| SWD / NRST 相关跳线 | DAPLink 连接主控 | 保持出厂短接 |

如何区分硬件版本：看调试芯片丝印。`STM32F103C8T6` 多为 V1.1，`GD32F350C8T6` 多为 V1.2。

### 引脚表（已对照官方原理图）

| 功能 | MCU 引脚 | 外设 | 说明 |
| --- | --- | --- | --- |
| 串口 TX / RX | PA9 / PA10 | USART1 | 接到 DAPLink，电脑上出现 COM 口 |
| R38 电压 | PB12 | ADC1_IN11 | 跳线 J12 |
| R37 电压 | PB15 | ADC2_IN15 | 跳线 J11 |
| R39 频率 | PB4 | TIM3_CH1 | 跳线 J9；PB4 复位后是 JTAG 脚，本工程只用 SWD |
| R40 频率 | PA15 | TIM2_CH1 | 跳线 J10 |
| 按键 B1～B4 | PB0、PB1、PB2、PA0 | GPIO 输入 | 按下为低电平 |
| LED LD1～LD8 | PC8～PC15 | 经 74HC573 锁存 | **低电平点亮** |
| LED 锁存 LE | PD2 | GPIO 输出 | 先写 PC8–15，再给 PD2 一个高脉冲后拉低 |
| LCD 数据 | PC0～PC15 | 8080 并口 | 与 LED 共用 PC8–15，靠锁存器隔离 |
| LCD CS / RS / WR / RD | PB9 / PB8 / PB5 / PA8 | GPIO | 软件模拟 8080 时序 |

电压换算：`mV = raw * 3300 / 4095`。  
频率测量：定时器 1 MHz 计数，测相邻上升沿间隔，`Hz = 1000000 / 周期计数`。

### 核对过的资料来源

1. 官方资料包 [4T-tech/CT117E_M4_Data](https://github.com/4T-tech/CT117E_M4_Data) 中的：
   - `SCH_CT117E_M4_V1.1.pdf`
   - `SCH_CT117E_M4_V1.2.pdf`
   - `CT117E_M4_UM.pdf` 用户手册
   - 官方 HAL 例程 `HAL_06_LCD`、`HAL_07_ADC`、`HAL_11_TIM_FRQ`
2. STM32G431 数据手册：PB12=`ADC1_IN11`，PB15=`ADC2_IN15`，PA15=`TIM2_CH1`，PB4=`TIM3_CH1`，PA9/PA10=`USART1`。
3. 公开竞赛模板 [rsecss/lq-embedded-solutions](https://github.com/rsecss/lq-embedded-solutions) 的 `Template.ioc`，引脚与官方资料一致。

### 尚未在真机上验证的部分

本仓库在编写环境中**没有实物开发板**，因此下面这些必须由你在板子上确认：

- LCD 实际控制器可能是 ILI9325、ILI9328 或 UC8230。固件会读 ID，932x 和 8230 都写了初始化，但 8230 的精简驱动可能仍需对照赛点包官方 `lcd.c`。
- 不同批次屏幕的扫描方向若导致文字颠倒，只需改 `lcd.c` 里的坐标变换。
- 555 实际频率范围以你拧电位器时上位机显示为准；资料常见写法是大约 700 Hz～14 kHz。
- V1.1 / V1.2 的 UART、SWD 跳线编号不同，请以你手里那一版原理图为准。本项目用的信号网（PA9/PA10、SWD）两版一致。
- Keil 工程文件已按官方例程结构生成，但编写环境没有 Keil，需要你在 Windows 上打开确认能否编译下载。

---

## 3. 编译并下载固件

### 3.0 直接下载预编译固件（不用先装编译器）

仓库里已经放好编译结果，方便以后在板子上试用：

- `firmware/prebuilt/stm32_daq.hex`
- `firmware/prebuilt/stm32_daq.bin`
- `firmware/prebuilt/stm32_daq.elf`
- 编译来源和体积见 `firmware/prebuilt/BUILD.txt`

这些文件**还没有在 CT117E-M4 实物上验证**。

用 Keil 下载 hex：

1. USB 线接开发板 **CN2**。
2. 打开 Keil，菜单 **Flash → Download** 之前，先进入 Options → Utilities，调试器选 **CMSIS-DAP**。
3. 若只想下载现成 hex、不重新编译：可用 STM32CubeProgrammer 打开 `firmware/prebuilt/stm32_daq.hex`，接口选 SWD，然后 Download。
4. Keil 工程本身默认下载的是它自己编译出的程序。要用预编译 hex，优先用 STM32CubeProgrammer；或者先按 3.2 节用 Keil 重新编译再下载。

用 STM32CubeProgrammer 下载：

1. 安装 STM32CubeProgrammer。
2. 连接方式选 **SWD**，端口选板载调试器。
3. 打开 `firmware/prebuilt/stm32_daq.hex` 或 `stm32_daq.bin`。如果用 bin，起始地址填 `0x08000000`。
4. 点击 Download。

### 3.1 Makefile（GCC）

安装 [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) 后：

```bash
cd firmware
make
```

成功后会生成：

- `firmware/build/stm32_daq.elf`
- `firmware/build/stm32_daq.hex`
- `firmware/build/stm32_daq.bin`

下载可用 Keil、STM32CubeProgrammer，或在已安装 OpenOCD 时：

```bash
make flash
```

### 3.2 Keil MDK（比赛常用）

详见 [firmware/MDK-ARM/README_KEIL.md](firmware/MDK-ARM/README_KEIL.md)。

简要步骤：打开 `firmware/MDK-ARM/stm32_daq.uvprojx` → 调试器选 CMSIS-DAP → F7 编译 → F8 下载。

---

## 4. 运行上位机

需要 Python 3.10+。Windows 上如果还没装 Python，先到 [python.org](https://www.python.org/downloads/) 安装，并勾选 **Add python.exe to PATH**。

**最省事的办法：双击脚本。**

| 脚本 | 作用 |
| --- | --- |
| `host/run_simulator.bat` | 自动创建虚拟环境、安装依赖，并直接进入模拟器模式 |
| `host/run_host.bat` | 同样自动准备环境，但启动后需要自己选 COM 口连接开发板 |

第一次运行会下载 PySide6 等依赖，需要能访问网络，可能要等一两分钟。窗口如果一闪而过，看脚本最后有没有报错；脚本在失败时会 `pause` 停住。

也可以手动运行：

```bat
cd host
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

没有开发板时：

```bat
python run.py --simulator
```

或启动后勾选“模拟器模式（无开发板）”，再点连接。

连接真机时：

1. USB 线接 CN2，确认设备管理器出现 COM 口。
2. 上位机选该端口，波特率 **115200**。
3. 点连接。拧 R37/R38/R39/R40，曲线应跟着变化。

CSV 记录：点“开始记录”，选保存路径。

曲线上方可以暂停/继续曲线、导出 PNG、重置统计。暂停时串口不断开，当前值仍会更新。右侧可以看当前窗口的最小/最大/平均，报警开始或解除时会留下带时间的记录。没有开发板时，也可以打开以前保存的 CSV 回放。

仓库自带一份示例：`host/samples/replay_demo.csv`。它由模拟器按上位机相同的列生成，中间有一段报警开始、随后解除。用法：

1. 启动上位机，不必连接开发板。
2. 在右侧“CSV 回放”里点 **打开 CSV**，选择 `host/samples/replay_demo.csv`。
3. 点 **播放**。需要的话可改速度。曲线横轴使用记录时间，速度只影响播放快慢。

---

## 5. 协议摘要

帧格式：

```
AA 55 | LEN | TYPE | PAYLOAD | CHK
```

`CHK` 是 `LEN`、`TYPE` 和载荷的异或。默认 115200 8N1。

| TYPE | 方向 | 含义 |
| --- | --- | --- |
| 0x01 | MCU→PC | 采样数据 |
| 0x02 | MCU→PC | 命令应答 |
| 0x03 | MCU→PC | PING 回应 |
| 0x10 | PC→MCU | 设置 LED |
| 0x11 | PC→MCU | 设置采样周期 |
| 0x12 | PC→MCU | 设置报警阈值 |
| 0x13 | PC→MCU | PING |
| 0x14 | PC→MCU | 立即读取状态 |

完整字段见 [docs/protocol.md](docs/protocol.md)。

---

## 6. 上位机截图（模拟器模式）

下面截图在无开发板、模拟器模式下实际运行得到。

![模拟器实时曲线](docs/screenshots/host_simulator_live.png)

![下发命令并触发报警显示](docs/screenshots/host_simulator_alarm_commands.png)

![原始报文与校验计数](docs/screenshots/host_simulator_raw_and_checksum.png)

![暂停曲线并查看统计](docs/screenshots/host_simulator_pause_stats.png)

![报警事件记录](docs/screenshots/host_simulator_alarm_log.png)

![CSV 回放](docs/screenshots/host_simulator_csv_replay.png)

![导出的曲线 PNG](docs/screenshots/host_plots_export.png)

---

## 7. 测试

```bash
cd host
pytest
```

测试覆盖：校验计算、组帧/拆帧、采样载荷往返、粘包/噪声、错误校验计数、模拟器命令应答、窗口统计、报警日志、CSV 回放解析。

---

## 8. 代码怎么读（方便自学和面试）

建议按这个顺序看，不要一上来就扎进 HAL 源码。

### 下位机

| 文件 | 你要看懂的事 |
| --- | --- |
| `firmware/Core/Src/main.c` | 主循环：收命令、采样、报警、刷新 LCD |
| `firmware/BSP/board_gpio.c` | LED 为什么要操作 PD2；按键为什么是低电平有效 |
| `firmware/BSP/board_adc.c` | 为什么 R37 用 ADC2、R38 用 ADC1 |
| `firmware/BSP/board_freq.c` | 输入捕获测周期，再用 1e6/周期得到频率 |
| `firmware/BSP/protocol.c` | 如何把结构体变成字节流 |
| `firmware/BSP/lcd.c` | 8080 并口时序：CS、RS、WR |
| `firmware/Core/Src/stm32g4xx_it.c` | 中断里只做“收字节 / 记捕获值”，业务放在主循环 |

面试时可以这样讲：

1. **为什么 LED 不直接接 GPIO？** 因为 PC8–PC15 同时是 LCD 数据线，必须用 573 锁存，否则刷屏时灯会乱闪。
2. **为什么要帧头和校验？** 串口是字节流，没有天然的“包”边界；帧头用来同步，校验用来发现传输出错。
3. **测频为什么用输入捕获而不是数脉冲？** 板上频率大约几百到十几 kHz，测周期再取倒数，实现简单，也是蓝桥杯常考写法。
4. **主循环和中断怎么分工？** 串口接收、捕获中断只把数据放进缓冲区/变量；解析、控制、显示放在主循环，避免在中断里做 LCD 这种慢操作。

### 上位机

| 文件 | 你要看懂的事 |
| --- | --- |
| `host/daq_monitor/protocol.py` | 与 C 语言同一套协议，便于对照 |
| `host/daq_monitor/simulator.py` | 没有板子时，用假设备产生同样格式的帧 |
| `host/daq_monitor/main_window.py` | 界面、曲线、暂停、统计、报警日志、CSV 回放、命令按钮 |
| `host/daq_monitor/analysis.py` | 统计、报警事件和 CSV 解析，不依赖界面，方便单测 |
| `host/tests/test_protocol.py` | 先保证协议正确，再谈界面 |

---

## 9. 目录结构

```
firmware/          STM32 HAL 固件、Makefile、Keil 工程
firmware/prebuilt/ 预编译 hex/bin/elf，尚未真机验证
host/              Python 上位机与 pytest
host/samples/      可供回放的示例 CSV
docs/protocol.md        串口协议
docs/learning_guide.md  初学者学习指南（含自测题）
docs/board_checklist.md 真机测试清单
docs/interview_qa.md    面试问答
docs/resume.md          简历项目描述
docs/screenshots/       上位机模拟器截图
host/run_simulator.bat  Windows 下双击启动模拟器
host/run_host.bat       Windows 下双击启动上位机
README.md               本说明
```

---

## 10. 常见问题

**上位机没有曲线**  
先看是否连上；真机请确认波特率 115200，且固件已下载。模拟器模式不需要选 COM 口。

**电压一直是 0**  
检查 J11/J12 是否接到电位器。V1.2 板子的 J11/J12 是三针跳线，接错会跑到 SPI Flash。

**频率一直是 0**  
检查 J9/J10；并确认没有把 PB4 仍留在 JTAG 功能上。本工程已按 SWD 配置。

**LCD 花屏或全白**  
先看供电和屏幕是否插紧。若 ID 读数异常，把赛点包官方 `lcd.c/.h` 替换进来，引脚定义相同。

**频率突然变成一个很大的假值，或长时间停在旧值**  
先确认 J9/J10 已短接。固件在 200 ms 内收不到新边沿时会把频率清零；TIM3 若发生计数溢出，会丢弃那一次测量。这两处逻辑在 `firmware/BSP/board_freq.c`。

**LED 乱闪**  
更新 LED 时必须拉 PD2 锁存，并且不要在 LCD 写总线的中途改灯。本固件的 `LED_Write()` 已经按这个顺序写。

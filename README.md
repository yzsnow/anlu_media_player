# 安路 EG4S20 智能多媒体信息展示终端系统

基于 **安路 EG4S20BG256（HX4S20C 开发板）** 与 `APUG092_HDMI1.4b_Transmitter` 例程重构的纯 FPGA 多媒体信息发布终端。系统不使用外挂 MCU，单芯片内集成 FAT32 文件系统解析、任意分辨率 BMP 硬件缩放、SDRAM 6 帧槽预取、双路独立 HDMI 输出、1024 点硬件 FFT 频谱、应急报警抢占、掉电设置记忆与自动息屏。

> 📖 配套文档：**[写卡工具图文使用教程](doc/convert/README.md)** ｜ [仿真验证说明](src/sim/README.md)

---

## 核心特性

- **双路独立 HDMI 输出**
  - **主屏（HDMI_B）**：`1280×800 @ 59.9 Hz`（16:10，内部 `640×400 @ 18.75 MHz` 合成，经 `video_scale2x` `2×2` 无损放大至 `75 MHz` 像素输出，1920×1200 等 16:10 显示器全屏无黑边），附带 **48 kHz HDMI 音频**（并行 24-bit PCM 跨域直通）。
  - **第二屏运维终端（HDMI1 / J7，可选）**：独立 `term_pll`（50 / 250 MHz）输出 `1024×600 @ 60 Hz` DVI 字符终端，每 1 ms 同步一次主系统状态，提供 3 个实时状态面板、15 行彩色滚动事件日志，并支持 **4×4 矩阵键盘命令行** 反向控制主屏。
- **任意分辨率 BMP + 6 帧槽零等待切换**
  - 支持最多 **16 张** 任意分辨率（宽高 `16~4096`，24/32-bit 非压缩，自下而上/自上而下均可）BMP，加载时由 `bmp_fit_scaler` 等比缩放（最近邻，0 DSP）并居中补黑边。
  - SDRAM 开辟 **6 个帧槽** 围绕当前图预取，命中即切；内置 **8 种转场特效**（淡入淡出、横/纵擦除、圆形展开、百叶窗、马赛克、随机溶解、黑场过渡）+ 轮换模式。
  - 支持 TF 卡分类目录（`IMG/`、`MUSIC/`、`SUB/`）与播放列表 `PLAY.CFG`（自定义顺序与单张停留秒数），同时兼容旧版根目录平铺布局。
- **画质调节、OSD 字幕与 1024 点硬件 FFT 频谱**
  - **SW3 参数菜单**：4 种画面预设（正常 / 日间 / 夜间 / 护眼）+ 亮度、对比度、色温、伽马、音量、休眠时间调节与复位；四级画质参数在场消隐期合并生成单张 256 项 RGB 查找表，整帧无撕裂。
  - **OSD 叠加**：无操作 5 s 自动隐藏的顶部信息栏 + 底部半透明中文滚动字幕（`SUB.TXT` + `SUB.FNT`）。
  - **SW2 音频频谱**：硬件 1024 点定点 FFT + 24 段对数频谱柱 + 峰值帽 + 左右声道电平条，背景全透明。
- **应急报警抢占**
  - **SW1** 布防后，可由 **KEY1**、**MQ-2 烟雾传感器**（1 s 漏桶滤波，上电前 60 s 预热屏蔽）、**火焰传感器**（200 ms 漏桶滤波）或运维终端 `alarm` 命令触发（优先级：火焰 > 烟雾 > KEY1 > 终端）。
  - 触发后锁存至 SW1 撤防：下一帧硬切全屏报警画面（含触发来源、持续计时与滚动疏散指引），HDMI 600–1500 Hz 扫频警笛（无视音量/静音）与板载蜂鸣器同步鸣响，逻辑独立生成、不依赖 TF 卡。
- **掉电记忆、自动息屏与高可靠性**
  - 根目录 `SETTINGS.BIN`（512 B）自动恢复与原地回写亮度/对比度/色温/伽马/音量/模式/特效/轮播/休眠设置（改动稳定 5 s 且距上次写入 ≥ 10 s 才回写，报警中不写）。
  - 支持无操作自动黑屏静音休眠（1~60 分钟可调）与任意键唤醒；内置 3 s 加载器看门狗、250 ms 单扇区读超时原位重试（最多 2 次）、0.5 s 空闲心跳检测拔卡/换卡与 SPI Flash 上电自启。

---

## 快速复刻指南（5 步上手）

### 第 1 步：硬件准备与接线

#### 硬件清单

| 类别 | 硬件 | 说明 |
|------|------|------|
| **必选** | HX4S20C 开发板（EG4S20BG256）+ 下载器 | 板载 SDRAM、SPI Flash、TF 卡槽、双 HDMI、8 位数码管、蜂鸣器 |
| **必选** | FAT32 格式 TF 卡（推荐 A1 级高速卡） | 存放图片、WAV 音频、字幕与配置文件 |
| **必选** | 主显示器 + HDMI 线 | 接 **HDMI_B**（带音频功能可直接听到音乐与警笛） |
| 可选 | 1024×600 HDMI 小屏 + HDMI 线 | 接 **HDMI1（J7）**，显示第二屏运维终端 |
| 可选 | 4×4 轻触开关矩阵键盘 | 接扩展排针，用于运维终端命令行控制 |
| 可选 | MQ-2 烟雾传感器 / 火焰传感器模块 | 接 J1 扩展口，用于真实环境应急报警触发 |

#### 关键引脚与接线（核对自 [`pin.adc`](src/user_source/constraints_source/pin.adc)）

1. **显示与蜂鸣器**
   - 主屏接 **HDMI_B**（`CLK/D0/D1/D2 = C3/G5/F1/E1`，`DDC = P2/R2`）；如遇左右黑边，请将显示器画面比例设为“全屏 / 自动”。
   - 运维屏接 **HDMI1 / J7**（`CLK/D0/D1/D2 = K1/F5/E3/B3`）。
   - 板载无源蜂鸣器（`H11`）需将板上 **SW5** 拨至使能。
2. **应急传感器（J1 扩展口，未接时内部上拉默认无效）**
   - **MQ-2 烟雾传感器**：`VCC → J1-11 (5V)`，`GND → J1-12`，`DO → J1-27 (K16, smoke_n)`（低有效）。
     > **重要**：市面 MQ-2 模块的 DO 脚通常上拉至 **5V**，**必须分压后再接入 FPGA 3.3V IO**（例如 `DO` 串 `10 kΩ` 到 `J1-27`，`J1-27` 接 `20 kΩ` 到 `GND`）。
   - **火焰传感器**：`VCC → J1-29 (3.3V)`，`GND → J1-30`，`DO → J1-28 (M16, fire_in)`（3.3V 供电可直连，默认低有效；若使用高有效模块，需在 `player_ctrl.v` 将参数 `FIRE_HI` 改为 `1` 并在 `pin.adc` 将 `M16` 改为 `PULLDOWN`）。
3. **4×4 矩阵键盘**（无需二极管和外部电阻，列为开漏扫描，行内部上拉）

```text
             B0 (G14)   B1 (G16)   B2 (F15)   B3 (F14)   <-- 列：FPGA 开漏扫描输出
A0 (H16)        1          2          3       A (下一条命令)
A1 (H15)        4          5          6       B (上一条命令)
A2 (J16)        7          8          9       C (上一张)
A3 (K15)      * (退格)     0        # (执行)  D (下一张)
 ^ 行：FPGA 输入（内部上拉）
```

---

### 第 2 步：安装软件环境

- **FPGA 综合与下载**：安装 **Anlogic TD 6.2.1**，建议将 `TD6.2.1/bin` 加入系统 `PATH`。
- **Python 3 工具依赖**（素材转换、写卡工具、ROM 重新生成、仿真核对）：
  ```bash
  pip install pillow numpy scipy
  ```
  > 若需直接转换 MP3/FLAC/M4A 音频，另需安装 `ffmpeg` 并加入 `PATH`。
- **RTL 仿真（可选）**：安装 **Icarus Verilog 11+**（`iverilog` / `vvp`）。

---

### 第 3 步：编译位流与固化到 SPI Flash

工程包含加密 IP（SDRAM 控制器、HDMI TX 核），需通过工程文件编译。

#### 1. 命令行编译（推荐）

命令行脚本 [`cli_build.tcl`](src/td_project/cli_build.tcl) 使用独立工程 [`cli_build.al`](src/td_project/cli_build.al)（避免与 TD GUI 互相覆盖文件列表）：

```bash
cd src/td_project
td_commands_prompt.exe cli_build.tcl
```

- 产物输出到 `src/td_project/cli_out/`：`player.bit`（JTAG / SPI Flash 烧写）、`player.bin`（纯 Flash 镜像）与 `player_pr.timing`（时序报告），结尾打印 `BUILD_OK` 表示成功。
- **换布局种子 / 批量扫种子**：由于 EG4S20 资源占用较高，部分种子可能布线失败或 `sd_card_clk`（100 MHz）等时钟 `SWNS < 0`（`ext_mem_clk` 与 SDRAM 相移输出时钟间为原例程固有路径）。可指定种子重试：
  ```bash
  TD_SEED=19 td_commands_prompt.exe cli_build.tcl
  ```
  或修改 [`seed_sweep.sh`](src/td_project/seed_sweep.sh) 第 5 行的 `TD=...` 为本机 `td_commands_prompt.exe` 路径后批量扫描：
  ```bash
  sh seed_sweep.sh 19 5 11 12 3
  ```

#### 2. TD 图形界面编译

用 Anlogic TD 6.2 打开 [`HDMI1.4b_Transmitter_v1.0.al`](src/td_project/HDMI1.4b_Transmitter_v1.0.al)（顶层 `top`），依次运行综合、布局布线、生成位流。

#### 3. 烧写 SPI Flash（上电自启）或 JTAG 调试

- **命令行烧写**（[`flash_program.tcl`](src/td_project/flash_program.tcl)，默认将 `cli_out/player.bit` 写入 SPI Flash 并回读校验，成功打印 `FLASH_OK`）：
  ```bash
  cd src/td_project
  td_commands_prompt.exe flash_program.tcl
  ```
  常用环境变量：
  - `TD_DL_MODE=jtag`：仅下载到 SRAM（掉电丢失，适合快速调试）
  - `TD_DL_MODE=verify_spi`：仅校验 Flash 内容
  - `TD_DL_MODE=erase_spi`：擦除 Flash
  - `TD_BIT=<路径>`：指定位流文件；`TD_SPD=<1~7>`：调整下载速率（默认 `7`）
- **TD GUI 烧写**：`Tools → Download` → 添加 `cli_out/player.bit` → 模式选 `PROGRAM SPI` → `Run`。
- 固化完成后 **断电、拔掉下载器、重新上电** 即可自启。

---

### 第 4 步：制作 TF 卡素材并一键写卡

> 📖 完整分步图文教程（含 4 个界面实拍截图、参数建议与命令行速查）见：**[素材转换与一键写卡图文教程](doc/convert/README.md)**

#### 推荐：图形化工具

双击运行 [`doc/convert/media_tool_gui.bat`](doc/convert/media_tool_gui.bat)（或 `python doc/convert/media_tool_gui.py`），按界面顺序操作 4 个页面：
1. **图片**：导入 JPG/PNG/BMP/WebP，每张可独立设置分辨率（默认保持原图，也可改 `640×400` 加速加载）、缩放/裁剪框、锐化与停留秒数；结果输出到 `doc/convert/输出/图片/<名称>/`。
2. **音乐**：导入音频，默认转为 **48 kHz / 16-bit / 单声道** WAV（带宽仅 96 KB/s，且与 HDMI 48 kHz 输出一一对应、无需硬件插值）。
3. **字幕**：输入中英文滚动字幕（≤ 512 字节，≤ 64 个不重复汉字），实时预览并生成 `SUB.TXT` + `SUB.FNT`。
4. **写入 TF 卡**：自动识别可移动磁盘并校验 FAT32，一键写入并生成 `PLAY.CFG` 与 `SETTINGS.BIN`（支持保留卡上已有设置或恢复出厂默认）。

#### TF 卡目录规范（FAT32）

```text
TF 卡根目录/
├── IMG/            IMG01.BMP ~ IMG16.BMP   # 最多 16 张，24/32-bit 非压缩 BMP（宽高 16~4096）
├── MUSIC/          MUSIC.WAV               # 背景音乐（8/16-bit PCM，8k~48kHz，推荐 48k 单声道）
├── SUB/            SUB.TXT、SUB.FNT        # 滚动字幕（前 512B）与 2048B 中文字库
├── PLAY.CFG        # 可选：播放顺序与单张显示秒数，记事本可编辑
└── SETTINGS.BIN    # 可选：512B 掉电记忆文件（魔数 FPGASET1，写卡工具自动建立）
```

`PLAY.CFG` 示例：
```text
# 格式: 图片编号(1~16)或文件名 [停留秒数 1~255, 省略默认 4 秒]
03 5
IMG01.BMP 8
02
```

---

### 第 5 步：上电运行与操作速查

#### 1. 板载按键与拨码开关（16 ms 消抖，按键低有效，长按 0.8 s）

| 控件 | 引脚 | 普通播放模式（SW3 = 0） | 参数菜单模式（SW3 = 1） |
|------|------|-------------------------|-------------------------|
| **KEY3** | `B1` | 短按：下一张 / 长按：上一张 | 短按：下一项 / 长按：上一项 |
| **KEY2** | `C1` | 短按：自动轮播 开/关 / 长按：切换转场特效 | 短按：+1（或下一模式） / 长按：-1（连发） |
| **KEY1** | `B2` | SW1 = 1 时按下：模拟传感器触发应急报警 | — |
| **RST** | `A2` | 整机复位（4 路 PLL 重新锁定后按序启动） | 同左 |
| **SW4** | `C5` | `0` = TF 卡 WAV，`1` = 内置旋律（小星星） | 同左 |
| **SW3** | `C6` | `0` = 正常播放，`1` = 打开/关闭 OSD 参数菜单 | — |
| **SW2** | `C7` | `0` = 关闭频谱，`1` = 显示 24 段 FFT 频谱 | 同左 |
| **SW1** | `C8` | `1` = 应急报警布防，`0` = 撤防并解除报警 | 同左 |

> 主屏休眠黑屏时，任意按键 / 拨码 / 终端命令 / 报警均可唤醒（唤醒用的那一次按键不触发原功能）。

#### 2. SW3 菜单项与预设

菜单项顺序：`模式 → 亮度 → 对比度 → 色温 → 伽马 → 音量 → 休眠 → 复位`。
- **画面模式预设**（亮度 / 对比度 / 色温 / 伽马）：`正常`（8/8/8/8）、`日间`（11/10/9/7）、`夜间`（5/7/4/10）、`护眼`（7/8/1/8）。
- **音量**：`0~16`（每级 2 dB，`0` 静音，`16` 原音量；不影响警笛）。
- **休眠档位**：`关` / `1` / `2` / `3` / `5` / `10` / `15` / `20` / `30` / `45` / `60` 分钟。

#### 3. 8 位数码管显示含义（从左到右）

| 阶段 | 示例 | 含义 |
|------|------|------|
| 开机 | `-- 12 3 2.` | 总图数 `12`，状态机 `3`，卡状态 `2`（0初始化 / 1扫描 / 2就绪 / 3无卡 / 4文件系统错 / 5无图） |
| 播放 | `03-12.1 5≡` | 第 `3/12` 张（总数个位 `.` 亮 = 自动轮播开）；状态机（`1`空闲 / `2`搜卡 / `3`写SDRAM / `4`OSD / `E`错误）；特效 `0~7` 或 `A`(轮换)；最右位音频电平 `_`/`=`/`≡` 或 `P`(内置音)，小数点亮 = WAV FIFO 欠载 |
| 报警 | `ALAr01.25` | 已持续报警 `01` 分 `25` 秒（封顶 `99:59`） |

#### 4. 第二屏运维终端命令（4×4 矩阵键盘）

**A / B** 选命令，**0~9** 输参数（最多 2 位），**\*** 退格，**#** 执行；**C / D** 直接上一张 / 下一张。

| 命令 | 参数 | 作用 |
|------|------|------|
| `show <n>` | `1 ~ 图片数` | 跳转到第 n 张图片（菜单打开时也有效） |
| `next` / `prev` | 无 | 下一张 / 上一张 |
| `mode <n>` | `0 ~ 3` | 画面模式（0 正常 / 1 日间 / 2 夜间 / 3 护眼） |
| `bright <n>` | `0 ~ 16` | 亮度 |
| `vol <n>` | `0 ~ 16` | 音量 |
| `eff <n>` | `0 ~ 8` | 转场特效（8 = 轮换） |
| `auto <n>` | `0 / 1` | 自动轮播 关 / 开 |
| `alarm` | 无 | 触发应急报警（需 SW1 = 1 布防） |
| `sleep [n]` | 无 / `0 ~ 99` | 不带参数立即休眠；带参数设休眠分钟数（0 = 关） |

---

## 系统架构与源码导览

### 时钟域与数据流

- **4 路 PLL**（均参与 `rst_all`，各时钟域经 `reset_sync` 异步置位、同步释放；`Sdr_init_done` 同步后才释放加载器复位）：
  - `sys_pll`：`sd_card_clk` (100 MHz)、`ext_mem_clk` (125 MHz)、`ext_mem_clk_sft` (125 MHz 相移)
  - `video_pll`：`pix_clk` (75 MHz)、`hdmi_5x_clk` (375 MHz)、`video_clk` (18.75 MHz，同源 1:4:20)
  - `PLL_HDMI_AUDIO`：`audio_mclk` (12.288 MHz)
  - `term_pll`：`term_clk` (50 MHz)、`term_5x_clk` (250 MHz)

```text
             sd_card_clk 100M              ext_mem_clk 125M              video_clk 18.75M (640x400)
 TF卡 ──SPI── sd_media_loader ──帧写FIFO──> frame_dual_read_write <──> SDRAM (6 帧槽 + 全行刷新)
               │  FAT32 / 缩放 / 预取          (1 写 + 2 读 A/B)
               │                                      │ A/B 像素
               ├─WAV FIFO (8192x32)─> audio_i2s_player ──PCM(24b直通)──────────────┐
               │                      (12.288M)       ▼                            ▼
               ├─文本/字库 RAM ──────────────> video_compositor ──> video_scale2x ──> HDMI 1.4b TX ──> HDMI_B (1280x800)
               └─请求/应答 <──> player_ctrl ──────────^             (2x2, 75M)      (375M)
                                     │
                                     ▼ (状态快照 / 终端命令 toggle 握手)
                                 term_top ──> tmds_encoder × 3 ──> hdmi_phy_wrapper ──> HDMI1 (1024x600@60Hz)
```

### 核心模块（`src/user_source/hdl_source/`）

| 文件 | 功能说明 |
|------|----------|
| `top_tf_hdmi_audio.v` | 顶层时钟/复位、模块互联、并行 PCM 跨域同步、数码管驱动 |
| `player/sd_media_loader.v` | FAT32 解析、分类目录与 `PLAY.CFG`、6 帧槽预取、WAV 滞回补数、`SETTINGS.BIN` 读写、3 s 看门狗与 0.5 s 心跳 |
| `player/bmp_fit_scaler.v` | 任意分辨率 BMP → `640×400` 等比最近邻缩放 + 黑边居中 |
| `player/frame_dual_read_write.v` | SDRAM 1 写 2 读仲裁与定期全行 256 字突发刷新 |
| `player/player_ctrl.v` | 按键/拨码消抖、播放与转场状态机、SW3 菜单、传感器漏桶滤波、自动息屏与掉电记忆触发 |
| `player/video_compositor.v` | 开机画面、8 种转场混合、OSD 信息栏/菜单/滚动字幕与休眠/报警裁决 |
| `player/color_lut_gen.v` | 场消隐期合成 256 项 RGB 查找表（亮度 → 对比度 → 色温 → 伽马） |
| `player/video_scale2x.v` | `640×400 → 1280×800` 2 行乒乓缓存 `2×2` 放大与帧对齐 |
| `player/audio_i2s_player.v` | WAV 48k 直通/线性插值、欠载暂停、内置旋律、音量增益、应急警笛与蜂鸣器 |
| `player/audio_spectrum_osd.v` | 1024 点 Hann 窗定点 FFT、24 段对数频谱柱与峰值帽 |
| `player/alarm_screen.v` | 全屏应急报警画面、持续计时与预置滚动疏散字幕 |
| `player/term_top.v` / `kb_matrix4x4.v` | 第二屏运维终端微程序引擎、DVI 渲染与 4×4 矩阵键盘扫描 |

### 二次定制（修改文字、字库与终端界面）

`src/user_source/hdl_source/python/` 下的脚本自动生成综合用 `EG_LOGIC_BRAM` + `.mif`（避免 TD 综合 `initial` 数组报 `HDL-5314`）以及仿真用数组：
- `gen_osd_rom.py`：修改开机标题、OSD 菜单和提示文字，生成 `osd_font_rom.v`、`osd_str_rom.v/.mif`。
- `gen_alarm_rom.py`：修改报警标题、来源说明与滚动疏散字幕。
- `gen_term_rom.py`：修改第二屏运维终端排版与命令提示，并输出预览图 `term_preview.png`。

---

## 仿真验证

[`src/sim/run_sim.sh`](src/sim/run_sim.sh) 基于 Icarus Verilog + Python 提供逐位/逐像素自检回归（详情见 [`src/sim/README.md`](src/sim/README.md)）：

```bash
cd src/sim
sh run_sim.sh            # 运行默认全套 9 项（loader / video / scale / menu / alarm / spec / term / sdram / audio）
sh run_sim.sh fit        # 任意分辨率 BMP 缩放 + 随机反压核对
sh run_sim.sh folder     # 分类文件夹 + PLAY.CFG 播放列表核对
sh run_sim.sh settings   # SETTINGS.BIN 掉电记忆读写 + 看门狗核对
sh run_sim.sh hotplug    # 空闲心跳 + 拔卡/换卡核对
sh run_sim.sh stress     # 真实 SD 延迟 + 48kHz 立体声欠载压力测试
```

---

## 仓库目录结构

```text
anlu_media_player/
├── README.md                                  # 项目说明与复刻指南
├── doc/
│   └── convert/                               # PC 端素材转换与 TF 卡写入工具（GUI + CLI）
└── src/
    ├── build/                                 # 统一源文件列表 (files.tcl) 与综合脚本
    ├── sim/                                   # Icarus Verilog + Python 自检仿真套件
    ├── td_project/                            # TD 工程 (.al)、命令行编译 (cli_build.tcl)、烧写 (flash_program.tcl) 与扫种脚本
    └── user_source/
        ├── constraints_source/                # pin.adc 引脚约束与 timing.sdc 时序约束
        ├── hdl_source/                        # 顶层、player/ 核心 RTL、SD/ 驱动、python/ ROM 生成脚本
        └── ip_source/                         # PLL 等 IP 配置
```

---

## 常见问题排查（FAQ）

| 现象 | 原因与处理 |
|------|------------|
| **主屏有黑边或画面拉伸** | 将显示器菜单中的“画面比例”改为“全屏 / 自动”；本工程输出为 16:10（1280×800）。 |
| **WAV 断音/卡顿（数码管最右小数点亮）** | 先将 **SW4** 拨至 `1` 听内置旋律确认 HDMI 音频正常；若仅 WAV 断续，请用写卡工具转为 **48 kHz 单声道** 或更换 A1 级 TF 卡。 |
| **开机画面正常但无图片** | 看数码管最右位卡状态（`3` 无卡 / `4` 文件系统错 / `5` 无图）；确认 TF 卡为 **FAT32**，图片为未压缩 24/32-bit BMP（不可把 JPG/PNG 直接改后缀）。 |
| **TD 编译布线失败或时序不收敛** | 用 `TD_SEED=19 td_commands_prompt.exe cli_build.tcl` 更换种子，或改好 `seed_sweep.sh` 中的 TD 路径后批量扫描，确保 `sd_card_clk` 等 6 个用户时钟 `SWNS >= 0`。 |
| **烧写 Flash 后上电不自启** | 确认启动模式跳线为 SPI Flash 启动、烧写模式为 `PROGRAM SPI`（非 `JTAG`），烧写后需断电重上电；可用 `TD_DL_MODE=verify_spi td_commands_prompt.exe flash_program.tcl` 回读校验。 |
| **MQ-2 上电没反应或误报警** | MQ-2 上电前 60 s 为预热屏蔽期；若预热后持续误报请调模块电位器，并务必确认 DO 脚已从 5V 分压至 3.3V。 |

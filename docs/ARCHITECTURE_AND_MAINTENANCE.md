# 海克斯大乱斗选卡助手（v1.2.0）设计、实现、用法与维护手册

本文档面向项目作者与后续维护者，完整记录 **Hextech ARAM Helper CN** 的技术选型、系统架构、算法细节、开发踩坑经验、日常使用指南以及测试/打包/发布流程。

---

## 一、项目定位、安全边界与合规说明

### 1.1 设计目标
为 **Windows 11 国服《英雄联盟：海克斯大乱斗》（ARAM: Mayhem）** 提供纯外部、零侵入、低体积、免手工维护词库的局内选卡辅助浮窗：
- 适配 **2 / 3 / 4+ 张海克斯卡片** 同时出现，以及 **单卡刷新** 和 **连续选卡（选完一轮紧接下一轮）**；
- 解决 Windows 缩放（125% / 150%）、多屏偏移、展开动画半途截屏、发光字体二值化失真等常见问题；
- 结合国服真实英雄×海克斯胜率、官方 8 大套装羁绊及英雄出装数据给出 0~100 综合评分与竖排置顶浮窗推荐。

### 1.2 安全与反作弊边界（Strictly External）
本程序严格遵守以下红线：
- **不读/不改游戏进程内存**（无 `ReadProcessMemory` 等 API）；
- **不注入 DLL、不 Hook DirectX/渲染管线**；
- **不接触 LCU（League Client Update）接口**、不自动接受对局、不修改游戏商店推荐装备、不做模拟键鼠点击；
- **可选局势接口**：仅当用户开启「读取官方 2999 只读接口」时，向本机拳头官方只读 HTTP 接口 `https://127.0.0.1:2999/liveclientdata/allgamedata` 发起只读 `GET` 请求；关闭后退化为纯桌面截屏 + 手动选英雄。

### 1.3 数据源与开源合规
- **不复用任何闭源或 All-Rights-Reserved 代码**（所有源码 100% 原创编写）。
- **数据来源（全部公开只读）**：
  1. **国服统计主库**：`github.com/czgreat/aramhex-data`（协议 **CC BY-NC 4.0**，非商用自由使用与改编需保留署名），提供 `latest.json`、`augments.json`、`heroes.json`、`hero_augments.json`、`hero_augment_items.json`。
  2. **全量词库补充**：CommunityDragon `cherry-augments.json`（含 `ARAM_*` 专属海克斯共 600 条）与 `arena/zh_cn.json`（中文说明与数值）。
  3. **英雄与装备基础库**：Riot DataDragon `zh_CN/champion.json` 与 `zh_CN/item.json`。

---

## 二、整体架构与线程模型

### 2.1 数据流与状态流转

```mermaid
flowchart TD
    A["游戏窗口 / 桌面截屏<br/>screen_capture.py (DPI v2 + mss)"] --> B["状态机监控线程<br/>MonitorWorker (8x2 网格 MAD 变化检测)"]
    B -->|"画面稳定 0.35s / 手动 F8"| C["Win11 原生简体中文 OCR<br/>ocr_engine.py (保留彩色原图 + 词间隙拆分)"]
    C --> D["空间聚类与模糊匹配<br/>matcher.py (折行合并 + rapidfuzz + 别名)"]
    E["离线/云端词库 bundle.json<br/>database.py & data_sync.py"] --> D
    F["本机 2999 只读接口 (可选)<br/>live_client.py"] --> G["综合评分与联动引擎<br/>scoring.py & synergy.py"]
    D --> G
    E --> G
    H["本局已选海克斯 (最多16槽)<br/>鼠标坐标推算 + 手动增删"] --> G
    G --> I["竖排鼠标穿透置顶浮窗<br/>overlay_window.py"]
    G --> J["识图诊断弹窗<br/>diagnostics_dialog.py"]
```

### 2.2 多线程设计
为避免 UI 卡顿或 COM/WinRT 套间冲突，程序共使用 4 类线程：
1. **Qt 主线程**：负责 `MainWindow`、`OverlayWindow`、系统托盘、`F8/F9` 全局热键响应与所有 UI 绘制。
2. **`MonitorWorker`（`QThread`）**：后台轮询截屏（默认 `250ms` 间隔）、状态机推进、以及每 `2.5s` 轮询一次 2999 端口。内部维护 `self._sel_lock`（`threading.Lock`）保护 `_selected_aug_ids`。
3. **`WindowsOcrEngine` 独立 `asyncio` 后台线程**：初始化时启动一个守护线程专门运行 `asyncio.new_event_loop()`，所有 WinRT `OcrEngine.recognize_async()` 通过 `asyncio.run_coroutine_threadsafe` 投递到该事件循环同步等待结果，保证多处调用线程安全。
4. **`DataSyncThread`（`QThread`）**：启动静默检查更新或用户手动点击同步时在后台拉取并生成新的 `%APPDATA%\HextechAramHelper\bundle.json`，完成后通知主线程热重载 `Database` 与 `AugmentMatcher`。

---

## 三、仓库目录与核心模块详解

```text
hextech_aram_helper/
├── build.spec                     # PyInstaller 打包配置（收集 winrt/rapidfuzz/mss 并内嵌 bundle.json）
├── build_exe.ps1                  # Windows 一键打包脚本
├── pytest.ini                     # pytest 路径配置（pythonpath = .）
├── requirements.txt               # Python 依赖清单
├── README.md                      # 仓库简介与快速上手
├── docs/
│   └── ARCHITECTURE_AND_MAINTENANCE.md  # 本文档
├── data/
│   └── bundle.json                # 随 exe 内置打包的离线词库（约 1.8 MB）
├── src/
│   ├── __init__.py                # 版本号 __version__ = "1.2.0"
│   ├── main.py                    # 入口：Per-Monitor DPI v2 初始化、--self-test 自检、启动 GUI
│   ├── paths.py                   # 资源路径解析（区分源码运行与 PyInstaller _MEIPASS）及 %APPDATA% 目录
│   ├── config.py                  # AppConfig 配置读写（config.json）
│   ├── data_sync.py               # 同步合并 aramhex-data + CommunityDragon + DataDragon
│   ├── database.py                # 加载 bundle.json 并提供查询索引与占位词过滤
│   ├── live_client.py             # 可选本机 2999 Live Client Data API 只读解析
│   ├── screen_capture.py          # Win32 DPI 感知、游戏窗口定位、mss 物理截屏、光标/前台 PID 查询
│   ├── ocr_engine.py              # Win11 原生 zh-Hans-CN WinRT OCR 封装
│   ├── matcher.py                 # 中文规范化、折行合并、别名映射、模糊匹配与从左到右去重排序
│   ├── synergy.py                 # 官方 8 大海克斯套装羁绊 + hero_augment_items 出装契合度计算
│   ├── scoring.py                 # 贝叶斯平滑胜率、梯度评级（OP~C/NEW）、敌方伤害加权与推荐判定
│   ├── monitor.py                 # MonitorStateMachine 状态机、防误弹门槛与鼠标落点推算
│   └── ui/
│       ├── theme.py               # 黑金客户端 QSS 样式表与评级胶囊配色
│       ├── hextech_widgets.py     # QPainter 自绘组件（内凹弧形金框、金属金按钮、胶囊按钮、复选框等）
│       ├── calibrator.py          # 全屏冻结帧单横带校准器（支持多屏/DPI 物理坐标换算）
│       ├── overlay_window.py      # 竖排鼠标穿透置顶浮窗（支持解锁拖动与动态 1..4+ 卡）
│       ├── diagnostics_dialog.py  # 「识图诊断」面板（实时截屏/本地截图测试、可视化框线与候选分）
│       └── main_window.py         # 无边框海克斯主控台、侧边栏导航、无限槽位管理、托盘与 F8/F9 热键
└── tests/
    └── test_core.py               # 11 项单元测试与端到端真机 WinRT OCR / UI 冒烟测试
```

---

## 四、核心算法与开发踩坑复盘（维护必读）

### 4.1 为什么用 Windows 11 原生 OCR 而非 RapidOCR
- 原生 `winrt.windows.media.ocr.OcrEngine`（`zh-Hans-CN`）**零模型打包体积**，最终单文件 `.exe` 仅约 **59.6 MB**（若打包 RapidOCR/ONNX 模型会膨胀到 150~200+ MB）；
- 实测在 1600×260 横带上一次识别 4 张卡耗时约 **90~110 ms**；
- **关键注意事项**：
  1. 必须保留彩色原图，**绝对不要转灰度、二值化或强拉高对比度**（海克斯标题是深底亮字带光效，拉伸对比度会把背景光晕放大导致漏字）；
  2. 仅当裁剪带高度 `< 280px`（且放大后宽度 `<= 2800px`）时用 `LANCZOS` 轻度放大 `1.5x`（或 `<120px` 时 `2.0x`），并加 `12px` 深蓝边 `(10, 16, 28)` 防止贴边文字被切；
  3. **同行多卡拆分**：当 3 张或 4 张卡标题在同一水平高度时，WinRT 可能会把两张卡放进同一个 `OcrLine`。因此 `ocr_engine.py` 遍历 `line.words` 计算相邻字间距，若间隙超过 `max(26.0, median_char_height * 1.85)` 就强行拆分成独立 `OcrSegment`，并按放大倍率与边距映射回原图坐标。

### 4.2 DPI 缩放与窗口绑定
- 程序入口 `main.py` 最先调用 `enable_dpi_awareness()`（优先 `SetProcessDpiAwarenessContext(-4)` 即 Per-Monitor v2，回退 `SetProcessDpiAwareness(2)`）。这保证 Qt 几何、Win32 `GetClientRect`+`ClientToScreen` 和 `mss` 全部工作在统一物理像素坐标系下；
- 默认 `capture_mode = "game_window"`：通过 `FindWindowW(None, "League of Legends (TM) Client")` 动态获取游戏客户区物理矩形，再用归一化比例 `DEFAULT_BAND_RATIO = [0.06, 0.24, 0.88, 0.30]` 算出单条宽横带。即使玩家拖动或缩放游戏窗口，也不用重新校准；
- 校准器 `RegionCalibrator` 通过全桌面冻结帧比例将选区映射为物理 `PixelRect`，避免多屏不同缩放比下的坐标偏移。

### 4.3 空间聚类、防 404 误识别与防误弹
- **支持 2/3/4+ 张卡**：不再预设固定 3 栏框，而是对横带内所有 `OcrSegment` 做垂直相邻合并（处理两行折行标题），匹配后再按水平中心距离 `max(60.0, crop_width * 0.085)` 去重，最后按横坐标 `cx` 从左到右排序，有几张卡就动态展示几张。
- **404 占位词条踩坑记录**：CommunityDragon 的 `cherry-augments.json` 里存在一条官方彩蛋/占位条目 `id="404", augmentNameId="Augment404", nameTRA="404 强化符文未找到"`。一旦桌面恰好出现“强化符文”四字就会部分命中它。现已在三处彻底堵死：
  1. `data_sync.py` 与 `database.py` 的 `_is_placeholder_augment` 过滤所有含 `404`/`未找到`/`Test`/`Debug`/`TFT` 的无效词条；
  2. `matcher.py` 对模糊匹配强制约束长度比例（`0.65 * alen <= len <= max(alen+3, 1.45 * alen)`）和最少重合字数（`>= max(2, round(0.60 * alen))`），且对无统计数据的冷门词条提高门槛（`alen >= 3` 且置信度 `>= 85`）；
  3. `monitor.py` 的 `is_valid_auto_detection()` 规定自动弹窗至少需命中 **2 张卡**，或 **1 张置信度 `>= 94%`、长度 `>= 3` 字且有活跃统计数据**的卡；同时未检测到英雄联盟游戏窗口或前台窗口为助手自身时，自动监控保持待机不扫桌面。

### 4.4 连续选卡与单卡刷新状态机（`MonitorStateMachine`）
- 将横带降采样成 `64×16` RGB 图并划分成 **`8×2` 个网格块**，取最大块平均绝对差（`max_block_mad`）以敏锐捕捉单张卡刷新的局部变动：
  - `IDLE` → 任意网格块 `MAD > 8.0` → 进入 `SETTLING`；
  - `SETTLING` → 画面连续静止 `0.35s`（`frame_mad < 3.5`）或总等待达到 `0.90s` → 执行全图 OCR + 匹配；若未命中可间隔 `0.35s` 最多重试 2 次；命中则发出 `detected` 进入 `ACTIVE`，并在 `+0.50s` 安排一次静默二次确认（防止慢动画/连续切轮残影）；
  - `ACTIVE` → **绝不在像素刚动时就隐藏浮窗**。当相对激活快照 `drift_mad > 9.0` 时（玩家点选某张卡进入下一轮，或刷新单卡），立即记录当前光标推断选卡并进入 `SETTLING` 重扫；若新结果仍有有效卡片，无缝刷新浮窗；若重扫及二次确认均为空，则触发 `cleared` 收起浮窗。

### 4.5 评分权重与联动公式（`scoring.py` & `synergy.py`）
1. **基础分（`12 ~ 99`，以国服真实胜率为主锚）**：
   - 有英雄×海克斯统计：贝叶斯平滑胜率 $\text{wr}_s = \frac{\text{wins} + \text{hero\_wr} \times 250}{\text{games} + 250}$，差值 $\Delta = \text{wr}_s - \text{hero\_wr}$，映射 $\text{clamp}(52 + \Delta \times 620, 12, 99)$；若 `games < 150`（少样本），按 `0.6 × 英雄分 + 0.4 × 全局分` 混合；
   - 无英雄数据但有全局统计：平滑全局胜率（$k=300$，基准 `0.50`），映射 $\text{clamp}(50 + (\text{wr}_g - 0.50) \times 600, 12, 99)$；
   - 新符文无样本：基础分 `50`，梯度 `NEW`。
2. **上下文与联动加减分**：
   - **敌方伤害倾向**（开 2999 时）：敌方估测 `AP >= 62%` 或 `AD >= 62%` 且符文含 `坦克`/`治疗护盾` 标签 → **`+4`**；
   - **官方 8 大海克斯套装**（`synergy.py`）：凑齐 `2/3/4` 件套阈值 → **`+6`**（`🔥凑齐[套装]X件套`）；已有前置组件未凑齐 → **`+2`**；
   - **出装流派契合度**（基于 `hero_augment_items.json` Top-5 核心装）：
     - 当前已出装备（2999）直接命中核心装 → **`+3`**；
     - 或与已选海克斯的核心装重合 `>= 2` 件 / Jaccard `>= 0.35` → **`+3`**；
     - 无重合且 AD/AP 主轴相反 → **`-2`**；
   - **封顶约束**：套装 + 出装联动分强制限制在 **`[-4, +9]`**，总分限制在 **`[10, 99]`**。
3. **梯度划分**：`OP`（≥85）、`S`（73~84）、`A`（58~72）、`B`（42~57）、`C`（<42）、`NEW`（无样本且无联动分）。

### 4.6 PySide6 样式踩坑记录
- 在 Qt QSS 中，若对容器使用通用 `background: transparent;` 而未限定 `#ObjectName`，会导致内部子 `QPushButton` 的渐变背景被级联覆盖变透明、以及内部 `QFrame` 产生多余嵌套边框；
- 因此我们在 `hextech_widgets.py` 中对主按钮（`HextechGoldButton`）、胶囊按钮（`HextechPillButton`）、面板边框（`HextechPanel` / `HextechFrame`）、复选框（`HextechCheckBox`）、侧边栏图标（`SidebarIconButton`）、已选槽位（`SelectedSlotBox`）和霓虹进度条（`ScoreProgressBar`）全部采用 **`QPainter` 自绘**，并用 `#ObjectName` 严格隔离容器样式。

---

## 五、详细用法与进阶配置

### 5.1 快速上手步骤
1. 将《英雄联盟》显示模式设为 **窗口化** 或 **无边框**（强烈推荐 Win11 无边框）。
2. 双击运行 `HextechAramHelper.exe`（或通过源码启动），主控台默认开启自动监测与 2999 只读接口。
3. 进游戏首次弹出海克斯选卡时，若默认 16:9 横带没有盖住卡片标题，切出点击 **「重新框选海克斯弹窗区域」**，单次拖拽框住整排 2~4 张卡的标题区即可（以后移动游戏窗口会自动跟踪）。
4. 局内快捷键：
   - **`F8`**：立刻手动截屏识卡并同步刷新浮窗（如果打开了「识图诊断」窗口，也会把本次快照送到诊断面板）；
   - **`F9`**：手动显示 / 隐藏局内浮窗。
5. 调整浮窗位置：取消勾选 **「浮窗鼠标穿透」**，即可直接左键拖动浮窗到屏幕任意位置，拖好后重新勾选恢复穿透。

### 5.2 按风险偏好的 3 种使用模式
| 模式 | 推荐场景 | 设置方式 |
| :--- | :--- | :--- |
| **省心全自动**（默认） | 日常娱乐、大乱斗连打 | 保持「自动监测」+「2999 只读接口」+「自动记录已选」开启 |
| **保守手动档**（大号求稳） | 对反作弊非常敏感时 | 关闭「自动监测」和「2999 接口」，手动选英雄，选卡时按一次 **`F8`** 手动识别 |
| **源码运行档** | 拒绝运行未签名 `.exe` 时 | 在项目目录下执行 `.\.venv\Scripts\python.exe -m src.main` |

### 5.3 用户数据与自定义 JSON（`%APPDATA%\HextechAramHelper\`）
可在主界面左侧导航栏点 **⚙ 设置 → 打开配置与自定义目录** 直接进入该文件夹：

1. **`config.json`**：自动保存选区比例、2999 开关、浮窗位置/透明度、自动更新开关等。
2. **`bundle.json`**：联网更新后的最新国服词库快照（若其 `seq >=` 内置版，启动时会自动优先加载它）。
3. **`custom_aliases.json`**（可选，手动新建）：当极少数新译名 OCR 总是稳定错成固定错字时，可放别名映射（无须重编译 `.exe`）：
   ```json
   {
     "物理转魔洁": "物理转魔法",
     "错字识别词": "标准海克斯中文名"
   }
   ```
4. **`custom_sets.json`**（可选，手动新建）：当拳头新增或改动官方套装时，可按套装名覆盖或追加规则：
   ```json
   [
     {
       "name": "自定义测试套装",
       "thresholds": [2, 3],
       "effect": "套装效果简述",
       "members": ["小丑学院", "俯冲轰炸"]
     }
   ]
   ```

---

## 六、开发、测试、同步与打包指南

> 注意：以下所有命令行均针对 **Windows PowerShell 5.1**（请用 `;` 分隔命令，不要使用 bash 的 `&&`）。

### 6.1 搭建本地开发环境
```powershell
Set-Location "C:\Users\haohai\.gemini\antigravity\scratch\hextech_aram_helper"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
> 依赖说明：`requirements.txt` 刻意使用 `PySide6-Essentials` 而非完整 `PySide6`，从而剔除 130+ MB 的 `QtWebEngine`，大幅加快安装和缩小打包体积。

### 6.2 手动同步更新内置离线词库（`data/bundle.json`）
当准备发布新版本 `.exe` 前，建议刷新一次内置离线词库：
```powershell
.\.venv\Scripts\python.exe -m src.data_sync
```

### 6.3 运行自动化测试与内置自检
```powershell
# 运行全部 11 项单元测试与端到端真机 WinRT OCR / UI 测试
.\.venv\Scripts\pytest.exe -v

# 运行内建端到端自检（输出 JSON 到控制台与 %TEMP%\hextech_aram_selftest.json）
.\.venv\Scripts\python.exe -m src.main --self-test
```

### 6.4 打包独立单文件 `.exe`（PyInstaller）
`build.spec` 已配置 `collect_all` 收集 `winrt`、`rapidfuzz`、`mss` 及 `collect_submodules("winrt.windows")`，并将 `data/bundle.json` 打包至运行时 `_MEIPASS/data/bundle.json`：
```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```
打包完成后务必验证产出的可执行文件：
```powershell
$p = Start-Process -FilePath ".\dist\HextechAramHelper.exe" -ArgumentList "--self-test" -Wait -PassThru
Write-Host "ExitCode=$($p.ExitCode)"
Get-Content "$env:TEMP\hextech_aram_selftest.json" -Raw -Encoding UTF8
```

### 6.5 推送代码与发布 GitHub Release
- **日常推代码**（`.gitignore` 已排除 `.venv/`、`build/`、`dist/`）：
  ```powershell
  git add .
  git commit -m "chore: update ..."
  git push origin main
  ```
- **发布新版 Release**：打新 tag（如 `git tag -a v1.2.1 -m "Release v1.2.1"` 并 `git push origin v1.2.1`），随后在 GitHub Release 页面上传 `dist\HextechAramHelper.exe` 即可。

---

## 七、常见故障排查速查表

| 现象 | 排查方式与解决方法 |
| :--- | :--- |
| 弹出选卡界面时完全没反应 | 确认游戏为**窗口化/无边框**（独占全屏下部分桌面截屏可能黑屏）；打开主面板点「识图诊断 → 立即截取当前画面诊断」查看实际截到的图像与青色框。 |
| 识别不全或只认出部分卡 | 多半是默认横带没有覆盖全第 1~4 张卡标题：点「重新框选海克斯弹窗区域」，一次拖框覆盖最左到最右所有卡片标题区即可。 |
| 某张新卡刚出或译名差一字认不出来 | 点「更新最新海克斯词库与梯度表」；若官方尚未收录，可在 `%APPDATA%\HextechAramHelper\custom_aliases.json` 临时加一行别名。 |
| 提示 WinRT OCR 未就绪 | 确认 Windows 11 系统设置中已安装「中文（简体，中国）」语言包及其 OCR 功能组件。 |
| 浮窗挡住点选卡片 | 确认主面板勾选了「浮窗鼠标穿透」；或取消勾选后把它拖到屏幕左侧/右上角空位，再重新勾选穿透。 |
| 2999 端口显示等待进入对局 | 2999 端口仅在**已进入英雄联盟对局加载/游戏内**才开启，大厅和英雄选择阶段不提供该端口。 |

---

## 八、后续可迭代方向（维护 Backlog）
1. **敌方阵容更精细加权**：目前 2999 仅对 `AP >= 62%` / `AD >= 62%` 的防御续航标签 `+4`；未来可根据敌方英雄标签中坦克/战士数量，对百分比穿透或灼烧类海克斯做额外微调。
2. **套装规则自动同步**：若后续 CommunityDragon 开放标准套装字段，可在 `data_sync.py` 中直接解析写入 `bundle.json`，替代 `synergy.py` 内的 `DEFAULT_AUGMENT_SETS`。
3. **启动自动更新 EXE 提醒**：目前只自动更新词库与胜率数据；若代码本身迭代，可在启动检查里顺便查询 GitHub Releases latest tag 提示升级。

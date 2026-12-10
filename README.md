# 海克斯大乱斗选卡助手 (Hextech ARAM Helper CN)

100% 原创开发的 Windows 11 国服《英雄联盟：海克斯大乱斗》实时选卡辅助浮窗工具（纯外部截屏 OCR + 可选 2999 只读接口，不读内存、不注入游戏）。

> 📘 **完整设计与维护文档**：请阅读 [docs/ARCHITECTURE_AND_MAINTENANCE.md](docs/ARCHITECTURE_AND_MAINTENANCE.md)（含整体架构、逐模块源码说明、算法权重公式、避坑记录、自定义配置、测试与打包流程）。

---

## 核心特性
- **单横带动态识卡（支持 2 / 3 / 4+ 张卡）**：只需框选 1 条横向选卡区域，基于 Windows 11 原生 `zh-Hans-CN` OCR 坐标自动切分并从左到右排列，支持两行折行标题。
- **连续选卡与单卡刷新**：状态机在动画稳定 `0.35s` 后触发识卡，并在弹出后通过 `8×2` 网格监测局部变动，支持单卡刷新、连续选卡无缝刷新及选完自动收起。
- **Per-Monitor DPI v2 校准**：完美适配 100% / 125% / 150% 缩放与多屏环境，默认自动跟踪《英雄联盟》游戏窗口客户区比例。
- **国服胜率 + 出装契合 + 官方套装羁绊**：
  - 合并 `czgreat/aramhex-data`（英雄×海克斯真实胜率与高频出装）、CommunityDragon（477 条中文海克斯）与 DataDragon 数据，启动后台自动检查更新，无需手工维护词库。
  - 支持无限槽位「本局已选海克斯」（点击即移除、支持 5/6/7/8+ 个滚动显示），自动提示 **俯冲炸弹、神龙烈焰、掷骰狂人、叠角龙、完全自动化、下雪天、喂呜喂呜、金币雨** 8 大官方套装进度与凑齐羁绊。
- **「识图诊断」与全局热键**：支持实时截屏诊断或导入本地截图测试；全局 `F8` 立即扫卡、`F9` 显示/隐藏浮窗，支持最小化至系统托盘。

---

## 3 步快速上手
1. 将《英雄联盟》画面设为 **窗口化** 或 **无边框**（Win11 推荐无边框）。
2. 从 [GitHub Releases](https://github.com/SeaHeart001/Hextech/releases) 下载 `HextechAramHelper.exe` 并双击运行。
3. 进游戏第一次弹出选海克斯界面时，如默认 16:9 横带位置有偏差，点击主界面 **「重新框选海克斯弹窗区域」** 一次拖框盖住 2~4 张卡标题区域即可。

---

## 开发与打包（Windows PowerShell 5.1）
```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 更新内置离线词库（可选）
.\.venv\Scripts\python.exe -m src.data_sync

# 3. 运行测试与自检
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe -m src.main --self-test

# 4. 打包独立单文件 exe
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

---

## 许可协议、数据来源与免责声明
- **本项目许可**：仅限**个人学习、技术研究与非商业自用**，禁止任何商业使用或收费二次分发，详见 [LICENSE](LICENSE)。
- **数据来源与第三方组件**：
  - 国服胜率与出装统计：`github.com/czgreat/aramhex-data`（**CC BY-NC 4.0**，非商用并保留署名与改编说明）
  - 词库与英雄/装备元数据：CommunityDragon / Riot DataDragon
  - 第三方开源依赖（PySide6 LGPLv3、WinRT/mss/rapidfuzz MIT 等）完整清单见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **官方免责声明**：Hextech ARAM Helper CN isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

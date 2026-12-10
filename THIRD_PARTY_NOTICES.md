# 第三方数据、免责声明与开源组件许可说明 (Third-Party Notices)

本项目在开发与运行时使用了以下公开数据源、游戏客户端公开接口及第三方开源组件，各自保留其原有版权与许可协议。

---

## 1. 游戏统计与词库数据源

### 1.1 `czgreat/aramhex-data`（国服海克斯大乱斗统计数据）
- **来源仓库**：https://github.com/czgreat/aramhex-data
- **许可协议**：**Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)**  
  协议原文：https://creativecommons.org/licenses/by-nc/4.0/
- **使用与改编说明**：  
  本项目 `data/bundle.json` 及 `src/data_sync.py` 拉取并汇总改编了上游仓库中的 `augments.json`、`heroes.json`、`hero_augments.json` 与 `hero_augment_items.json`（包含对全局胜率的平滑汇总、评分映射与精简结构化存储）。依据 CC BY-NC 4.0 协议，**严格禁止将相关数据用于任何商业用途**，再分发时需保留本来源署名与修改说明。

### 1.2 CommunityDragon
- **来源地址**：https://raw.communitydragon.org/
- **使用内容**：简体中文海克斯词库与描述（`cherry-augments.json`、`arena/zh_cn.json`），用于补全全量中文名称、说明摘要与分类标签。

### 1.3 Riot Games DataDragon & Live Client Data API
- **来源地址**：https://ddragon.leagueoflegends.com/ 与本机只读端点 `https://127.0.0.1:2999/liveclientdata/allgamedata`
- **使用内容**：简体中文英雄名称/标签、装备属性元数据及对局内公开只读状态。

---

## 2. Riot Games 官方合规与免责声明（Legal Jibber Jabber）

Hextech ARAM Helper CN isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

> 中文说明：本项目（海克斯大乱斗选卡助手）为玩家个人学习制作的第三方非官方工具，**未获得 Riot Games（拳头游戏）或腾讯游戏的认可、赞助或官方关联**，亦不代表 Riot Games 或任何官方制作/运营方的观点或立场。《英雄联盟》（League of Legends）及相关商标与游戏资产均归 Riot Games, Inc. 所有。

---

## 3. 第三方开源软件依赖（Python Packages）

| 组件名称 | 用途 | 开源协议 |
| :--- | :--- | :--- |
| **PySide6-Essentials** (`shiboken6`) | 桌面界面与透明置顶浮窗框架 | **LGPLv3** / GPLv3 |
| **winrt-runtime** / `winrt-Windows.*` | Windows 11 原生 WinRT OCR 调用绑定 | **MIT** |
| **mss** | 多屏 DPI 物理像素桌面截屏 | **MIT** |
| **Pillow** | 图像裁剪、放大与像素格式转换 | **MIT-CMU** |
| **numpy** | 图像网格变化检测（MAD 计算） | **BSD-3-Clause** |
| **rapidfuzz** | 中文海克斯名称模糊匹配 | **MIT** |
| **requests** / `urllib3` / `certifi` | 词库同步与本机 2999 只读 HTTP 请求 | **Apache-2.0** / **MIT** |
| **PyInstaller** | 打包 Windows 独立 `.exe`（含 Bootloader 例外条款） | **GPLv2 with Bootloader Exception** |
| **pytest** | 开发与测试阶段单元测试框架（不打入最终 `.exe`） | **MIT** |

注：本项目完全独立原创编写，**未复制、翻译或衍生自任何闭源或保留所有权利的第三方项目源码**。

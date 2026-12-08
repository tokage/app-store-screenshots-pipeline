# 语言计划：从项目语言 → 截图 / listing / 美化工程 / ASC

语言不能写死，也不能只在一处改。技能用 `scripts/locale_plan.py` 从项目**推导**一套语言计划，
再传播到所有与语言有关的位置。

## 一、三个来源，职责不同

| 来源 | 从哪读 | 回答什么 |
|---|---|---|
| **UI 语言** | `Localizable.xcstrings` / `InfoPlist.xcstrings` 的 `localizations`、`*.lproj` 目录、pbxproj `knownRegions` | App **实际支持**哪些语言 |
| **商店语言** | ASC 元数据 `version/<ver>/*.json`（three-dir 的 `canonical/version/<ver>` 同理） | App Store 当前有哪些本地化 |
| **交付语言** | UI ∩ 商店（经 `locales.map` 映射） | 本轮截图/listing/美化真正要出的区 |

规则：

- **UI 有、商店没有** ⇒ 记入 `locales.excluded`，**不许静默丢**；是否补商店本地化由用户在运行时决定。
- **商店有、UI 没有** ⇒ 警告（`storeOnly`），确认是否漏做 UI 翻译。
- 商店扩语种后重跑本脚本：deck 缺该语种文案、Snapfile 缺该语种会直接报 error，不自动补空文案。

## 二、传播到哪些位置

| 位置 | 字段/文件 | 由什么派生 |
|---|---|---|
| 合同 | `locales.ui / capture / editor / asc / map / excluded` | 三个来源 + 映射 |
| 截图 | `fastlane/Snapfile` 的 `languages(...)`、抓图目录名 | `locales.capture` |
| listing | `listing.json` 的 `locales` | `locales.asc`（**ASC 码**） |
| 美化工程 | `editor/app-store-screenshots.json` 的 `locales`；每格 `label/headline` 的 locale 键 | `locales.editor` |
| ASC 元数据 | `version/<ver>/<ASC码>.json` | `locales.asc` |
| 注入 | `--src-locale-map`（引擎码 → 抓图目录） | `locales.map` 反查 |

## 三、命令

```bash
# 只打印计划（默认；不写任何文件）
python3 scripts/locale_plan.py --app-root ~/Projects/MyApp

# 写回合同 locales 与 listing.locales
python3 scripts/locale_plan.py --app-root ~/Projects/MyApp --write

# 连 Snapfile 的 languages 一起改（有 diff 才写）
python3 scripts/locale_plan.py --app-root ~/Projects/MyApp --write --patch-snapfile

# 机器可读
python3 scripts/locale_plan.py --app-root ~/Projects/MyApp --json
```

有 `error` 时 `--write` 会拒绝写入（先补 deck 文案 / 商店本地化），退出码 1。
只读检查（不加 `--write`）退出码 1 表示有 error，0 表示至少可交付。

## 四、示例（某项目 2026-10-26）

```
UI（项目支持）  de en es-MX fr it ja nl pt-BR zh-Hans zh-Hant     ← 10
商店（ASC）     en-US ja zh-Hans                                  ← 3
本轮交付        en-US ja zh-Hans
capture         en-US ja-JP zh-Hans
editor          en ja zh
排除（商店无）  de es-MX fr it nl pt-BR zh-Hant                    ← 7，显式记录
Snapfile        en-US ja-JP zh-Hans        ✅ 与 capture 一致
deck locales    en zh ja                   ✅ 覆盖 editor
listing.locales en-US ja zh-Hans           ✅ 与交付一致
```

## 五、硬规则

1. **不写死语言列表**（Snapfile / listing / deck / 脚本示例都不许）。
2. **不静默丢**：UI 支持但商店没有的语言必须进 `excluded` 并在报告里出现。
3. **三处映射必须一致**：`capture ↔ map ↔ asc`、`editor ↔ map ↔ asc`；任一缺失就停。
4. **listing 的 locales 是 ASC 码**（`en-US` / `ja` / `zh-Hans`）；工程内部码只用于 `capture/editor/map`。
5. 商店扩语种时，先补 deck 每格 `label/headline` 与 Snapfile，再重跑本脚本；不要用空文案占位。

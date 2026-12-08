# 项目发现清单（模型执行，技能验收）

目标：在动手改测试/跑抓图之前，模型必须把**每个 slide 的画面、路径、状态、数据、拍摄方式、判据**从项目代码里读出来，并留下证据。技能不接受“凭经验猜”。

## 1. 发现顺序

### 1.1 App 入口与截图测试

- 入口：`@main`/App/Scene、主流程分支（引导 vs 主界面）。
- UI 测试 target、截图测试类/方法；测试如何 launch app、如何断言当前屏。
- 如果测试不存在：模型要新建；技能不提供项目测试模板。

产出证据：文件路径 + 类型/方法名 + 当前能拍到哪些格。

### 1.2 launch flags / demo hooks / 测试入口

- 搜 `LaunchFlag`、`launchArguments`、`ProcessInfo`、`UserDefaults` argument domain、debug menu。
- 区分：产品状态 flag（onboarding 等）与截图专用 flag。
- 截图专用 demo 模式必须满足：**不产生真实副作用**（不录音、不发网络、不写生产数据）、可重复、语言可注入。
- demo/seed 必须由**专用 launch flag** 显式启用；普通 Debug/Release 不得自动播种。若当前实现是 `#if DEBUG` 无条件注入，按阻塞项处理，先改成显式 flag + 独立 store 再抓图。

### 1.3 数据/seed

- 演示数据来源（代码内置、fixture、容器文件、迁移）；
- 注入时机（首启/每次启动/启动参数）；幂等性；清除方式；
- 是否有显式 demo launch flag；是否与真实 store 隔离（独立 container / in-memory）；Release 是否仍打包 demo fixture；
- 每格需要哪条数据；不同语言是否必须进入不同 session（常见！）；
- 是否污染其他格（录音产生新条目、设置页状态残留）。

### 1.4 语言注入

- 项目实际用哪种机制：`-AppleLanguages`/`-AppleLocale`、fastlane snapshot 的缓存文件、项目自身 locale 开关。
- 必须验证 **第一张** 的语言与目标 session；不能跑完整套图后才发现整批英文。
- 语言码映射：项目 UI 码 ↔ 抓图码 ↔ ASC 码，来自合同 `locales.map`，不要猜。

### 1.5 截图机制

- XCUITest screenshot / `simctl io` / `duoctl screenshot` / 外部 capture；
- 折叠设备是否双屏（主屏可能取到外屏/黑图）；
- 截图是否需要 host 侧循环抓帧 + 测试时间戳映射；原始帧如何清理；
- 输出目录、文件前缀、命名规则由项目 contract/listing 决定。

### 1.6 每格六问

逐格填写：

| 问题 | 证据 |
|---|---|
| 哪一屏（类/identifier） | |
| 怎么到（导航/flag） | |
| 初始状态（引导/权限/数据） | |
| 注入什么数据/样式/语言 | |
| 用什么拍、输出到哪 | |
| `expect` 的具体判据 | |

## 2. 发现结果的落点

写入项目：
- `asc-workspace/capture-plan.md`（推荐）或等价文件；
- `listing.json` 的 `slides[].scene/expect`；
- 项目适配代码（测试、demo hook、seed）；
- 失败/限制写 `known-issues.md` 或 `reports/`。

**不要写进技能 references。**

## 3. 发现阶段的禁止项

- 禁止复制另一个项目的 lane/test/命令；
- 禁止只凭截图文案推断 UI；
- 禁止跳过“首图语言/画面验证”直接全量；
- 发现文案与 UI 不一致时，先改项目文案或拍摄方案，再继续。

## 4. 何时算发现完成

- 每格六问都能指向具体代码/文件；
- 有一张真实首图证明语言、session、内/外屏、方向都正确；
- 失败路径明确（缺格/权限/黑屏/设置页）且测试会非零退出，不静默跳过。

未满足则回到 P1，不进入 P3/P4。

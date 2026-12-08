# 技能 / 模型 / 项目：职责边界与阶段契约

> 这是本技能的总架构。**先读这一份，再读其他 reference。**
> 核心一句话：**技能规定“做什么、何时做、如何验收”；模型分析项目后决定“怎么做、用什么命令、注入什么数据”；项目保存所有项目特有的事实与操作。**

## 0. 为什么必须分开

截图流水线里有两类知识：

| 类型 | 例子 | 归属 |
|---|---|---|
| 过程知识 | 必须先过文案门；每区先拍第一张验语言；尺寸/张数/跨区 md5 怎么验；什么算未验收 | **技能** |
| 项目知识 | 哪个测试方法拍哪一格；Demo 数据怎么注入；某屏用哪个 launch flag；快照命令是什么；某文案和竖屏 UI 是否一致 | **项目** |
| 执行知识 | 读哪个 Swift 文件、哪个 UI identifier、怎么改测试、怎么驱动 demo 模式 | **模型（读项目代码后产生）** |

把项目知识写进技能，会让技能绑死在一个 App 上；换项目时模型会照抄旧命令，或者技能里的“标准操作”和真实工程不一致。**独立分发的前提是：技能里不出现任何项目的名字、路径、lane、测试方法、UI 文案。**

## 1. 三层责任

### 技能（Skill）

只拥有：
- 阶段顺序与阻塞门（不通过不得进入下一阶段）；
- 数据契约与 schema（contract/listing/locale/capture plan/acceptance）；
- 通用原语：`contract.py`、`locale_plan.py`、`verify_shots.py`、`inject_screenshots.py`、`stage_beautified.sh`、`publish_asc.sh`、折叠设备姿态等；
- 验收判据：机械门（schema/张数/尺寸/语言/跨区差异/mtime/上传 dry-run）+ 要求模型提交内容验收证据；
- 失败时的停止点：宁可不跑，不允许静默跳过。

技能**不得**拥有：
- 具体项目的 capture 命令、lane 名、测试类/方法名、seed 脚本路径；
- 具体项目的 UI 文案/布局断言（这些来自项目 listing 的 `expect`）；
- “某个项目必须用某个 demo 数据/某条测试线”的规则；
- 项目的临时排障结论（放在项目 `reports/` 或 `known-issues`）。

### 模型（Model）

在每个阶段做项目分析与执行：
- 读项目代码，回答“这一格画面是什么、怎么到达、需要什么状态/数据、怎么判断拍对了”；
- 把答案写进项目工作区（`capture-plan`、listing `expect`、项目测试/适配代码）；
- 执行项目自己的命令；先拍第一张验语言/画面，再跑完整套图；
- 逐张对照 `expect` 做内容验收，记录证据；
- 发现文案与真实 UI 不一致时，改项目文案或改拍摄方案，**不去改技能**。

### 项目（Project）

在 `<App>/asc-workspace/` 保存：
- `asc-contract.json`：设备、命令、路径、语言、隔离；
- `listing.json`：故事板、文案、每格 `expect`；
- `capture-plan.md`（建议）：每格的屏幕/路径/状态/数据/拍摄方式/验收证据；
- 项目自己的测试/适配代码（UI test、demo/seed hook、launch flags）；
- `reports/`、`review/`、`known-issues.md`：项目特定排障结论和运行证据。

## 2. 阶段表（技能 → 模型 → 验收）

| 阶段 | 技能必须做 | 模型必须做 | 产物 | 技能验收 |
|---|---|---|---|---|
| P0 环境 | 跑环境体检；确认 Xcode/simulator/asc/editor 依赖 | 报项目路径与目标平台 | 环境报告 | 缺依赖即停 |
| P1 项目发现 | 给出发现清单；要求所有格子有来源证据 | 读 App 入口/导航/UI 测试/launch flags/demo/seed/语言注入/截图机制 | `capture-plan` + 代码证据 | 每格必须有“怎么到、什么状态、怎么判对”；缺一不可开拍 |
| P2 故事板/文案 | 校验 listing schema、文案门、语言计划 | 根据真实竖/横屏 UI 写/改文案与 `expect`；不一致必须改文案或改拍摄方案 | `listing.json`、locale plan | 文案与 `expect` 不得与 UI 结构冲突；冲突即阻塞 |
| P3 拍摄适配 | 给 contract 的 commands 契约；提供通用原语 | 写/改项目 UI 测试、demo 模式、seed、host capture 等**项目适配层** | 项目代码/命令 | `commands.capture` 可重复、无手工步骤、失败非零退出 |
| P4 执行 | 强制“先第一张，验语言/画面，再全量”；每区门禁 | 逐区跑；先第一张确认；全量后再收货 | 原始抓图、首图证据 | 语言/目标 session/尺寸对才允许全量；不通过即停 |
| P5 内容验收 | 机械门（张数/尺寸/mtime/跨区 md5/语言目录） | 逐张对照每格 `expect` 看内容；记录证据与结论 | `review/acceptance-<date>.md` | 机械门 + 内容验收都过；缺一张/错画面/静默跳过 = 阻塞 |
| P6 美化/发布 | inject/stage/publish 原语；dry-run 门 | 校验注入映射、DOM/视觉；确认 dry-run | staging 图、dry-run 计划 | 未验收不得真推 ASC |

> 阶段不可跳；P4 之前不允许“先跑一遍看看”，P5 之前不允许“先进编辑器再说”，P6 之前不允许真上传。

## 2.5 运行模式：默认 headless

- 自动化只走 `xcrun simctl boot <udid>` + `xcrun simctl bootstatus <udid> -b`，**不要 `open -a Simulator`**；
- 截图/姿态/测试全部通过 `simctl`、`duoctl`、`xcodebuild` 驱动，不依赖 Simulator/Device Hub 窗口；
- GUI（Xcode 27 的 Device Hub）只用于人工排障/手动摆姿，不作为流水线依赖；
- 任何依赖“窗口可见/前台”的步骤都视为不适配，必须在 P3 改成 headless 路径；
- CI/远程机器没有窗口服务器时，流程必须同样成立。

> 为什么：`simctl boot` 本来就是 headless；打开 GUI 会引入窗口焦点、渲染和人工状态，
> 让抓图不可重复。稳定后应固定 headless，GUI 只是可选调试工具。


对 `slides[]` 的每一格，模型必须写清楚：

1. **哪一屏**：屏幕/视图的类名或稳定 identifier（不是“主界面”这种模糊描述）。
2. **怎么到**：从冷启动到该画面的确定性路径（导航、点击、launch flag、深链）。
3. **初始状态**：登录/引导/权限/数据库/网络/演示数据的状态；必须可重复。
4. **数据/样式**：需要哪条 demo 数据、哪个语言、哪个主题/字号；如何注入；是否会污染其他格。
5. **怎么拍**：UI test/lane/直调 xcodebuild/host capture；输出目录与文件命名；为什么不会黑屏/截错屏。
6. **怎么判对**：这格 `expect` 的具体判据（画面里应出现/不应出现什么；语言；横向/纵向；不能是设置页等）。

任何一项答不出来，就不具备开拍条件；先读代码，不要猜。

## 4. 验收必须分两层

### 机械验收（技能）

- 张数、尺寸、mtime、跨区 md5、语言目录；
- listing/contract/locale 一致性；
- inject 的映射/覆盖保护；
- ASC validate / plan / dry-run。

### 内容验收（模型 + 技能要求）

`expect` 是**内容判据**，不是装饰：每格必须逐张看，记录“看到了什么”。
模型要把验收写进 `review/acceptance-<date>.md`，至少包含：

```
slide: 06-recording
file: .../06-recording.png
expect: 录音浮层处于录制态；不是设置页/更多页
observed: 计时器 + 边缘环 + 波形；无设置页
verdict: PASS
evidence: 截图路径 / 关键可见元素
```

技能验收时检查：每格都有 PASS；没有“看起来还行”；没有缺格；没有用备份帧冒充目标格。

## 5. 项目发现协议（技能要求模型执行）

读项目时按顺序：

1. 找 App 入口和主流程；找 UI 测试 target 与截图测试方法；
2. 找 launch flags / launch arguments / debug menu / demo hooks；
3. 找 seed/demo 数据注入与清除机制；确认幂等、可重复；
4. 找语言注入方式（`-AppleLanguages`/fastlane cache/项目自己的 locale 机制）；
5. 找截图输出机制（XCUITest screenshot、host `simctl`/`duoctl`、外部 capture）与已知黑屏/错屏；
6. 找每格对应的稳定 identifier、文案 key、`expect`；
7. 把结论写进项目 `capture-plan.md`，**只写项目事实**；
8. 按 `commands.capture` 实际跑第一张，验证语言和画面，再全量。

详细清单见 [project-discovery.md](project-discovery.md)，适配层契约见 [capture-adapter.md](capture-adapter.md)，验收模板见 [acceptance.md](acceptance.md)。

## 6. 文案/画面不一致的处理规则

如果 `listing.slides[].title/caption/expect` 描述的结构（左右分栏、并排、某控件）在目标设备/方向下已经不存在：

- **优先改文案和 `expect`**，使其描述真实画面；
- 或者**改拍摄方案**（换方向/设备/布局），但必须在 `capture-plan` 说明为什么且不破坏其他格；
- 不允许“图不改、文案不改、验收写 PASS”。

投影到本技能：这是**项目 P2 的模型职责**，不是技能引用里能预先写死的规则。

## 7. 技能发布前的自检（独立分发门槛）

- `grep` 技能仓库：不得出现项目名、bundle id、项目专属 lane/test 方法/路径/文案；
- references 只能包含过程知识、schema、模板、通用失败模式；
- 任何“项目怎么操作”的例子必须明确标为**示例，不是命令**，且不得作为验收依据；
- 技能脚本对任意项目只依赖 contract/listing 和通用输入；
- 新项目接入必须从 P1 重新发现，不得复制另一个项目的 capture 命令。

## 8. 参考文档索引

- 项目发现：`project-discovery.md`
- 抓图适配：`capture-adapter.md`
- 验收：`acceptance.md`
- 通用失败模式：`failure-patterns.md`
- 合同/语言/清单：`contract.md`、`locale-plan.md`、`listing-and-devices.md`
- 设备：`foldable-and-multishot.md`
- 注入/编辑器：`inject-and-engine.md`、`editor-runtime.md`
- 发布：`publish-asc.md`
- 环境/边界：`setup-guide.md`、`git-boundary.md`

> 项目特定知识（实测卡点、旧 runbook、旧 demo builder）已移出技能仓库，保存在项目侧或开发分析区，不再随技能分发。

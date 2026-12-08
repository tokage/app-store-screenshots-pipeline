# 抓图适配层契约（项目实现，技能验收）

技能不规定项目用什么 lane/测试/脚本；只规定**适配层必须满足的契约**。模型读项目代码后实现，技能按契约验收。

## 1. 输入

- `asc-contract.json` 的 `commands.capture`（以及可选 `commands.pose/seed/install/clean`）；
- `listing.json` 的 slides：`source/slug/scene/expect`；
- 设备档案（像素、udidFile、foldable、内屏竖屏物理方向等）；
- 语言计划（capture/editor/ASC 码与 map）。

## 2. 必须满足

1. **确定性**：冷启动 + 同一输入可复现；不依赖手工点击/已存在的 App 状态。
2. **单格可定位**：每个 slide 有稳定命名/输出；缺格必须非零退出，不能静默跳过。
3. **每区一门**：一个 locale 失败即停；不链式跑后续语言。
4. **首图验证**：每 locale 先拍第一张，确认语言 + 目标 session + 内屏/方向，再跑全量。
5. **语言正确**：检查 App 实际语言（`-AppleLanguages`/缓存），不能只看环境变量。
6. **数据可清理且必须显式开启**：seed/demo 不污染后续格；录音/权限等副作用必须被 demo 模式替代或明确清理。demo/seed 必须由**专用 launch flag** 显式启用，普通 Debug/Release 不得自动播种或清真实 store；截图数据应使用独立容器（优先内存 store），Release 包不得包含 demo fixture。
7. **截图有效**：黑图、外屏、设置页冒充目标格都算失败；折叠设备按设备文档处理 host capture。
7.5 **headless 可运行**：只依赖 `simctl/duoctl/xcodebuild`；不得要求 Simulator/Device Hub 窗口
   或窗口焦点；没有窗口服务器的 CI 也必须能跑。
8. **输出契约**：目录/前缀/尺寸/张数供 `verify_shots.py` 和 `inject_screenshots.py` 直接消费。
9. **失败可诊断**：日志/原始帧/失败截图保留在项目 `review/` 或临时目录，成功时自动清理原始帧。

## 3. 技能提供什么、不提供什么

技能提供：
- contract/listing/locale schema 与校验；
- `verify_shots`、`inject`、`stage`、`publish` 原语；
- 折叠设备姿态/语言/尺寸等通用规则；
- 验收清单与阻塞门。

技能不提供：
- 项目 capture lane/测试实现；
- demo/seed 代码；
- 项目文案/画面结构；
- 项目专属失败处理。

## 4. 适配层建议形态

任选其一，但必须由项目 contract 声明：
- UI 测试 + fastlane lane；
- 直调 `xcodebuild test` 的脚本；
- 外部驱动（host capture）+ 测试同步；
- 其他项目已有机制。

若 UI 测试截图不可用（黑屏/错屏），适配层负责：
- 主机抓帧、时间戳映射、只保留选中的格；
- 成功自动清理原始帧；失败保留有限证据。

## 5. 验收

- 冷启动跑一次 `commands.capture`，每 locale 先首图后全量；
- `verify_shots` 机械门通过；
- 模型逐格内容验收通过（见 acceptance.md）；
- 失败用例必须真的失败（缺一格/错语言/设置页），不得静默通过。

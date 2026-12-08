# 验收：机械门 + 内容门

技能只替模型做机械验收；**内容验收必须由模型逐张做并留证据**。两者都过才算完成。

## 1. 机械验收（技能）

| 检查 | 工具 |
|---|---|
| contract/listing/locale 一致 | `contract.py validate`、`locale_plan.py` |
| 文案材料齐备 | `preflight_listing.py` |
| 张数/尺寸/mtime/跨区 md5 | `verify_shots.py --locales ...` |
| 注入映射/覆盖保护 | `inject_screenshots.py --dry-run` |
| 编辑器构建 | 项目命令（如 `bun run build`） |
| 上传前计划 | `stage_beautified.sh` / `publish_asc.sh` 的 dry-run |

## 2. 内容验收（模型）

逐张对照 listing `slides[].expect`，记录：
- 文件路径；
- 画面实际内容/关键元素；
- 语言、session、方向、内/外屏；
- 是否出现禁止项（设置页冒充录音、黑图、外屏、空态、错误 session）；
- PASS/FAIL 与证据。

模板：

```
# acceptance-<date>
| slide | file | expect | observed | verdict |
|---|---|---|---|---|
| 01-main-list | ... | 主列表非空、竖屏 | 会话行可见 | PASS |
| 06-recording | ... | 录音浮层；不是设置页 | 计时器+波形+停止钮 | PASS |
...
签字：模型；时间
```

## 3. 标题不压图（`device-bottom` 类布局，导出后抽检）

长文案（德/法/葡最狠）在固定高度的标题框里折行，溢出后因 `caption` 的 z-index 高于
`device`，会**印在截图上**。编译器不会报，`verify_shots.py` 只看原始图也看不到。
两端各有防线：

- **源头**：`fitCaptionEl` 在导出前把字号二分到放得下（见 `references/editor-runtime.md` 第 3 节）。
- **抽检**：导出后用像素量一次「标题墨迹底」与「设备顶」的间距。

```bash
python3 scripts/verify_caption_clearance.py <导出目录或若干图片> \
  --device-top-ratio 0.248          # 该布局的设备顶占画面高度比例
```

判据：`gap > 0` 且不低于 `--min-clearance-ratio`（默认 0.5% 高度）。`overlap` = 标题已进入设备区，FAIL。

**比例怎么来（一次，之后整批复用）**：先 `--detect` 让它给候选行，用图看一眼确认，
把比例固定下来写进当次 runbook。设备顶是设计常量（同一布局/同一画布尺寸下不变），
**不要每张都重新猜**：`--detect` 的启发式在 `two-devices` / `hero` 布局上会误判，
所以它只输出 `detected`（线索），永不给 pass/fail。

**适用范围要分清**：「标题必须在设备之上」只对 `device-bottom` 成立。`device-top` /
`hero` / `two-devices` 里标题本来就在设备下方或旁边，对这些图跑重叠判定没有意义——
脚本因此要求显式给坐标，不给就报错退出（`need-ratio`，exit 2）。

## 4. 阻塞规则

- 缺格、错语言、错 session、设置页冒充、黑图、外屏、文案与画面结构不符 → **FAIL，停止后续阶段**；
- 不允许用备份帧替代目标格；
- 不允许“机械门通过但内容没看”；
- 未写 acceptance 不得进 P6。

## 5. 首图门（强制）

每个 locale 抓图前：
1. 写入该 locale 的语言注入（项目机制）；
2. 只拍第一张；
3. 模型确认语言 + 目标 session + 内屏/方向；
4. 才允许全量。

首图不对，不要“全量跑完再筛”。

---
name: app-store-screenshots-pipeline
description: End-to-end App Store screenshot and listing pipeline for iOS projects. Reads the listing from the project's own docs, captures frameless screenshots with fastlane across every locale and device (foldables included), gates the output by count, size, mtime and cross-locale pixels, injects them into the bundled Next.js beautify editor, proves the running editor in a real browser, exports, stages the upload tree, then pushes screenshots and metadata to App Store Connect and verifies by read-back. Absorbs the retired ios-fastlane-screenshots skill. 触发：跑截图流水线、给这个 App 出商店图、准备 App Store 截图、配 fastlane 多语言多设备截图、snapshot 抓图加框、更新商店页文案与更新说明。
version: 2.3.0
agent_created: true
---

# App Store 截图文案流水线（端到端）

从「项目代码」到「App Store 上真的换了图、换了文案」的一条链路。六个阶段，
每个阶段末尾有一道门；门不过就停，不进下一阶段。

| 阶段 | 干什么 | 门 |
|---|---|---|
| 0 | 读依赖与设备档案 | `check_environment.py` 不是 `needs_setup`；设备档案齐全 |
| 1 | 抓无框截图（每语言 × 每设备） | `verify_shots.py` 四门全过 |
| 2 | 注入 + 起美化工程 | `inject_screenshots.py` 四门全过 |
| 3 | 编辑器可用（真的能渲染） | 真浏览器 DOM 里无运行时错误、有真实文案 |
| 4 | 导出并整理成 ASC 上传树 | `stage_beautified.sh` 四门全过 |
| 5 | 推截图 + 推文案 | `asc` 回读逐张/逐字段一致 |

> **贯穿全程的不变量：一个语言区是一笔事务。** 跑完一个区的所有格 → 验这个区 →
> 再进下一个区。批量循环在某个区失败后继续往下跑，会把一次失败变成 N 次排查。

> **职责边界（先读 [references/architecture.md](references/architecture.md)）：**
> **技能**规定阶段、契约、门与验收；**模型**读项目代码后决定“怎么拍、用什么测试/lane、
> 注入什么 demo 数据、怎么写文案”；**项目**（`asc-workspace/`）保存所有项目特有事实与操作。
> 技能仓库不保存任何项目的 lane/test/命令/文案；换项目必须从项目发现重新开始，禁止照抄。

## 何时用

「准备 App Store 截图」「跑截图流水线」「给这个 App 出商店图」「更新商店页文案」，
以及任何需要「改完 UI → 商店页看到变化」的场合。

技能装在用户级，任何项目都能调；每个项目自己生成 `<app-root>/app-store-screenshots/`。

## 阶段 0 — 依赖与设备档案

**运行模式固定 headless**：自动化只用 `xcrun simctl boot`/`bootstatus`，不打开 Simulator/Device Hub；
GUI 只用于人工排障。没有窗口服务器也必须能跑。

先体检，不要凭记忆判断环境：

```bash
python3 scripts/check_environment.py --app-root .
```

四态路由（`ready` / `partial` / `needs_setup` / `unavailable`）与逐项配置见
[references/setup-guide.md](references/setup-guide.md)。只读体检，不启动模拟器。

然后确认设备档案存在（没有就从 `resources/device-profiles.example.json` 拷一份到
`fastlane/device-profiles.json` 再改值）：

```bash
bash scripts/device_profile.sh --list
# v2 项目：设备档案在 asc-workspace/device-profiles.json；上面脚本会自动回退到它
```

**设备身份只有一个出口。** 一台设备同时决定九个值：模拟器类型、runtime、ASC 槽、
允许像素、原始截图目录、种子库目录、美化工程的 device 键、导出尺寸目录、是否折叠。
这九个值散落在 init / shoot / use_store / Snapfile / Fastfile / 上传脚本里各写一遍时，
加第二台设备必然漏改一处——**而漏改的表现不是报错，是静默抓错设备或静默抓到外屏尺寸**，
要等商店页上线才发现。所以任何脚本、配置都不许再写死设备名，一律：

```bash
eval "$(bash scripts/device_profile.sh --export <profile>)"
# DEV_ASC_TYPE / DEV_PIXELS / DEV_SHOTS_DIR / DEV_EDITOR_DEVICE / DEV_EXPORT_SIZE / DEV_FOLDABLE …
```

档案格式、字段含义、多设备四条硬约定见
[references/listing-and-devices.md](references/listing-and-devices.md)。

**项目事实优先读合同。** 项目里若有 `fastlane/asc-contract.json`，appId、要发布的版本、
scheme、ASC 元数据根与布局、语言三套映射、格数、抓图/姿态/安装命令与已知坑都从合同取，
不要再现场推断。没有就先只读生成草稿、逐条确认后再入库（草稿只打印，不写 App 项目）：

```bash
python3 scripts/contract.py draft --app-root <app-root> --sources
python3 scripts/contract.py validate --contract fastlane/asc-contract.json
```

**语言先跑计划，再动其他阶段。** App 支持语言从 xcstrings/lproj/knownRegions 读，
商店语言从 ASC 元数据读，交付语言 = 两者交集；UI 有、商店没有的语言必须写进 `excluded`，
不许静默丢：

```bash
python3 scripts/locale_plan.py --app-root <app-root>          # 只看
python3 scripts/locale_plan.py --app-root <app-root> --write  # 写合同+listing
```

字段、归属、传播规则见 [references/contract.md](references/contract.md) 与
[references/locale-plan.md](references/locale-plan.md)。
合同缺 `devices.active` / `app.version` / `listing.json` / 格数不一致时，**由技能在运行时问用户**
（问题清单见该 reference §四），不要替用户猜。
新项目统一写 `asc-workspace/`（合同用 `workspace` 块，`src/` 走补丁包）；老项目保持
`paths` 现状，迁移用 `scripts/migrate_workspace.py`（默认 dry-run）。

**设备只创建一次。** `simctl create` 不查重，每次无脑建会让机器堆出十几台同名设备
（每台 1–3 GB）和一串 `Clone N` 克隆体，最后 CoreSimulator 越跑越慢甚至挂住。
绑定由 `scripts/init_simulator.sh` 保证：先读档案的 `udidFile`，那台还活着就直接用；
没命中再**按规格**（`simType` + `runtime`）找同规格设备复用；都没有才建，建完立刻落盘。

```bash
bash scripts/init_simulator.sh <profile> --plan    # 先看会做什么
bash scripts/init_simulator.sh <profile>           # 复用/首次创建 + 重置 + 启动
bash scripts/init_simulator.sh <profile> --prune   # 清掉本档案名下多余设备与克隆体
```

**按规格查重，不按名字**：`name` 只是标签，设备的物理身份是 `(simType, runtime)`。
按名字查重会让每个项目各建一套，N 个项目就是 2N 台同规格设备——这才是膨胀的根源。

共享一台的前提是串行 + 每次 erase（脚本默认就做）。命中的设备若正 `Booted` 且不是本档案
那台，脚本 `exit 3` 拒绝接管（可能别人正跑着），确认要才加 `--take-over`。要并行用
`simctl clone`，不要建独立设备。

**门**：体检结果能支撑「抓图 + 美化」；`device_profile.sh --list` 能列出目标设备；
`init_simulator.sh --plan` 显示的是「复用」而不是「首次创建」（除第一轮外）。
不满足就先修环境或降级（缺什么跳什么，跳过的门必须标「未验证」）。

> 模拟器管理界面在 Xcode 26 起叫 **Device Hub**（`open -a DeviceHub`），
> 不再叫 Devices and Simulators。日常不需要开它，设备一律由脚本建。

## 阶段 1 — 抓无框截图

### 门 0（BLOCKING）：两份材料没落位，不许开拍

先把两样东西的**位置**指清楚。缺任何一项就停下来问用户 —— **没有截图场景文案时，
不许启动任何抓图命令**（不许 `xcodebuild test`、不许 shoot lane、不许 `simctl` 摆姿态）。

| 材料 | 是什么 | 位置 | 判据 |
|---|---|---|---|
| 截图场景文案 | 每格拍哪个界面、图上写什么字、应该看到什么 | `listing.json` 的 `slides`；原文在 `sources.slides` 指的分镜文档 | 每格 `slug/scene/title/caption/expect` 非空 |
| 最新版 ASC 元数据 | **要发布的那个版本**的 whatsNew / promotionalText | 编辑源在 `asc-metadata/metadata/<ASC 码>/`；推送物在 `canonical/version/<ver>/`；`sources.releaseNotes` 指它 | 该版本目录存在，且每个语言区有稿 |

```bash
python3 scripts/preflight_listing.py --listing listing.json \
  --metadata-root asc-metadata --version "$VERSION"
```

`exit 1` = 不放行。输出会把阻塞项分两段：**必须补**（slug 重复、格数不符这类写错）
与**必须问**（文案缺失、路径不存在、这版还没稿）—— 后者只能由用户答复。

缺了就问，问法固定三选一：

- **A 给路径**：分镜文档在哪 / 本版更新说明在哪 → 按它填进 `listing.json`，再跑一次门
- **B 授权起草**：按 App 现状写草稿，**逐条**给用户确认，确认后才开拍
- **C 沿用线上**：先 `asc screenshots list` 看线上既有套装逐张反推分镜；更新说明用
  `asc metadata pull` 拉本版或上一版原文作基线

> 「最新版」= **要发布的那个 version**，不是随手一个 live 快照。新建版本**不继承**
> `whatsNew` 与 `promotionalText`，所以版本目录不存在本身就意味着"这版文案还没稿"，
> 必须问，不能默认沿用上一版。
> 完整契约与询问模板见 [references/listing-and-devices.md](references/listing-and-devices.md)。

⛔ 四不许：**自己编文案** / **留 `TODO` 占位开拍** / **说「先拍着文案后补」** /
**用上一版文案却不声明版本**。美化阶段每一格都要显示文字，后补等于重导一遍；
更糟的是文案决定构图意图，场景一开始就可能选错。

> **项目发现与适配**：先按 [references/project-discovery.md](references/project-discovery.md)
> 逐格回答“哪一屏、怎么到、初始状态、注入什么、怎么拍、怎么判对”，把结果写进项目
> `capture-plan` 与 `listing.slides[].expect`；适配层契约见
> [references/capture-adapter.md](references/capture-adapter.md)。
> **不许跳步**：判据不过就停在原地，跳过的步必须记成"未验证"，不许写成"通过"。
> 下面的 1–5 是**决策与门**；具体命令由模型读项目代码后产生，技能不提供。

1. **对照线上现状**，看现在是什么，再决定这轮改哪儿：

   ```bash
   asc screenshots list --app "$APP_ID" --version "$VERSION" --output table
   asc screenshots list --app "$APP_ID" --version "$VERSION" --locale zh-Hans --output table
   ```

   输出 `Set ID / Display Type / Screenshot ID / File Name / File Size / State`。
   常见发现：线上本来就有 6 张、只想换其中一张 —— 那就别整批重传。

2. **把场景文案落成 `listing.json` 的 `slides`**（门 0 要求它存在，这一步是把
   分镜文档里的原文搬进 JSON）：

   ```jsonc
   "slides": [
     { "index": 1, "slug": "01-on-today", "scene": "首页-当天", "title": "…", "caption": "…",
       "expect": "有照片，且能看到年份分组" }
   ]
   ```

   `slug` 必须与后面 `inject_screenshots.py --slugs` 一字不差；`title` / `caption` 是
   美化稿上真正显示的字，不是内部说明。写完**重跑门 0**，绿了才进第 3 步。

3. 抓图用**项目自己的**命令（`asc-contract.json` 的 `commands.capture`）。
   lane/test/脚本、语言/设备参数、demo 数据、并发策略都由模型读项目代码后决定，
   写进项目 `capture-plan`；技能只提供设备/语言/验收原语。
   适配层必须满足 [references/capture-adapter.md](references/capture-adapter.md) 的契约：
   确定性、单格可定位、缺格非零退出、每区先首图验语言、失败即停、成功自动清理原始帧。

4. 折叠设备先摆姿态，再启动 UI 测试。**姿态是独占操作、只允许一个入口**：
   合同 `commands.captureManagesPose=true` 时，抓图命令（lane）已经摆过姿态，**不要再单独执行
   `commands.pose`**；`duo_pose.sh` 内部有独占锁、目标复检与跨进程 10s 冷却，多个入口同时调用
   也只有第一个会真正 rotate。

   ```bash
   bash scripts/duo_pose.sh <profile>    # 非折叠档案静默跳过，可直接无条件调用
   ```

   目标姿态固定为**内屏 + 竖置**。它做四件手工做不可靠的事：展开内屏 → **读方向**
   → 竖置直接用；非竖置**每次 rotate 后等姿态稳定（方向离开旧值、像素一致、连续两次一致），
   不符合预期才发下一次（最多 2 次，到上限停止）** → 校验 `inner + portrait`
   → **真抓一张探针图比像素**。⛔ 已在竖置时一次都不转 —— 第二下会把画面转回去，
   而 duoctl 每次都返回成功。`duoctl state` 已报新姿态但画面还在旧姿态是常态，判定必须以像素为准。
   时序细节与半折布局约束见 [references/foldable-and-multishot.md](references/foldable-and-multishot.md)。

5. **门：收货门。**

   ```bash
   python3 scripts/verify_shots.py \
     --root "$DEV_SHOTS_DIR" --pattern "<前缀>-*.png" \
     --locales "$DEV_CAPTURE_LOCALES" \
     --expect-size "${DEV_PIXELS%% *}" --expect-count 6 \
     --since "$RUN_STARTED_AT"
   ```

   四类判据一次判死，不需要人眼看图：**张数**（少一张 = 某个分支没进）、
   **尺寸**（抓错设备的唯一症状）、**mtime**（同尺寸的旧文件）、
   **跨区 md5 互异**（切了语言但没真生效，九区一模一样）。
   有区不合格就停，不要"先跑完再一起看"。

抓图阶段反复出现的**失败模式**（权限弹窗、语言缓存、静默少格、折叠设备黑屏/外屏、
旧二进制）见 [references/failure-patterns.md](references/failure-patterns.md)；
具体项目的卡点写在项目 `reports/`，不要塞回技能。

## 阶段 2 — 注入与美化工程

1. 目标 `<app-root>/app-store-screenshots/`。不存在就从
   `resources/template/app-store-screenshots/` 拷一份进去，并写 `.gitignore`
   （边界见 [references/git-boundary.md](references/git-boundary.md)）。
2. `listing.json` → `app-store-screenshots/app-store-screenshots.json`。
   **非目标设备要显式写成 `[]`**，不要省略：引擎是 `{...defaults, ...yours}` 合并，
   省略的设备会带着 starter 幻灯片回来，指向不存在的图片。
3. 注入（不要用 `cp`）：

   ```bash
   python3 scripts/inject_screenshots.py \
     --scaffold app-store-screenshots \
     --src "$DEV_SHOTS_DIR" --device "$DEV_EDITOR_DEVICE" \
     --slugs 01-on-today,02-journey-map,03-journey-home,04-memory,05-poster,06-photo-detail \
     --src-pattern "<前缀>-{slug}.png" \
     --expect-size "${DEV_PIXELS%% *}" --dry-run
   ```

   四道门：**张数**、**尺寸**、**跨区同格尺寸一致**（防"一半内屏一半外屏"）、
   **覆盖保护**（目标已存在且像素不同，必须显式 `--force`）。
   `--slugs` 必须与 `listing.json` 的 `slides[].slug` 完全一致，文案也从 `slides` 灌进去——
   **不要临场编**，图和文案会各走各的，等上传完才发现对不上。

4. **非破坏性重入**：`app-store-screenshots.json` 已存在时**绝不覆盖**。
   只有用户明确说"只刷新图"时才只重拷图片，手工排版全部保留。

5. **模板新鲜度 + 补丁审计门（v2 工作区）**：`editor/src` 是模板的副本，本地改动全在
   `editor/patches/`。模板 `src/` 更新后，**不要手拷 `src`**；先按 workspace 升级：

   ```bash
   # 在技能仓库根执行；默认 dry-run，只打印 hash/patch/备份位置
   python3 scripts/update_template.py --app-root <app-root>
   python3 scripts/update_template.py --app-root <app-root> --confirm
   ```

   脚本会把旧 patch 应用到新模板、跑审计、备份 `editor/src`，再重生成
   `0001-local-src.patch` 与 `TEMPLATE_VERSION`。有冲突/`.rej`/`[BLOCKING]` 会中止，
   `editor/src` 不变。多个项目可重复传 `--app-root`；legacy scaffold 先跑
   `migrate_workspace.py`。**遇到 `.rej` 不要逐条塞回**：旧 patch 可能把旧模板退版
   （`LocalizedText`→`string`、删 `pickScreenshot`、砍 watch 尺寸）编码成删除；
   按 [references/git-boundary.md](references/git-boundary.md) 的「patch 冲突：三路合并」
   只保留真正的本地功能。

   然后强制校验模板 hash 并审计能力删除：

   ```bash
   python3 scripts/audit_editor_patch.py --fail-on-drift   # 在 asc-workspace/ 下执行
   ```

   `[BLOCKING]` = 某个 export 被删且补丁里再没定义回来，**必须停下**：要么把能力补回
   `src/`，要么 `--allow <名称>` 显式豁免并写进 `editor/patches/NOTES.md`。
   `[DRIFT]` = `TEMPLATE_VERSION` 的 `src_sha256` 不是当前模板，说明模板已变而项目未升级。
   这一步存在的唯一原因：`diff -ruN 模板 src` 里「模板升级」与「本地退版」长得完全一样，
   已经发生过两次「本地编辑器比模板弱」而无人发现（`pickScreenshot` 整个消失、
   `LocalizedText` 退化成 `string`）。细节见
   [references/git-boundary.md](references/git-boundary.md) 的「补丁方向陷阱」与
   「升级其他项目到最新模板」。

   **门**：审计无 BLOCKING、无 DRIFT；升级/构建后重开编辑器，全量重导并重跑门 3/4。

## 阶段 3 — 编辑器跑起来

```bash
cd asc-workspace/editor && bun install && bun run dev
# v2：先写 editor/.env.local 或启动时带 NEXT_PUBLIC_ASC_PROJECT_ID=<projectId>
# 老项目路径是 app-store-screenshots/；没有 bun 用 npm install && npm run dev
```

**`curl` 返回 200 不是证据。** 渲染发生在客户端，水合阶段崩掉的页面照样回 200。
必须用真浏览器看 DOM：

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --virtual-time-budget=8000 --dump-dom \
  http://127.0.0.1:3000/ > "$TMPDIR/dom.html"
grep -cEi "Unhandled Runtime Error|TypeError|Application error" "$TMPDIR/dom.html"  # 必须 0
grep -c "<某一格的真实文案>" "$TMPDIR/dom.html"                                    # 必须 >0
```

DOM 几十 MB 属正常：画布把每张 PNG 内联成 `data:` URI。

起不来 / 白屏 / 整页报错这三类占了全部故障，都在
[references/editor-runtime.md](references/editor-runtime.md)：`next dev` 被沙箱拦住
删除 `.next` 而 2 秒退出、`raw.startsWith is not a function` 这类跨脚手架共享
localStorage 导致的水合崩溃、以及"验证服务器活着"的正确姿势。

**门**：真浏览器 DOM 里运行时错误 0 且真实文案 >0。这两条都过了才交给人微调。
微调是反复的，交出去之后用户随时可以重开地址，改动持久化在 JSON 里。

**模板里已有的事，不要另起方案：**

- **标题自适应**：模板的 `Caption` 把字号挂在 `--cap` 变量上，导出前对即将被截图的
  DOM 节点跑 `fitCaptionsIn()` 二分到放得下。⛔ 不要改成 `transform: scale()`——
  `modern-screenshot` 克隆 DOM 时会丢掉 transform，屏幕看着小了、成品仍是原字号并压住截图。
- **iPad 边框**：由 CSS 绘制（`SIDE = 4` / `TOP = 3.2`），不是 `ipad-mockup.png`。
  那份样机黑边 146px（8.2%），加框后明显比 iPhone 宽并侵入截图。
  事故分析与判别方法见 [references/editor-runtime.md](references/editor-runtime.md) 第 3、4 节。
- **预设、逐屏背景、边框样式、多设备图层**：模板已经内置，不要再给单个项目写临时 CSS。
  换风格先开 **Presets**（8 套，按设备/方向过滤）；单屏照片/纯色/渐变用 Inspector 的
  **Background**；想要纯色剪影/无边框时用 **Device frame** 的 solid/none；第三台以后用 **+ Device**。
  应用预设会保留文案、截图、文字图层和屏数，但会重置该设备 deck 的版式——应用后仍要重跑门 3/4。
- **背景图只用本地资源**：`public/backgrounds/` 或上传后的 `/screenshots/uploaded/`。
  shipp 的 `tmpl/*.json` 是 2026-02 的旧格式（负面 `scale`、`background.value.url`、
  1290px 画布像素 offset），不可直接导入；要复用的只是构图。约束与字段见
  [references/inject-and-engine.md](references/inject-and-engine.md) 第四节。

## 阶段 4 — 导出与 staging

编辑器导出后得到一棵按尺寸分的树。整理成 ASC 能直接吃的形状，靠一个脚本而不是手工搬：

```bash
bash scripts/stage_beautified.sh <导出目录或 zip> \
  --asc-type "$DEV_ASC_TYPE" --size-dir "$DEV_EXPORT_SIZE" --per-locale 6 \
  --app-id "$APP_ID" --version "$VERSION" \
  --project <App>.xcodeproj --bundle-id <bundle id> \
  --out "$DEV_BEAUTIFIED_DIR"
```

它做四件事，每一件都是真实踩过的：

1. **语言码映射**：ASC 用的是 `en-US` / `de-DE` / `pt-BR` 这套，工程里常写 `en` / `de` / `pt`。
   目录名不对，ASC 的 fan-out 上传会**静默少传**，不报错。
2. **槽位与尺寸硬门**：`--asc-type` 与 `--size-dir` 必须与档案一致；写错槽位则商店页
   继续显示旧套装。
3. **张数硬门**：每区张数必须等于 `--per-locale`。
4. **版本号认领**：给了 `--project` + `--bundle-id` 时从 pbxproj 里按 bundle id 精确取版本，
   避免拿错版本去推。

槽位与像素的对应关系、以及"为什么 Duo 是独立槽而不是塞进 6.9 寸"，见
[references/publish-asc.md](references/publish-asc.md) 与
[references/inject-and-engine.md](references/inject-and-engine.md)。

**导出后抽检标题没压到截图**（`device-bottom` 类布局，长文案最容易翻车）：

```bash
python3 scripts/verify_caption_clearance.py <beautified 目录> --device-top-ratio <该布局的设备顶比例>
```

`overlap` 就是 FAIL——文字已经印到设备屏幕上。比例是每个布局固定的设计值，量一次、写进
runbook、整批复用；判断方法与适用范围见 [references/acceptance.md](references/acceptance.md) 第 3 节。

## 阶段 5 — 推截图与推文案

### 5a. 截图

```bash
# 先看清单（--replace 是先删后传，必须先读删除清单）
asc screenshots upload --app "$APP_ID" --version "$VERSION" \
  --device-type "$DEV_ASC_TYPE" --path "$DEV_BEAUTIFIED_DIR" --replace --dry-run

# 确认后真跑；或直接交给 stage_beautified.sh --upload [--confirm]
```

三个实测坑，都可能让你以为"上传失败"其实只是姿势不对：

- **单张 checksum 结算超时**：`context deadline exceeded`。
  `ASC_TIMEOUT=180s` 重跑，并用 `--resume <failures-*.json>` 只补失败那张，
  不要整批重来。
- **单区模式不接受 `--confirm`**：`--locale` 单区补传时报
  `--confirm only applies to --replace`。单区就是不带 `--confirm`。
- **别用 `set -e` 逐区跑**：首区失败会让后面所有区一区未传，看起来像"全失败"，
  实际是"全没跑"。要么一次跑完，要么单区单独跑并逐区记账。

**验收只有一件事**：`asc screenshots list` 回读，每区张数一致、槽位正确、State 全 `COMPLETE`。

### 5b. 文案

有 `asc-metadata/` 三目录（`metadata/` 编辑源 → `canonical/` 推送物 → `live/` 只读快照）
就按五步走，一个脚本跑完并当场回读：

```bash
# 只看计划：新增/更新/删除各几条，逐条读 from
bash scripts/publish_asc.sh --app-id "$APP_ID" --version "$VERSION" --dir asc-metadata/canonical

# 确认后真推：validate → plan → approve → apply → pull 回读逐字段比对
bash scripts/publish_asc.sh --app-id "$APP_ID" --version "$VERSION" \
  --dir asc-metadata/canonical --confirm
```

三条不可违反：`--if-exists update` 必填（默认 `fail` 会让整批中断，一半推了一半没推）；
**绝不传 `--allow-deletes`**（会删掉本地没覆盖的所有语言区）；
`apply` 报 `plan drifted` **不等于没写入**（drift 校验跑在写入之后），
不去重跑，直接 `pull` 回读——**回读逐字段比对是唯一可信的验收**。

**新建版本不继承 `whatsNew` 与 `promotionalText`**（继承的是 `description` / `keywords`）。
所以新版本必须显式写这两个字段，否则提交会被"缺少更新说明"拦下。

`whatsNew` 只写用户看得见的结果：展开后排版不同、旋转后重排；不写列数、像素、
组件名、内部修复项。三句话封顶：一句说改了什么，两条说能感受到什么，一句兜底。

## 硬性禁止

- 不在非 macOS 上假装能抓图。
- 不用 `cp` 代替注入脚本，不用 `--allow-deletes`，不省略 `--if-exists update`。
- 不覆盖用户已经手工调过的 `app-store-screenshots.json`。
- 不因为 `curl` 200 就宣称编辑器可用。
- 不在抓图循环里用 `set -e` 逐区跑。
- 不拿屏幕宽度当折叠姿态的判据。
- 不把"跳过的门"写成"通过"。
- **不许跳 runbook 的步**（每步的判据是停下来的理由，不是参考）。
- **不在截图场景文案未落位时启动抓图**（门 0 没过就不开拍：不许 `xcodebuild test`、
  不许 shoot lane、不许先摆姿态）。缺文案只许去问，三选一答复之前不动手。
- **不自己编文案、不留 `TODO` 占位、不说「先拍着文案后补」**（图与文案会各走各的，
  且要到商店页才发现；后补文案等于整批重导）。
- **demo/seed 不得在普通 Debug/Release 自动播种**：必须由专用 launch flag 显式开启，并使用独立数据容器（优先内存 store）；Release 包不得包含 demo fixture。发现项目是 `#if DEBUG` 无条件注入时，先改成显式 flag + 隔离 store，再抓图。
- **不用 `simctl create` 裸建设备**（绕开 `init_simulator.sh` 就会重复建、堆满磁盘）。
- **不按设备名查重**（按 `simType` + `runtime` 查重；按名字查重 = 每个项目一套设备）。
- **不删同规格但名字不同的设备**（那是别的项目的，`--prune` 只清本档案精确同名与克隆体）。
- **不用 `transform: scale()` 压标题**（导出克隆 DOM 会丢掉 transform，屏幕小了成品没小）。
- **不把「模板有、本地没有」当成精简**：patch 里只删不加的 hunk 默认是错误，先跑
  `audit_editor_patch.py`，豁免要留 `NOTES.md`。
- **不在模板 `src/` 改动后沿用旧 patch**：补丁会 apply 失败或默默回退能力，必须重生成
  patch + `TEMPLATE_VERSION` + 全量重导一次。

## 文件索引

| 文件 | 讲什么 |
|---|---|
| `scripts/check_environment.py` | 四态体检 |
| `scripts/contract.py` | 项目合同：读取 / 校验 / 只读草稿（appId、版本、元数据布局、语言映射、命令、已知坑） |
| `scripts/locale_plan.py` | 从项目推导语言计划并传播到合同 / listing / Snapfile / deck |
| `scripts/migrate_workspace.py` | 老项目迁移到 `asc-workspace/`（dry-run / 路径改写 / 回滚清单） |
| `scripts/preflight_listing.py` | **截图前文案门**：文案或元数据位置缺失就 exit 1，不许开拍 |
| `scripts/device_profile.sh` | 设备身份唯一出口（JSON → `DEV_*`） |
| `scripts/init_simulator.sh` | 设备绑定：复用优先、落盘 UDID、`--prune` 清场 |
| `scripts/duo_pose.sh` | 折叠姿态：展开 → 读方向（竖置不转 / 横置只转一次）→ 等画面 → 像素校验 |
| `scripts/verify_shots.py` | 抓图收货门（四判据） |
| `scripts/inject_screenshots.py` | 注入四门 |
| `scripts/stage_beautified.sh` | 导出树 → ASC 上传树 + 硬门 |
| `scripts/publish_asc.sh` | 文案五步 + 回读验收 |
| `scripts/audit_editor_patch.py` | **补丁能力门**：`-` 行删掉的 export 回不来就 exit 1（防本地编辑器比模板弱） |
| `scripts/verify_caption_clearance.py` | 导出后抽检：标题墨迹底 vs 设备顶（防长文案压进截图） |
| `scripts/probe_environment.py` | 环境探针（被体检调用） |
| `resources/device-profiles.example.json` | 设备档案样例，拷到项目里改值（`name` 只是标签，改不改前缀都不影响查重） |
| `resources/asc-contract.schema.json` · `asc-contract.example.json` · `asc-contract.legacy.example.json` | 项目合同 schema 与 v2/legacy 示例（数据写到项目，不要集中到技能仓库） |
| `resources/gitignore/asc-workspace.gitignore` | 工作区推荐 git 边界（可再生产物忽略、配置/补丁/报告保留） |
| `resources/template/app-store-screenshots/` | 美化工程模板（Next.js + 设备机身 + 版式） |

references 按职责边界分：**先读 architecture；项目发现/适配/验收是模型必读；其余是查。**

- **总架构（先读）**：[architecture.md](references/architecture.md)
- 项目发现（模型执行，技能验收）：[project-discovery.md](references/project-discovery.md)
- 抓图适配契约：[capture-adapter.md](references/capture-adapter.md)
- 验收：[acceptance.md](references/acceptance.md)
- 通用失败模式：[failure-patterns.md](references/failure-patterns.md)
- 契约、设备与设备绑定：[contract.md](references/contract.md) ·
  [locale-plan.md](references/locale-plan.md) ·
  [listing-and-devices.md](references/listing-and-devices.md)
- 设备：[foldable-and-multishot.md](references/foldable-and-multishot.md)
- 美化：[inject-and-engine.md](references/inject-and-engine.md) ·
  [editor-runtime.md](references/editor-runtime.md)
- 上传：[publish-asc.md](references/publish-asc.md)
- 环境与边界：[setup-guide.md](references/setup-guide.md) ·
  [git-boundary.md](references/git-boundary.md)

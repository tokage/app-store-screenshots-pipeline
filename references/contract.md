# 项目合同（asc-contract.json）

> 目的：把「这个项目的流水线事实」从对话和记忆里收进**项目自己的仓库**，让技能每次运行
> 读合同而不是现场反推。数据在项目，能力在技能。

## 一、归属与位置

| 位置 | 放什么 |
|---|---|
| `<app-root>/asc-workspace/asc-contract.json` | **v2 项目**的合同（入库，随项目走） |
| `<app-root>/fastlane/asc-contract.json` | **legacy 项目**的合同（入库；路径指向项目现状） |
| skill `resources/asc-contract.schema.json` | 字段 schema（编辑器的补全/校验用） |
| skill `resources/asc-contract.example.json` | 占位符示例（复制到项目后改值） |
| skill `scripts/contract.py` | 读取 / 校验 / 只读草稿 |

⛔ **不要把多个项目的合同集中到 skill 仓库**（例如 `projects/ODM.json`）：私有 appId、
bundleId、路径、坑会混在一起，发行时还会泄漏。
⛔ **不要放进 `app-store-screenshots/`**：5 个真实项目都把该目录整目录 gitignore。
✅ 与 `Fastfile` / `Snapfile` / `device-profiles.json` 同级，`fastlane/` 已在版本库里。

## 一·补 workspace 布局（v2）

新项目统一使用 `asc-workspace/`，合同里用 `workspace` 块表达（老项目不写该块，继续用 `paths`）：

```jsonc
"workspace": {
  "root": "asc-workspace",
  "layoutVersion": 2,
  "editor": "asc-workspace/editor",
  "patches": "asc-workspace/editor/patches",
  "capture": "asc-workspace/out/capture",
  "beautified": "asc-workspace/out/beautified",
  "upload": "asc-workspace/out/upload",
  "reports": "asc-workspace/reports",
  "review": "asc-workspace/review",
  "cache": "asc-workspace/.cache"
}
```

- `src/` 不入库：`editor/patches/` 存 `TEMPLATE_VERSION` 与本地 diff；升级模板先应用补丁再验证。
- `device-profiles.json` 在 v2 下位于 `asc-workspace/device-profiles.json`，合同用
  `devices.profilesPath` 指向它。
- 从老布局迁移：`python3 scripts/migrate_workspace.py --app-root <app>`（默认 dry-run；
  `--confirm --patch-project` 才移动/改写项目路径；回滚清单写到 `/tmp/asc-migration-*`）。

## 一·补二 名称字段的语义（项目名 ≠ 市场名）

| 字段 | 含义 | 用途 |
|---|---|---|
| `app.name` | 工程/产品技术名（Xcode product、目录名） | 日志、报告、定位工程 |
| `app.displayName` | 市场显示名（可能与技术名不同） | 报告/编辑器标题；不参与构建 |
| `app.bundleId` | 不可变工程标识 | 构建、安装、抓图 |
| `app.scheme` | 抓图/构建用的 scheme（可能是测试 scheme） | xcodebuild / fastlane |
| `listing.appName` | ASC 上架名称（可独立于以上） | 商店页与元数据 |

它们允许全部不同（例：工程仍叫旧品牌，商店名已换新品牌）。**技能不得用其中一个推断另一个**；
凡是需要名字的地方，按用途取对应字段。

## 二、它和另外两个文件的关系

| 文件 | 回答什么 | 谁写 |
|---|---|---|
| `listing.json` | **出什么**：每格场景、标题、文案、slugs | 人确认（可由分镜文档生成草稿） |
| `fastlane/device-profiles.json` | **在哪台设备出**：simType/runtime/像素/目录/槽位 | 从项目现有档案转写 |
| `fastlane/asc-contract.json` | **其余项目事实**：appId、版本来源、scheme、ASC 元数据根与布局、语言三套映射、格数、抓图/姿态/安装/种子命令、隔离参数、已知坑 | 草稿生成 + 人工确认 |

合同里的 `devices.profiles` 是**快照**：项目一旦有 `fastlane/device-profiles.json`，
`contract.py validate` 会逐字段比对，不一致直接报 error（以 `device-profiles.json` 为准）。
合同里的 `frames.count/slugs` 同样会和 `listing.json` 比对。

## 三、命令

```bash
# 1) 只读扫描项目，打印合同草稿（不写 App 项目；--out 只能写到 App 项目之外）
python3 scripts/contract.py draft --app-root ~/Projects/MyApp --sources

# 2) 校验（exit 1 = 有 error；draft 未确认、bundle 不一致、语言映射缺失都会报）
python3 scripts/contract.py validate --contract asc-workspace/asc-contract.json   # v2
python3 scripts/contract.py validate --contract fastlane/asc-contract.json       # legacy
#    校验存放在别处的草稿时，显式给 App 根
python3 scripts/contract.py validate \
  --contract analysis/contract.draft.json --app-root ~/Projects/MyApp

# 3) 展开路径（相对 App 根 / $HOME / $TMPDIR 都解析出来）
python3 scripts/contract.py show --contract fastlane/asc-contract.json
```

`draft` 的行为边界：

- 只读：`PRODUCT_BUNDLE_IDENTIFIER` / `MARKETING_VERSION`（只取宿主 bundle 所在
  buildSettings）、`knownRegions`、Snapfile 的 scheme/languages/device/derivedData、
  `run_locales.sh` 的默认区清单、scaffold 的 `locales`/`slidesByDevice`、设备档案
  （JSON 或内联 bash 表）、ASC 元数据目录、`docs/` 与 `.workbuddy/memory/` 的已知坑。
- 输出：合同 JSON + `provenance`（每个字段来自哪个文件）+ `review.conflicts`
  （格数/语言/bundle/版本不一致）+ `review.missing` + `knownQuirks`。
- **不写任何项目文件**；`--out` 指向 App 项目内会被拒绝。
- 草稿带 `"draft": true`，确认前不用于上传。

## 四、字段速查

| 区块 | 关键字段 | 说明 |
|---|---|---|
| `app` | `name/bundleId/scheme/appId/version/versionSource` | `versionSource` = `pbxproj` / `asc` / `manual`（manual 时 `version` 必填） |
| `ascMetadata` | `root/layout/versionDir/appInfoDir/liveDir` | `layout` = `three-dir`（ODM）/ `asc-metadata`（asc CLI 原生）/ `fastlane-asc-metadata` / `none` |
| `locales` | `ui/capture/editor/asc/map/excluded` | `ui` 是项目支持语言，`capture/editor/asc` 是交付三套码，`map` 唯一换算表，`excluded` 是 UI 有但商店没有的语言（不许静默丢） |
| `frames` | `count/slugs/byDevice` | 格数冲突（scaffold vs UI 测试 vs listing）必须在草稿阶段裁决 |
| `workspace` | `root/layoutVersion/editor/patches/capture/beautified/upload/reports/review/cache` | v2 布局；有它就优先于 `paths`，老项目不写 |
| `devices` | `profileSource/active/profiles/profilesPath` | `active` 是**本轮**要跑的设备；空 = 必须问用户；`profilesPath` 指向设备档案文件 |
| `commands` | `capture/pose/install/seed/clean/captureManagesPose` | 项目自己的命令；`captureManagesPose=true` 时抓图命令已含姿态，**不要再单独执行 pose**。`clean` 必须是 `mv` |
| `paths` | `shotsDir/beautifiedDir/scaffold/uploadDir` | legacy 布局；相对 App 根 |
| `isolation` | `editorPort/storageKey/cacheDir/simulator/derivedData` | 端口默认 3000（Next.js 会避让；同机同时开多个编辑器很少见）；`storageKey` 必须项目专属（`asc:project:<projectId>`），否则 localStorage 串缓存 |
| `knownQuirks` | `id/note/source/appliesTo` | 项目里已踩过的坑；`source` 是 `文件:行号` |
| `provenance` | 字段 → 来源文件 | 回答「这个值哪来的」 |
| `review` | `conflicts/missing/notes` | 草稿阶段必须逐条处理 |

## 四·补 运行时必须问用户的事项（技能自己问，不要问规划者）

合同/项目里缺下列信息时，技能必须在运行时向用户提问（固定三选一或明确选项），不要自己猜：

| 触发条件 | 问什么 |
|---|---|
| `devices.active` 为空 | 本轮跑哪台设备（6.9" / Duo / 两台） |
| `app.version` 为空且 `versionSource=manual` | 要发布的 ASC 版本号 |
| 目标版本的 ASC 元数据目录不存在/为空 | 本版文案在哪 / 授权起草 / 沿用线上 |
| `listing.json` 不存在或 `slides` 为空 | 分镜文档路径 / 授权按 App 现状起草 / 按线上套装反推 |
| `frames.count` 与 scaffold/测试/分镜不一致 | 本轮交付几格；多出来的备用帧是否保留 |
| `knownQuirks` 里出现本项目未确认的坑 | 是否按项目记忆执行（项目记忆优先于技能默认值） |

已从 deck/测试自动推导出的值（如 6 格、备用帧 06b/07）不再问，只在 `review.notes` 标注。

## 五、草稿确认清单（人工，一次只做一个项目）

1. `app.appId` 与 `app.version` 是否是**本轮要发布的版本**（版本作用域）。
2. `ascMetadata.layout/root` 是否与项目实际推送到 ASC 的目录一致。
3. `locales.capture/editor/asc` 三组码是否完整，`map` 是否覆盖每一个码。
4. `frames.count` 与 `slugs`：scaffold / UI 测试 / 分镜文档三方不一致时先裁决。
5. `devices.active`：本轮跑哪台（Duo 与 6.9 吋的 `shotsDir` 不同）。
6. `commands.capture/pose`：是否真的能跑；`pose` 是否带运行中守卫（`--keep` 类）。
7. `knownQuirks`：本项目特有的坑是否都在（沙箱提权、`mv` 清理、姿态守卫、帧缓冲冻结…）。
8. `isolation`：编辑器端口/`STORAGE_KEY`/缓存目录是否与别的项目分开。

## 六、跨项目隔离（数据分家 ≠ 运行分家）

本机多个项目共享模拟器、`localhost:3000`、`~/Library/Caches/tools.fastlane/{language,locale}.txt`、
DerivedData。合同用 `isolation` 显式登记，运行前检查：

- `editorPort`：每个项目一个（默认 3000 只适合单项目）。
- `storageKey`：引擎的 localStorage key；不同项目必须不同，否则打开即整页崩。
- `cacheDir` / `derivedData`：不要共用。
- `simulator`：设备档案名；按规格复用别人的设备时，截图文件名前缀会变成实际设备名
  （合同会把这条记进 `knownQuirks.shot-prefix-device-name`）。

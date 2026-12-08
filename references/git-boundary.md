# Git boundary (ADR-002)

The pipeline produces files in two places: the app repo (capture home) and the
`app-store-screenshots/` scaffold (beautify home). The rule is simple:

> Git tracks intent and creative work (json, config, source). Git never tracks generated
> pixels (PNG) or build output.

## App repository root

```gitignore
# fastlane — screenshots are regenerable; re-run fastlane to recreate them
fastlane/report.xml
fastlane/Preview.html
fastlane/screenshots/**/*.png
fastlane/test_output

# App Store Connect metadata is reproducible from export
fastlane/metadata/screenshots/

# Secrets
.env
*.p8
AuthKey_*.p8
```

`fastlane/screenshots/**/*.png` is ignored on purpose: it is a deterministic build product
(fastlane `raw_screenshots`). This follows the community Swift.gitignore and fastlane's own
best-practice guidance. Cross-machine beautify is done by copying that folder or
re-running capture on a Mac — not by committing binaries.

Track in the app repo: `fastlane/Fastfile`, `fastlane/Snapfile`, `fastlane/Appfile`,
`Gemfile`/`Gemfile.lock`, the UI test target, `DemoDataBuilder`, and the generated
`listing.json`.

## v2：asc-workspace/ 工作区（新项目）

新项目把技能自有文件与生成物都收进 `<app-root>/asc-workspace/`，项目根只保留
`fastlane/`（Fastfile/Snapfile/Appfile）、Xcode 工程和工作区：

- 入库：`asc-contract.json`、`device-profiles.json`、`listing.json`、
  `editor/app-store-screenshots.json`、`editor/{package.json,bun.lock,配置}`、
  `editor/patches/`、`reports/`、`seeds/manifest.json`。
- 忽略：`out/`、`.cache/`、`review/`、`editor/{node_modules,.next,exports,public/screenshots,src,capture}`、
  `seeds/*.store*`。
- 引擎 `src/` 不入库；本地改动必须落到 `editor/patches/`（`TEMPLATE_VERSION` + `diff -ruN` 补丁）。
- 推荐规则文件：`resources/gitignore/asc-workspace.gitignore`（嵌套在 workspace 内，
  不需要改项目根）；装完用 `git check-ignore -v` 逐条验证。
- 老项目保持 legacy 路径，由合同 `paths` 登记；迁移用 `scripts/migrate_workspace.py`。

## ⛔ 补丁方向陷阱：能力被悄悄删掉的唯一来源

`diff -ruN <template>/src <editor>/src` 的方向决定了 patch 的 `-` 行是**模板**、
`+` 行是**本地**。由此产生一个反直觉的后果：

> **「模板升级、多了一个功能」与「本地退版、少了一个功能」，在 patch 里长得一模一样。**

两者都表现为「一行被删、一行被加」。单看 patch 无法判断谁是对的，于是本地旧版会把
上游能力整块编码成删除，而项目照样能编译、能起服务、能导出——只是编辑器能力比模板弱。

已发生的实例（OneDayMemory 1.7.2，patch 里 5 处，全部是「模板有、本地无」）：

| 模板有 | 本地版无 | 后果 |
|---|---|---|
| `LocalizedText` 类型 + `pickScreenshot()` | `string` 字段 + 自造 `resolveScreenshot()` | 一句文案只能配一张图，无法按语言出不同截图 |
| `upload` 按 `locale` 分目录落盘 | 不分语言 | 多语言上传互相覆盖 |
| `coerceLocalized()` 数据迁移 | 缺失 | 老项目 json 读进来直接丢字段 |
| `STORAGE_KEY` 带项目前缀 | 固定 key | 同机多项目共用 localhost 时串缓存 |
| watch 导出尺寸 6 档 | 2 档 | 老机型尺寸导不出来 |

**铁律：**

1. **改 `src/` 之前先审计已有 patch。** 跑
   `python3 scripts/audit_editor_patch.py`（在 `asc-workspace/` 下自动发现
   `editor/patches/*.patch`）。出现 `[BLOCKING]` 必须先解释：要么把能力补回来，
   要么用 `--allow <名称>` 显式豁免并在 `editor/patches/NOTES.md` 写理由。
2. **「只删不加」的 hunk 默认视为错误**，不是「精简」。真删要留痕，别只写在 commit message 里。
3. **模板 `src/` 一改，所有项目的 patch 立刻失效。** 校验器比的是
   `tree_hash(template/src)`（算法见 `scripts/migrate_workspace.py::tree_hash`）。
   改完模板必须走完三步：① 逐项目跑 `scripts/update_template.py --confirm`（应用旧 patch
   + 审计 + 重生成 patch/`TEMPLATE_VERSION`）；② `audit_editor_patch.py --fail-on-drift`
   确认 hash 已对齐；③ **全量重导一次截图复验**——模板改动会同时改变所有项目的产出像素，
   编译器不会告诉你画面变了。
4. **两个方向都不许偷懒**：不要为了让 patch 变干净就「就地降级」本地 `src`；
   也不要手改 `editor/src` 之后忘了重生成 patch（下一次注入会把改动整体冲掉）。

## 升级其他项目到最新模板

模板 `src/` 改了不会自动进项目。**不要**直接 `cp -a resources/template/.../src editor/src`，那会把本地补丁冲掉；也不要手改 `editor/src` 后不重生成 patch。用脚本按 workspace 升级：

```bash
# 1) 先 dry-run（默认不写）：看模板 hash、patch 数、备份位置
python3 scripts/update_template.py --app-root ~/Projects/MyApp

# 2) 确认后升级：应用旧 patch 到新模板 → 审计 → 备份 → 替换 src
python3 scripts/update_template.py --app-root ~/Projects/MyApp --confirm

# 3) 强制模板新鲜度门（CI / 导出门前）
cd ~/Projects/MyApp/asc-workspace
python3 <skill>/scripts/audit_editor_patch.py --fail-on-drift

# 4) 重装依赖 + 构建 + 重开编辑器 + 全量重导
cd editor && bun install && bun run build
```

脚本行为：

- 读 `editor/patches/TEMPLATE_VERSION`；hash 已是当前模板则不动。
- 把新模板复制到 `<ws>/.cache/template-update/` 的 staging，**先应用旧 patch 再审计**；有 `.rej`、反向 patch、二进制 patch、`[BLOCKING]` 都会中止，`editor/src` 不变。
- 通过后备份到 `<ws>/.cache/template-update/<name>-<hash>-<timestamp>/`，替换 `editor/src`，把本地差异重生成成单份 `0001-local-src.patch`（旧的多份 patch 会合并；`NOTES.md` 保留），并重算 `TEMPLATE_VERSION` 的 `src_sha256`。
- 没有本地 patch 时也更新，只写 `00-no-local-changes.md`。
- 可一次传多个 `--app-root`；有意的导出删除用 `--allow <name>` 传给审计。
- 只支持 v2 的 `<app>/asc-workspace/editor/`。legacy `app-store-screenshots/` 先跑 `migrate_workspace.py`；legacy 的直接改 `src` 没有 patch 可重放，脚本会拒绝。

### patch 冲突：三路合并，不要逐条塞 `.rej`

`update_template.py` 遇到 `.rej` 会中止（`editor/src` 不动，staging 留在
`.cache/template-update/<timestamp>-work/`）。**不要**把 reject 一条条改回去：旧 patch
很可能是从更老的模板生成的，里面混着「本地退版」——例如把 `LocalizedText` 改回
`string`、删掉 `pickScreenshot`、把 `STORAGE_KEY` 退回固定值、把 watch 导出尺寸从 6 档
砍到 2 档。这些不是项目功能，是旧模板的能力缺失。

判定与合并步骤：

```bash
WS=~/Projects/MyApp/asc-workspace
BK="$WS/.cache/template-update/manual-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BK"
cp -a "$WS/editor/src" "$BK/local"       # theirs：本地当前版
cp -a "$WS/editor/src" "$BK/base"        # 先放当前版，再反向应用 patch 得到 base
cp -a "$WS/editor/patches" "$BK/patches" # 备份旧 patch
```

1. **反推旧模板 base。** 用 `scripts/update_template.py` 里的 `normalize_patch()` 把
   patch 头改成 `a/` / `b/`，然后在 `$BK/base` 里 `patch -R -p1`。反推完成后
   `tree_hash($BK/base)` 必须等于 `TEMPLATE_VERSION` 的 `src_sha256`；不等就说明 patch
   与当前 src 已经不一致，先停。
2. **git 三路合并。** 建一个临时 git 仓库：base 是旧模板，`local` 分支是
   `$BK/local`，`master` 是新模板；`git merge local`。冲突处按语义选：
   - 新模板新增的本地化、`pickScreenshot`、`STORAGE_KEY` 前缀、导出尺寸等，**保留新模板**；
   - 项目真正自有的功能（例如 ODM 的 `no-device` 收尾格分层小字）才保留本地 hunk。
3. **复核非冲突 hunk。** 三路合并会让「旧版本地删掉新模板能力」在没冲突的文件里静默生效；
   必须看 `git diff master...local` 的每个删除 hunk，不能只看冲突标记。
4. **收尾。** 把解决后的树放回 `editor/src`，删掉旧 `*.patch`，重生成
   `0001-local-src.patch` 与 `TEMPLATE_VERSION`，再跑
   `audit_editor_patch.py --fail-on-drift`、`tsc`/`bun run build`，最后全量重导。

**已发生的实例（OneDayMemory 1.7.x）**：旧 patch 的 11 个文件里，绝大多数 hunk 是
把本地化、locale 上传、`STORAGE_KEY` 前缀、watch 尺寸退回去；逐 hunk 复核后只保留
`no-device` 收尾格「首行主标题 + 后续小字」这一项真正的本地功能。最终 patch 从 1027 行
降到 93 行。**不要用 patch 的行数判断升级是否完整；用能力和导出结果判断。**

升级后**必须重导**：模板改动会同时改变所有项目的产出像素，`tsc` 通过不等于截图没变。门 3/4 的验证不能省。

## Scaffold: app-store-screenshots/（legacy）

```gitignore
# engine source is regenerated by the skill; never edit by hand in a tracked way
/src
/style-prompts

# derived and build output
/public/screenshots
/node_modules
/.next
/exports

# secrets
.env
*.p8
```

Track in the scaffold: `app-store-screenshots.json` (the user's copy, layout, theme —
the irreplaceable creative work), plus `bun.lock`, `package.json`, `next.config.*`,
`tsconfig.json`, `components.json`, and the public bezel/mockup assets.

## Why

- **No binary bloat.** Screenshots and builds stay out of history.
- **No drift.** `public/screenshots/` is a derived copy of `fastlane/screenshots/`; only
  the latter is the source of truth.
- **Portable creative work.** The user's tuned `app-store-screenshots.json` travels with
  the repo and resumes on any machine after a one-time `bun install`.
- **No leaked credentials.** `.env` / `*.p8` are never committed; ship `.env.example` with
  placeholder keys instead.

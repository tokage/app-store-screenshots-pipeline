#!/usr/bin/env python3
"""把一个已有项目迁移到 asc-workspace/ 布局（默认 dry-run，不写任何东西）。

迁移内容
--------
1. `app-store-screenshots/`            → `asc-workspace/editor/`
2. `fastlane/screenshots*`             → `asc-workspace/out/capture/<profile>/`
3. `fastlane/screenshots-beautified*`  → `asc-workspace/out/beautified/<profile>/`
4. `asc/screenshots-upload/`           → `asc-workspace/out/upload/`
5. `.asc/metadata/review/`             → `asc-workspace/review/`
6. `fastlane/DerivedData/`             → `asc-workspace/.cache/DerivedData/`（可 --keep-derived-data）
7. 生成 `asc-workspace/{asc-contract.json,device-profiles.json,.gitignore,README.md}`
   与 `editor/patches/`（src 不入库，本地改动打成补丁）
8. `--patch-project`：把项目里写死的旧路径改到 workspace（先备份到 $TMPDIR）

用法
----
  python3 scripts/migrate_workspace.py --app-root ~/Projects/MyApp            # dry-run
  python3 scripts/migrate_workspace.py --app-root ~/Projects/MyApp --confirm --patch-project

退出码：0 计划/执行成功；1 有阻塞；2 参数/环境错误。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import contract as C  # noqa: E402  （同目录的合同读取器）

WORKSPACE = "asc-workspace"
GITIGNORE = """\
# 可再生产物（可随时删除/重跑）
/out/
/.cache/
/review/
/editor/node_modules/
/editor/.next/
/editor/exports/
/editor/public/screenshots/
/editor/.env*.local
/editor/.env
/seeds/*.store
/seeds/*.store-*

# 引擎 src 不入库（模板可重生成）；本地改动必须落到 patches/ 里
/editor/src/
/editor/style-prompts/

# 必须入库的（显式例外，防止上面规则误伤）
!/asc-contract.json
!/device-profiles.json
!/listing.json
!/editor/app-store-screenshots.json
!/editor/package.json
!/editor/bun.lock
!/editor/package-lock.json
!/editor/tsconfig.json
!/editor/next.config.mjs
!/editor/components.json
!/editor/tailwind.config.ts
!/editor/postcss.config.mjs
!/editor/patches/
!/reports/
!/seeds/manifest.json
!/README.md
"""
README = """\
# asc-workspace

本目录由 app-store-screenshots-pipeline 技能管理，项目根只保留这个工作区。

## 目录

| 路径 | 入库 | 说明 |
|---|---|---|
| `asc-contract.json` | ✅ | 项目事实（appId、版本、语言映射、命令、已知坑） |
| `device-profiles.json` | ✅ | 设备身份唯一出口 |
| `listing.json` | ✅ | 每格场景/文案（确认后从草稿生成） |
| `editor/` | 部分 | 美化工程：`app-store-screenshots.json`、`patches/`、配置入库；`src/` 与依赖不入库 |
| `metadata/` | ✅ | ASC 元数据（新项目；老项目仍在原位置，由合同登记） |
| `out/` | ❌ | capture/beautified/upload，可重跑 |
| `review/` | ❌ | asc plan/approve 中间产物 |
| `reports/` | ✅ | 运行报告、回读回执（含「未验证」项） |
| `.cache/` | ❌ | DerivedData、语言/截图缓存、日志 |

## 常用

```bash
rm -rf out .cache review            # 重置可再生产物
python3 <skill>/scripts/contract.py validate --contract asc-contract.json
git check-ignore -v out/ editor/src/ editor/app-store-screenshots.json
```
"""


class Plan:
    def __init__(self, app_root: Path, keep_derived: bool):
        self.app_root = app_root
        self.ws = app_root / WORKSPACE
        self.keep_derived = keep_derived
        self.moves = []       # (src_rel, dst_rel, reason)
        self.creates = []     # (rel, reason)
        self.patches = []     # (rel, old, new, reason)
        self.blockers = []
        self.notes = []


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def add_move(plan: Plan, src: Path, dst: Path, reason: str, required=False):
    if not src.exists():
        if required:
            plan.blockers.append("缺少必需目录：%s" % rel(src, plan.app_root))
        return
    if dst.exists():
        plan.blockers.append("目标已存在：%s（先确认/清理，脚本不覆盖）" % rel(dst, plan.app_root))
        return
    plan.moves.append((rel(src, plan.app_root), rel(dst, plan.app_root), reason))


def build_plan(app_root: Path, keep_derived: bool) -> tuple:
    plan = Plan(app_root, keep_derived)
    root = app_root.resolve()
    if not root.is_dir():
        raise SystemExit("✗ App 根不存在：%s" % root)
    if (root / WORKSPACE).exists():
        plan.blockers.append("%s 已存在；迁移只做一次，先确认是否已迁移" % WORKSPACE)

    draft = C.build_draft(root, re.sub(r"[^a-z0-9-]+", "-", root.name.lower()).strip("-") or "app")
    profiles = (draft.get("devices") or {}).get("profiles") or {}
    active = (draft.get("devices") or {}).get("active") or []

    # 1) 美化工程
    add_move(plan, root / "app-store-screenshots", plan.ws / "editor", "美化工程 → workspace")
    # 2) 抓图/美化产物按设备档案映射
    for name, prof in profiles.items():
        shots = prof.get("shotsDir")
        if shots:
            add_move(plan, root / shots, plan.ws / "out/capture" / name,
                     "抓图产物 → out/capture/%s" % name)
        beautified = prof.get("beautifiedDir")
        if beautified:
            add_move(plan, root / beautified, plan.ws / "out/beautified" / name,
                     "美化产物 → out/beautified/%s" % name)
    # 3) 上传树 / 评审 / DerivedData
    for candidate in ("asc/screenshots-upload", "screenshots-upload"):
        add_move(plan, root / candidate, plan.ws / "out/upload", "上传树 → out/upload")
    add_move(plan, root / ".asc/metadata/review", plan.ws / "review", "asc 评审产物 → review")
    if not keep_derived:
        add_move(plan, root / "fastlane/DerivedData", plan.ws / ".cache/DerivedData",
                 "构建缓存 → .cache/DerivedData")

    expects = [
        (plan.ws / "asc-contract.json", "合同（v2 workspace 草稿）"),
        (plan.ws / "device-profiles.json", "设备档案（从项目现有载体转写）"),
        (plan.ws / ".gitignore", "推荐 git 边界"),
        (plan.ws / "README.md", "工作区说明"),
        (plan.ws / "editor/patches/README.md", "补丁包说明（src 不入库）"),
        (plan.ws / "editor/patches/TEMPLATE_VERSION", "模板版本/哈希"),
        (plan.ws / "reports/.gitkeep", "运行报告目录"),
        (plan.ws / "seeds/manifest.json", "种子库清单（二进制不入库）"),
    ]
    for path, reason in expects:
        if not path.exists():
            plan.creates.append((rel(path, plan.app_root), reason))

    # 4) 项目侧写死路径的改写（--patch-project）
    profile_script = root / "fastlane/scripts/device_profile.sh"
    if profile_script.is_file():
        text = C.read_text(profile_script)
        for name, prof in profiles.items():
            shots = prof.get("shotsDir")
            beautified = prof.get("beautifiedDir")
            if shots:
                new = f"{WORKSPACE}/out/capture/{name}"
                for quoted in (f"'{shots}'", f'"{shots}"'):
                    if quoted in text:
                        plan.patches.append((rel(profile_script, root), quoted,
                                             quoted[0] + new + quoted[0],
                                             "device_profile.sh: shotsDir"))
            if beautified:
                new = f"{WORKSPACE}/out/beautified/{name}"
                for quoted in (f"'{beautified}'", f'"{beautified}"'):
                    if quoted in text:
                        plan.patches.append((rel(profile_script, root), quoted,
                                             quoted[0] + new + quoted[0],
                                             "device_profile.sh: beautifiedDir"))
    snapfile = root / "fastlane/Snapfile"
    if snapfile.is_file():
        text = C.read_text(snapfile)
        if '"./fastlane/DerivedData"' in text:
            plan.patches.append((rel(snapfile, root), '"./fastlane/DerivedData"',
                                 '"./asc-workspace/.cache/DerivedData"', "Snapfile: derived_data_path"))
        default_profile = active[0] if active else (next(iter(profiles)) if profiles else "default")
        if '"./fastlane/screenshots"' in text:
            plan.patches.append((rel(snapfile, root), '"./fastlane/screenshots"',
                                 '"./asc-workspace/out/capture/%s"' % default_profile,
                                 "Snapfile: output_directory fallback"))
    if not plan.patches:
        plan.notes.append("未发现需要改写的项目写死路径（Fastfile/Snapfile/device_profile 可能已参数化）")
    return plan, draft


def print_plan(plan: Plan):
    print("▶ 迁移计划：%s" % plan.app_root)
    if plan.moves:
        print("\n移动：")
        for src, dst, reason in plan.moves:
            print("  %-46s → %-46s  # %s" % (src, dst, reason))
    if plan.creates:
        print("\n生成：")
        for path, reason in plan.creates:
            print("  %-46s  # %s" % (path, reason))
    if plan.patches:
        print("\n项目文件改写：")
        for path, old, new, reason in plan.patches:
            print("  %s：%s → %s  # %s" % (path, old, new, reason))
    if plan.notes:
        print("\n说明：")
        for note in plan.notes:
            print("  - " + note)
    if plan.blockers:
        print("\n✗ 阻塞：")
        for item in plan.blockers:
            print("  - " + item)


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(rel(path, root).encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def write_file(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def gitignore_text() -> str:
    path = SKILL_ROOT / "resources/gitignore/asc-workspace.gitignore"
    return path.read_text(encoding="utf-8") if path.is_file() else GITIGNORE


def make_patch(plan: Plan, draft: dict):
    editor = plan.ws / "editor"
    template = SKILL_ROOT / "resources/template/app-store-screenshots"
    patches = editor / "patches"
    create_patch_tree(template, editor, patches)


def create_patch_tree(template: Path, editor: Path, patches: Path):
    patches.mkdir(parents=True, exist_ok=True)
    version = tree_hash(template / "src") if (template / "src").is_dir() else "unknown"
    write_file(patches / "TEMPLATE_VERSION",
               "template=resources/template/app-store-screenshots\n"
               "src_sha256=%s\n" % version)
    write_file(patches / "README.md",
               "# 本地补丁包\n\n"
               "引擎 `src/` 不入库（模板可重生成），本地对 `src/` 的改动必须放在本目录，"
               "格式为 `git diff --no-index` 兼容的 patch：\n\n"
               "```bash\n"
               "diff -ruN <template>/src editor/src > editor/patches/0001-local.patch\n"
               "```\n\n"
               "升级模板后先应用补丁，再跑 `tsc`/`bun dev` 验证。\n")
    if not (template / "src").is_dir() or not (editor / "src").is_dir():
        write_file(patches / "00-no-local-changes.md", "模板或本地 src 不存在，未生成 diff。\n")
        return
    result = subprocess.run(
        ["diff", "-ruN", str(template / "src"), str(editor / "src")],
        capture_output=True, text=True)
    if result.stdout.strip():
        write_file(patches / "0001-local-src.patch", result.stdout)
    else:
        write_file(patches / "00-no-local-changes.md",
                   "本地 src 与模板一致（diff 为空），无需补丁。\n")


def backup_files(plan: Plan, backup_root: Path):
    names = sorted({p for p, _old, _new, _reason in plan.patches})
    for name in names:
        src = plan.app_root / name
        dst = backup_root / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def apply_patches(plan: Plan):
    by_file: dict[str, list] = {}
    for path, old, new, _reason in plan.patches:
        by_file.setdefault(path, []).append((old, new))
    for name, pairs in by_file.items():
        path = plan.app_root / name
        text = C.read_text(path)
        for old, new in pairs:
            if old not in text:
                raise SystemExit("✗ 改写失败：%s 里找不到 %r（项目已变化，重新 dry-run）" % (name, old))
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")


def apply_plan(plan: Plan, draft: dict, backup_root: Path, patch_project: bool):
    backup_root.mkdir(parents=True, exist_ok=True)
    if patch_project:
        backup_files(plan, backup_root)
    manifest = {"appRoot": str(plan.app_root), "at": datetime.now().astimezone().isoformat(),
                "moves": [], "patches": plan.patches, "created": []}
    for src, dst, _reason in plan.moves:
        src_abs, dst_abs = plan.app_root / src, plan.app_root / dst
        dst_abs.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_abs), str(dst_abs))
        manifest["moves"].append({"from": src, "to": dst})
    # 合同：v2 workspace + 设备路径改到 out/
    contract = draft
    contract.pop("paths", None)
    contract["workspace"] = {
        "root": WORKSPACE,
        "layoutVersion": 2,
        "legacy": False,
        "editor": WORKSPACE + "/editor",
        "patches": WORKSPACE + "/editor/patches",
        "engineVersion": "app-store-screenshots-template@2026-10",
        "capture": WORKSPACE + "/out/capture",
        "beautified": WORKSPACE + "/out/beautified",
        "upload": WORKSPACE + "/out/upload",
        "reports": WORKSPACE + "/reports",
        "review": WORKSPACE + "/review",
        "cache": WORKSPACE + "/.cache",
    }
    for name, prof in (contract.get("devices") or {}).get("profiles", {}).items():
        prof["shotsDir"] = f"{WORKSPACE}/out/capture/{name}"
        prof["beautifiedDir"] = f"{WORKSPACE}/out/beautified/{name}"
        # 折叠设备白名单只留竖置：横屏尺寸会让躺倒的图静默通过探针门
        if prof.get("foldable") and isinstance(prof.get("pixels"), list):
            portrait = [px for px in prof["pixels"]
                        if px.split("x")[0].isdigit() and px.split("x")[1].isdigit()
                        and int(px.split("x")[0]) < int(px.split("x")[1])]
            prof["pixels"] = portrait or prof["pixels"][:1]
    contract["devices"]["profileSource"] = "device-profiles.json"
    contract["devices"]["profilesPath"] = WORKSPACE + "/device-profiles.json"
    contract["commands"]["clean"] = ('mv %s/out/capture/* "$TMPDIR/asc-archive/%s/capture" 2>/dev/null || true'
                                     % (WORKSPACE, contract["projectId"]))
    for prof in (contract.get("devices") or {}).get("profiles", {}).values():
        prof.pop("seedDir", None) if prof.get("seedDir") in ("", None) else None
    iso = contract.setdefault("isolation", {})
    iso["cacheDir"] = WORKSPACE + "/.cache"
    iso["derivedData"] = WORKSPACE + "/.cache/DerivedData"
    iso["storageKey"] = "asc:project:%s" % contract["projectId"]
    def rewrite_source(value):
        for src, dst, _reason in plan.moves:
            if value == src or value.startswith(src + "/"):
                return dst + value[len(src):]
        return value

    contract["provenance"] = {k: rewrite_source(v) for k, v in (contract.get("provenance") or {}).items()}
    contract["provenance"]["workspace.root"] = "(migrate_workspace.py)"
    for quirk in contract.get("knownQuirks") or []:
        if quirk.get("source"):
            quirk["source"] = rewrite_source(quirk["source"])
    contract["review"] = contract.get("review") or {}
    contract["review"]["notes"] = list(contract["review"].get("notes") or []) + [
        "已迁移到 asc-workspace/（v2）。项目侧旧路径改写见 migration manifest。",
        "listing.json 仍需按分镜文档确认后生成；draft=true 不要上传。",
    ]
    write_file(plan.ws / "asc-contract.json", json.dumps(contract, ensure_ascii=False, indent=2) + "\n")
    manifest["created"].append(WORKSPACE + "/asc-contract.json")

    profiles_doc = {
        "default": (contract.get("devices") or {}).get("active", [None])[0]
                   or next(iter(contract["devices"]["profiles"]), ""),
        "profiles": contract["devices"]["profiles"],
    }
    write_file(plan.ws / "device-profiles.json",
               json.dumps(profiles_doc, ensure_ascii=False, indent=2) + "\n")
    manifest["created"].append(WORKSPACE + "/device-profiles.json")
    write_file(plan.ws / ".gitignore", gitignore_text())
    write_file(plan.ws / "editor/.env.local",
               "NEXT_PUBLIC_ASC_PROJECT_ID=%s\n" % contract["projectId"])
    write_file(plan.ws / "README.md", README)
    write_file(plan.ws / "reports/.gitkeep", "")
    write_file(plan.ws / "seeds/manifest.json", json.dumps(
        {"note": "种子库二进制不入库；归档到 ~/asc-seeds/<projectId>/", "locales": {}},
        ensure_ascii=False, indent=2) + "\n")
    make_patch(plan, draft)
    manifest["created"].extend([
        WORKSPACE + "/.gitignore", WORKSPACE + "/README.md",
        WORKSPACE + "/editor/.env.local", WORKSPACE + "/editor/patches",
        WORKSPACE + "/reports/.gitkeep",
        WORKSPACE + "/seeds/manifest.json",
    ])
    # 项目侧路径改写（仅在明确 --patch-project 时）
    if patch_project and plan.patches:
        apply_patches(plan)
    elif plan.patches:
        manifest["patches_skipped"] = plan.patches
    write_file(backup_root / "migration-manifest.json",
               json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="迁移项目到 asc-workspace/（默认 dry-run）")
    ap.add_argument("--app-root", required=True)
    ap.add_argument("--confirm", action="store_true", help="真正执行（默认只打印计划）")
    ap.add_argument("--patch-project", action="store_true",
                    help="同时改写 Fastfile/Snapfile/device_profile 里的旧路径（先备份）")
    ap.add_argument("--keep-derived-data", action="store_true",
                    help="不移动 fastlane/DerivedData（1.5G，可重建）")
    args = ap.parse_args()

    app_root = Path(args.app_root).expanduser().resolve()
    plan, draft = build_plan(app_root, args.keep_derived_data)
    print_plan(plan)
    if plan.blockers:
        return 1
    if not args.confirm:
        print("\n▷ dry-run：未写任何文件。确认后加 --confirm（改写项目路径再加 --patch-project）")
        return 0
    backup = Path("/tmp") / ("asc-migration-%s-%s" % (
        app_root.name, datetime.now().strftime("%Y%m%d-%H%M%S")))
    manifest = apply_plan(plan, draft, backup, args.patch_project)
    print("\n✓ 迁移完成；回滚清单：%s/migration-manifest.json" % backup)
    print("  下一步：python3 %s/scripts/contract.py validate --contract %s/%s/asc-contract.json --app-root %s"
          % (SKILL_ROOT, app_root, WORKSPACE, app_root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

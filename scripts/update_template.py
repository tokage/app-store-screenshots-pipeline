#!/usr/bin/env python3
"""把 asc-workspace 的编辑器升级到技能里最新的模板 src。

默认 dry-run：只打印计划，不写 workspace。加 --confirm 才执行。

升级不是简单地 `cp -a 模板/src editor/src`。`editor/src/` 不入库，本地改动必须
通过 `editor/patches/*.patch` 保留。这个脚本做的是：

1. 读 `TEMPLATE_VERSION`，确认模板是否真的变了；
2. 把新模板复制到 staging；
3. 把现有 patch 按 `diff -ruN <old-template>/src <editor>/src` 的方向应用到 staging；
4. 对 staging 跑 `audit_editor_patch.py`（能力删除门）；
5. 备份后替换 `editor/src`，重生成 `0001-local-src.patch` / `TEMPLATE_VERSION`。

冲突、`[BLOCKING]`、反向 patch、二进制 patch 都会中止，workspace 不改。

用法
----
  python3 scripts/update_template.py --app-root ~/Projects/MyApp            # dry-run
  python3 scripts/update_template.py --app-root ~/Projects/MyApp --confirm
  python3 scripts/update_template.py --workspace ~/Projects/MyApp/asc-workspace --confirm
  python3 scripts/update_template.py --app-root A --app-root B --confirm --allow pickScreenshot

只支持 v2 的 `<app>/asc-workspace/editor/` 布局。legacy `app-store-screenshots/`
先跑 `migrate_workspace.py`。

退出码：0 成功/无需升级；1 冲突或审计阻塞；2 参数/环境错误。
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_ROOT = SKILL_ROOT / "resources/template/app-store-screenshots"
TEMPLATE_SRC = TEMPLATE_ROOT / "src"
AUDIT = SKILL_ROOT / "scripts/audit_editor_patch.py"


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def recorded_hash(patches: Path) -> str | None:
    version = patches / "TEMPLATE_VERSION"
    if not version.is_file():
        return None
    for line in version.read_text(encoding="utf-8").splitlines():
        if line.startswith("src_sha256="):
            return line.split("=", 1)[1].strip()
    return None


def normalize_patch(text: str) -> str:
    """Rewrite absolute `--- template/src/...` headers to `a/...` + `b/...`.

    Existing patches are generated with `diff -ruN <abs-template>/src <abs-editor>/src`
    so they cannot be applied with a single -p count. Normalizing to a/ and b/ lets
    `patch -p1` apply the diff to a staging tree regardless of where it lives.
    """
    if "Binary files " in text:
        raise ValueError("patch contains binary files; resolve manually")
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("--- ") or line.startswith("+++ "):
            prefix = line[:4]
            target = line[4:].strip().split("\t", 1)[0]
            if target == "/dev/null":
                out.append(f"{prefix}/dev/null\n")
                continue
            if target.startswith(("a/", "b/")):
                out.append(f"{prefix}{target}\n")
                continue
            marker = "/src/"
            idx = target.rfind(marker)
            if idx < 0:
                raise ValueError(f"patch header does not contain /src/: {target}")
            rel = target[idx + len(marker):]
            side = "a" if prefix == "--- " else "b"
            out.append(f"{prefix}{side}/{rel}\n")
        else:
            out.append(line)
    return "".join(out)


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)


def diff_patch(template_src: Path, src: Path, out: Path) -> str:
    result = run(["diff", "-ruN", str(template_src), str(src)])
    if result.returncode not in (0, 1):
        raise RuntimeError(f"diff failed ({result.returncode}): {result.stderr}")
    text = result.stdout
    out.write_text(text, encoding="utf-8")
    return text


def audit_patch(patch: Path, allows: list[str]) -> int:
    if not patch.is_file() or not patch.read_text(encoding="utf-8").strip():
        return 0
    cmd = [
        sys.executable,
        str(AUDIT),
        "--patch",
        str(patch),
        "--template",
        str(TEMPLATE_SRC),
    ]
    for name in allows:
        cmd.extend(["--allow", name])
    result = run(cmd)
    sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode


def resolve_workspaces(args: argparse.Namespace) -> list[Path]:
    raw: list[Path] = []
    if args.workspace:
        raw.extend(Path(p).expanduser() for p in args.workspace)
    if args.app_root:
        for root in (Path(p).expanduser() for p in args.app_root):
            candidate = root / "asc-workspace"
            raw.append(candidate if candidate.exists() else root)

    if not raw:
        cwd = Path.cwd()
        if (cwd / "editor/src").is_dir():
            raw.append(cwd)
        elif (cwd / "asc-workspace/editor/src").is_dir():
            raw.append(cwd / "asc-workspace")
        else:
            raise SystemExit("找不到 workspace：请在 asc-workspace/ 下运行，或传 --app-root/--workspace")

    out: list[Path] = []
    for path in dict.fromkeys(raw):
        ws = path.resolve()
        if (ws / "app-store-screenshots/src").is_dir() and not (ws / "editor/src").is_dir():
            raise SystemExit(f"{ws} 是 legacy scaffold；先运行 migrate_workspace.py，再升级模板")
        if not (ws / "editor/src").is_dir():
            raise SystemExit(f"{ws} 下没有 editor/src，无法升级")
        out.append(ws)
    return out


def plan_workspace(ws: Path, timestamp: str, backup_root: Path | None, allows: list[str], confirm: bool) -> int:
    editor = ws / "editor"
    src = editor / "src"
    patches = editor / "patches"
    if not patches.is_dir():
        raise SystemExit(f"{ws}: 缺少 editor/patches/；不支持没有补丁包的 workspace")

    current = tree_hash(TEMPLATE_SRC)
    old = recorded_hash(patches)
    patch_files = sorted(patches.glob("*.patch"))
    print(f"\n== {ws}")
    print(f"   template sha256: {current[:16]}…")
    print(f"   recorded sha256: {(old[:16] + '…') if old else 'missing'}")
    print(f"   local patches:   {len(patch_files)}")
    if old == current:
        print("   已是最新模板；未改动。")
        return 0

    path_tag = hashlib.sha1(str(ws).encode()).hexdigest()[:8]
    backup = (backup_root or ws / ".cache/template-update") / f"{ws.name}-{path_tag}-{timestamp}"
    work = ws / ".cache/template-update" / f"{timestamp}-work"
    stage = work / "src"
    print(f"   backup:          {backup}")
    print(f"   staging:         {work}")

    if not confirm:
        print("   dry-run：未应用 patch；加 --confirm 执行。")
        return 0

    # Work area is under ignored .cache/. Never touch the live src until audit passes.
    if work.exists():
        shutil.rmtree(work)
    stage.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(TEMPLATE_SRC, stage)

    for index, patch_path in enumerate(patch_files, 1):
        normalized = work / f"apply-{index:04d}.patch"
        try:
            normalized.write_text(normalize_patch(patch_path.read_text(encoding="utf-8")), encoding="utf-8")
        except ValueError as exc:
            print(f"   ✗ {patch_path.name}: {exc}")
            return 1
        result = run(["patch", "-p1", "-N", "-f", "-i", str(normalized)], cwd=stage)
        if result.returncode != 0:
            print(result.stdout)
            print(result.stderr, file=sys.stderr)
            print(f"   ✗ {patch_path.name} 无法应用到新模板；staging 保留在 {work}")
            print(
                "   旧 patch 里可能混有「旧模板退版」（例如把 LocalizedText 改回 string、"
                "删掉 pickScreenshot）。不要把 .rej 逐条塞回去：\n"
                "   按 references/git-boundary.md 的「patch 冲突：三路合并」重建 base，"
                "只保留真正的本地改动。"
            )
            return 1
        rejects = list(stage.rglob("*.rej"))
        if rejects:
            print(f"   ✗ {patch_path.name}: 有 {len(rejects)} 个 .rej，staging 保留在 {work}")
            for reject in rejects[:10]:
                print(f"     {reject.relative_to(stage)}")
            print(
                "   不要把 .rej 逐条塞回去：旧 patch 可能包含旧模板退版。"
                "按 references/git-boundary.md 的「patch 冲突：三路合并」处理。"
            )
            return 1
        print(f"   ✓ applied {patch_path.name}")

    audit_patch_path = work / "audit.patch"
    diff_patch(TEMPLATE_SRC, stage, audit_patch_path)
    audit_rc = audit_patch(audit_patch_path, allows)
    if audit_rc != 0:
        print(f"   ✗ 补丁审计未通过；staging 保留在 {work}")
        return 1

    backup.mkdir(parents=True, exist_ok=True)
    if (backup / "src").exists():
        shutil.rmtree(backup / "src")
    shutil.copytree(src, backup / "src")
    if (backup / "patches").exists():
        shutil.rmtree(backup / "patches")
    shutil.copytree(patches, backup / "patches")

    new_src = editor / f".src-new-{timestamp}"
    if new_src.exists():
        shutil.rmtree(new_src)
    shutil.copytree(stage, new_src)
    try:
        shutil.rmtree(src)
        new_src.rename(src)
    except Exception:
        # Put the previous src back; the backup is the final fallback.
        if not src.exists() and (backup / "src").is_dir():
            shutil.copytree(backup / "src", src)
        raise

    for stale in patches.glob("*.patch"):
        stale.unlink()
    (patches / "00-no-local-changes.md").unlink(missing_ok=True)
    canonical = patches / "0001-local-src.patch"
    if diff_patch(TEMPLATE_SRC, src, canonical).strip():
        pass
    else:
        canonical.unlink(missing_ok=True)
        (patches / "00-no-local-changes.md").write_text(
            "本地 src 与新模板一致（diff 为空），无需补丁。\n", encoding="utf-8"
        )
    (patches / "TEMPLATE_VERSION").write_text(
        "template=resources/template/app-store-screenshots\n"
        f"src_sha256={tree_hash(TEMPLATE_SRC)}\n",
        encoding="utf-8",
    )

    print("   ✓ 已更新 editor/src，重生成 patch 与 TEMPLATE_VERSION")
    print("   下一步：cd editor && bun install && bun run build")
    print("   然后重开编辑器，全量重导截图并跑门 3/4（模板改动会改变像素）。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app-root", action="append", default=[], help="App 根目录（其下有 asc-workspace/）")
    ap.add_argument("--workspace", action="append", default=[], help="直接指定 asc-workspace 目录")
    ap.add_argument("--confirm", action="store_true", help="真正写入（默认 dry-run）")
    ap.add_argument("--backup-dir", default=None, help="备份根目录；默认 <ws>/.cache/template-update/")
    ap.add_argument("--allow", action="append", default=[], help="审计允许删除的导出名（可重复）")
    args = ap.parse_args()

    if not TEMPLATE_SRC.is_dir():
        print(f"找不到模板 src: {TEMPLATE_SRC}", file=sys.stderr)
        return 2
    if not AUDIT.is_file():
        print(f"找不到审计脚本: {AUDIT}", file=sys.stderr)
        return 2
    for tool in ("diff", "patch"):
        if shutil.which(tool) is None:
            print(f"缺少命令: {tool}", file=sys.stderr)
            return 2

    workspaces = resolve_workspaces(args)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    rc = 0
    for ws in workspaces:
        try:
            rc = max(rc, plan_workspace(ws, timestamp, Path(args.backup_dir).expanduser() if args.backup_dir else None, args.allow, args.confirm))
        except SystemExit as exc:
            print(f"✗ {exc}", file=sys.stderr)
            rc = max(rc, 2)
    return rc


if __name__ == "__main__":
    sys.exit(main())

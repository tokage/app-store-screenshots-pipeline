#!/usr/bin/env python3
"""Audit a local `src/` patch for accidental capability *removal*.

Why this exists
---------------
`editor/src/` is not tracked: it is regenerated from the skill template, and every
local change has to be captured in `editor/patches/*.patch` as `diff -ruN template
src`. That diff direction makes **"the template gained a feature"** and **"the local
copy lost a feature"** look identical in the patch body — both appear as a `-`/`+`
pair. Twice now a project has silently shipped an editor weaker than the template it
was generated from (a whole `pickScreenshot()` gone, `LocalizedText` demoted to
`string`, upload no longer locale-scoped), and nothing in the pipeline noticed.

This script reads the patch and answers one question: *did we delete an exported
symbol and never bring it back?* A deletion is not automatically wrong — a project
may legitimately drop something — so blocking findings can be waived by name.

Usage
-----
    python3 scripts/audit_editor_patch.py                          # auto-discover patches
    python3 scripts/audit_editor_patch.py --patch p/0001.patch      # one file
    python3 scripts/audit_editor_patch.py --allow pickScreenshot    # deliberate removal
    python3 scripts/audit_editor_patch.py --fail-on-drift           # CI: template must be current
    python3 scripts/audit_editor_patch.py --json

Exit codes
----------
    0  no blocking findings (warnings may still be printed)
    1  at least one blocking finding, or --fail-on-drift saw a stale TEMPLATE_VERSION
    2  patch file missing/unreadable, or --patch path does not exist
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_SRC = SKILL_ROOT / "resources/template/app-store-screenshots/src"

# `export function foo`, `export const foo`, `export type Foo`, `export interface Foo`,
# `export class Foo`, `export async function foo`.
EXPORT_RE = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|const|let|var|class|type|interface|enum)\s+"
    r"([A-Za-z_$][\w$]*)"
)

# Identifiers worth flagging when they vanish: camelCase (`pickScreenshot`) or
# PascalCase (`LocalizedText`). Deliberately NOT "any word": prose and CSS keys live in
# the same diff and would drown the signal.
IDENT_RE = re.compile(r"\b([a-z][a-z0-9]*[A-Z][A-Za-z0-9]*|[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*)\b")

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

# Host API names that show up in any diff and mean nothing on their own.
NOISE = {
    "localStorage", "sessionStorage", "document", "window", "navigator",
    "console", "className", "innerHTML", "textContent", "requestAnimationFrame",
    "cancelAnimationFrame", "getBoundingClientRect", "devicePixelRatio",
}


@dataclass
class FileDiff:
    path: str
    removed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    removed_exports: list[tuple[str, int]] = field(default_factory=list)  # (name, line)


def rel(path: str) -> str:
    """Trim the machine-specific prefix and the `diff -u` trailing timestamp."""
    path = path.split("\t")[0].strip()
    marker = "/src/"
    idx = path.find(marker)
    return path[idx + len(marker):] if idx >= 0 else Path(path).name


def parse_patch(text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    new_line = 0
    for raw in text.splitlines():
        if raw.startswith("--- "):
            continue
        if raw.startswith("+++ "):
            current = FileDiff(path=rel(raw[4:].strip()))
            files.append(current)
            continue
        if raw.startswith("\\ No newline"):
            continue
        m = HUNK_RE.match(raw)
        if m:
            new_line = int(m.group(1))
            continue
        if current is None or not raw:
            continue
        tag, body = raw[0], raw[1:]
        if tag == "-":
            current.removed.append(body)
            em = EXPORT_RE.match(body)
            if em:
                current.removed_exports.append((em.group(1), new_line))
        elif tag == "+":
            current.added.append(body)
            new_line += 1
        else:
            new_line += 1
    return files


def tree_hash(root: Path) -> str:
    """Same algorithm as scripts/migrate_workspace.py::tree_hash."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(str(path.relative_to(root)).encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def read_version_hash(version: Path) -> str | None:
    if not version.is_file():
        return None
    for line in version.read_text(encoding="utf-8").splitlines():
        if line.startswith("src_sha256="):
            return line.split("=", 1)[1].strip()
    return None


def recorded_template_hash(patch: Path) -> str | None:
    return read_version_hash(patch.parent / "TEMPLATE_VERSION")


def audit(patch_paths: list[Path], allow: set[str], template_src: Path) -> dict:
    blocking: list[dict] = []
    warnings: list[dict] = []
    per_file: list[dict] = []

    for patch_path in patch_paths:
        text = patch_path.read_text(encoding="utf-8")
        files = parse_patch(text)
        # Everything added anywhere in this patch, used to decide whether a name
        # survives in a different file (e.g. a helper moved to lib/).
        added_blob = "\n".join(line for f in files for line in f.added)
        removed_blob = "\n".join(line for f in files for line in f.removed)

        # Reverse-direction guard: `diff -ruN template src` must have the template on
        # the `---` side. If the `+++` side points into the template, someone diffed
        # src → template and the whole patch reads backwards.
        if "resources/template/" in text.split("@@")[0] and "+++ " in text:
            headers = [l for l in text.splitlines() if l.startswith("+++ ")]
            if any("resources/template/" in h for h in headers):
                blocking.append({
                    "kind": "reverse-direction",
                    "file": patch_path.name,
                    "detail": "patch targets the skill template (+++ side is resources/template/...); "
                              "expected diff -ruN <template>/src <editor>/src",
                })

        for f in files:
            if not f.removed and not f.added:
                continue
            per_file.append({
                "file": f.path,
                "added": len(f.added),
                "removed": len(f.removed),
                "net": len(f.added) - len(f.removed),
            })
            for name, line in f.removed_exports:
                if name in allow:
                    continue
                # A move shows up as `export ...` deletion in one file and the same
                # export in another; only flag when the name never comes back.
                if re.search(rf"export\s+(?:default\s+)?(?:async\s+)?(?:function|const|let|var|class|type|interface|enum)\s+{re.escape(name)}\b", added_blob):
                    continue
                blocking.append({
                    "kind": "export-removed",
                    "file": f.path,
                    "line": line,
                    "name": name,
                    "detail": f"export `{name}` deleted and not re-declared anywhere in the patch",
                })

        if removed_blob:
            candidates = set(IDENT_RE.findall(removed_blob))
            for name in sorted(candidates):
                if name in allow or name in added_blob or name in NOISE:
                    continue
                if re.search(rf"export\s+\w+\s+{re.escape(name)}\b", added_blob):
                    continue
                warnings.append({
                    "kind": "identifier-gone",
                    "file": patch_path.name,
                    "name": name,
                    "detail": f"`{name}` appears only on the removed side",
                })

        recorded = recorded_template_hash(patch_path)
        if recorded and template_src.is_dir():
            current = tree_hash(template_src)
            if current != recorded:
                warnings.append({
                    "kind": "template-drift",
                    "file": patch_path.name,
                    "detail": (f"template src changed since this patch was generated "
                               f"(recorded {recorded[:12]}…, now {current[:12]}…); "
                               f"regenerate the patch and TEMPLATE_VERSION before applying"),
                    "recorded": recorded,
                    "current": current,
                })

    return {"blocking": blocking, "warnings": warnings, "files": per_file}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patch", action="append", default=None,
                    help="patch file (repeatable). Default: <ws>/editor/patches/*.patch, then ./editor/patches/*.patch")
    ap.add_argument("--template", default=str(TEMPLATE_SRC), help="template src dir for drift check")
    ap.add_argument("--allow", action="append", default=[], help="symbol name that may be removed on purpose")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--fail-on-drift",
        action="store_true",
        help="exit 1 when TEMPLATE_VERSION's src_sha256 differs from the current template src",
    )
    args = ap.parse_args()

    if args.patch:
        patches = [Path(p).expanduser() for p in args.patch]
    else:
        candidates: list[Path] = []
        patch_dirs: list[Path] = []
        for base in (Path.cwd(), *Path.cwd().parents):
            for d in (base / "editor/patches", base / "asc-workspace/editor/patches"):
                if d.is_dir():
                    patch_dirs.append(d)
                    candidates.extend(sorted(d.glob("*.patch")))
            if candidates:
                break
        patches = candidates
        if not patches:
            version = next(
                (d / "TEMPLATE_VERSION" for d in patch_dirs if (d / "TEMPLATE_VERSION").is_file()),
                None,
            )
            if version is not None:
                recorded = read_version_hash(version)
                current = tree_hash(Path(args.template).expanduser())
                if recorded == current:
                    print("clean: no local patch; TEMPLATE_VERSION matches the current template")
                    return 0
                detail = (f"TEMPLATE_VERSION records {(recorded or 'nothing')[:12]}…, "
                          f"template is {current[:12]}…")
                if args.fail_on_drift:
                    print(f"[DRIFT] {version} {detail}", file=sys.stderr)
                    print(
                        "模板已更新：先跑 scripts/update_template.py --confirm 升级本 workspace，"
                        "再重生成 patch/重导截图。",
                        file=sys.stderr,
                    )
                    return 1
                print(f"[warn] {version} {detail}")
                return 0
            print("audit_editor_patch: no patch found (pass --patch, or run inside a workspace)", file=sys.stderr)
            return 2

    missing = [p for p in patches if not p.is_file()]
    if missing:
        for p in missing:
            print(f"audit_editor_patch: missing {p}", file=sys.stderr)
        return 2

    report = audit(patches, set(args.allow), Path(args.template).expanduser())

    drift = [w for w in report["warnings"] if w["kind"] == "template-drift"]
    if args.fail_on_drift and drift:
        if not args.json:
            for item in report["blocking"]:
                loc = item.get("file", "")
                line = f":{item['line']}" if item.get("line") else ""
                print(f"[BLOCKING] {loc}{line} {item['detail']}")
            for item in drift:
                print(f"[DRIFT] {item.get('file','')} {item['detail']}", file=sys.stderr)
            print(
                "模板已更新：先跑 scripts/update_template.py --confirm 升级本 workspace，"
                "再重生成 patch/重导截图。",
                file=sys.stderr,
            )
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"patches: {', '.join(p.name for p in patches)}")
        for f in report["files"]:
            print(f"  {f['file']:<40} +{f['added']:<4} -{f['removed']:<4} net {f['net']:+d}")
        for item in report["blocking"]:
            loc = item.get("file", "")
            line = f":{item['line']}" if item.get("line") else ""
            print(f"[BLOCKING] {loc}{line} {item['detail']}")
        for item in report["warnings"]:
            print(f"[warn]     {item.get('file','')} {item['detail']}")
        if not report["blocking"] and not report["warnings"]:
            print("clean: no capability removed")

    return 1 if report["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())

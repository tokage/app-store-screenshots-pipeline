#!/usr/bin/env python3
"""从项目推导语言计划，并传播到合同 / listing / 截图 / 美化工程。

语言有三个来源，职责不同：

  UI 语言     xcstrings / *.lproj / pbxproj knownRegions   App 实际支持哪些语言
  商店语言    ASC 元数据 version/<ver>/*.json             App Store 当前有哪些本地化
  交付语言    UI ∩ 商店（按映射）                          本轮截图/listing/美化真正要出的区

规则：
- UI 语言全部来自项目，不写死；商店没有对应本地化的 UI 语言记入 `excluded`（不静默丢）。
- `capture`（抓图目录/语言码）、`editor`（美化工程 locale 键）、`listing.locales`（本版交付）
  都由交付语言派生，并检查 Snapfile / deck / listing / metadata 是否一致。
- 商店扩语种后重跑本脚本：deck 缺该语种文案、Snapfile 缺该语种时直接报出来，由运行时问用户，
  不自动补空文案。

用法：
  python3 scripts/locale_plan.py --app-root ~/Projects/MyApp                # 只打印计划
  python3 scripts/locale_plan.py --app-root ~/Projects/MyApp --write        # 写合同+listing
  python3 scripts/locale_plan.py --app-root ~/Projects/MyApp --write --patch-snapfile
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import contract as C  # noqa: E402

SKIP_DIRS = {"node_modules", ".git", ".build", "DerivedData", ".next",
             "Pods", "asc-workspace", ".cache", "build"}
FASTLANE_LANG = {  # ASC 码 → 常见 fastlane 语言目录名
    "ja": "ja-JP", "ko": "ko-KR", "en-US": "en-US", "zh-Hans": "zh-Hans",
    "zh-Hant": "zh-Hant",
}


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def walk_project_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        yield Path(dirpath), filenames


def read_ui_languages(root: Path, pbx: dict):
    sources = {}
    codes = set()

    def add(code: str, source: str):
        code = (code or "").strip()
        if not code or code in ("Base", "en-US"):
            # en-US 是 ASC 码，不是工程内部码；工程里通常写 en
            pass
        if code and code != "Base":
            codes.add(code)
            sources.setdefault(code, source)

    for code in pbx.get("knownRegions") or []:
        add(code, rel(pbx.get("source", root), root))
    for dirpath, filenames in walk_project_files(root):
        path = Path(dirpath)
        if path.suffix == ".lproj":
            add(path.stem, rel(path, root))
        for name in filenames:
            if not name.endswith(".xcstrings"):
                continue
            file_path = path / name
            try:
                data = json.loads(C.read_text(file_path))
            except json.JSONDecodeError:
                continue
            for key in _xcstrings_locales(data):
                add(key, rel(file_path, root))
    return sorted(codes), sources


def _xcstrings_locales(data) -> set:
    found = set()

    def walk(obj):
        if isinstance(obj, dict):
            localizations = obj.get("localizations")
            if isinstance(localizations, dict):
                found.update(localizations.keys())
            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(data)
    return found


def read_store_locales(root: Path, contract: dict, version: str):
    meta = contract.get("ascMetadata") or {}
    root_rel = meta.get("root")
    candidates = []
    if root_rel:
        candidates.append(root / root_rel)
    detected = C.detect_metadata(root)
    if detected.get("canonicalAbs"):
        candidates.append(detected["canonicalAbs"])
    source = None
    for base in candidates:
        if not base.is_dir():
            continue
        vdir = base / meta.get("versionDir", "version") / version if version else None
        if vdir and vdir.is_dir():
            files = sorted(f.stem for f in vdir.glob("*.json"))
            if files:
                return files, rel(vdir, root)
        versions = base / meta.get("versionDir", "version")
        if versions.is_dir():
            dirs = sorted([p for p in versions.iterdir() if p.is_dir()],
                          key=lambda p: C.version_key(p.name))
            if dirs:
                files = sorted(f.stem for f in dirs[-1].glob("*.json"))
                if files:
                    return files, rel(dirs[-1], root)
        app_info = base / meta.get("appInfoDir", "app-info")
        if app_info.is_dir():
            files = sorted(f.stem for f in app_info.glob("*.json") if f.stem != "default")
            if files:
                return files, rel(app_info, root)
    return [], source


def read_deck(root: Path):
    for rel_path in ("asc-workspace/editor/app-store-screenshots.json",
                     "app-store-screenshots/app-store-screenshots.json"):
        path = root / rel_path
        if path.is_file():
            try:
                return path, json.loads(C.read_text(path))
            except json.JSONDecodeError:
                continue
    return None, {}


def derive_capture(locales, contract_map, existing_capture):
    capture = []
    for asc in locales:
        found = next((code for code in existing_capture
                      if contract_map.get(code, code) == asc), None)
        if not found:
            found = next((code for code, mapped in contract_map.items()
                          if mapped == asc and code in existing_capture), None)
        capture.append(found or FASTLANE_LANG.get(asc, asc))
    return capture


def derive_editor(locales, contract_map, deck_locales):
    editor = []
    for asc in locales:
        found = next((code for code in deck_locales
                      if contract_map.get(code) == asc), None)
        if found:
            editor.append(found)
            continue
        found = next((code for code, mapped in contract_map.items()
                      if mapped == asc), None)
        if found:
            editor.append(found)
            continue
        # 兜底：去掉区域码，zh-Hans/zh-Hant/ja 保留
        editor.append(asc if asc.startswith("zh-") or asc in ("ja", "ko") else asc.split("-")[0])
    return editor


def build_plan(root: Path):
    contract_path = root / "asc-workspace/asc-contract.json"
    if not contract_path.is_file():
        contract_path = root / "fastlane/asc-contract.json"
    contract = {}
    if contract_path.is_file():
        contract = json.loads(C.read_text(contract_path))
    version = (contract.get("app") or {}).get("version", "")
    pbx = C.parse_pbxproj(root)
    snap = C.parse_snapfile(root)
    run_locales, run_source = C.parse_run_locales(root)

    ui, ui_sources = read_ui_languages(root, pbx)
    store, store_source = read_store_locales(root, contract, version)
    deck_path, deck = read_deck(root)
    deck_locales = [str(x) for x in (deck.get("locales") or [])]
    contract_map = dict((contract.get("locales") or {}).get("map") or {})

    # 补全 UI → ASC 映射（商店扩语种时直接用）
    for code in ui:
        contract_map.setdefault(code, C.ASC_MAP.get(code) or code)
    for code in store:
        contract_map.setdefault(code, code)

    mapped_ui = {}
    for code in ui:
        mapped_ui.setdefault(contract_map.get(code, code), []).append(code)
    deliver = [asc for asc in store if asc in mapped_ui]
    store_only = [asc for asc in store if asc not in mapped_ui]
    excluded = [code for code in ui if contract_map.get(code) not in store]
    existing_capture = [str(x) for x in (contract.get("locales") or {}).get("capture") or []]
    capture = derive_capture(deliver, contract_map, existing_capture)
    editor = derive_editor(deliver, contract_map, deck_locales)

    checks = []
    deck_missing = [code for code in editor if code not in deck_locales]
    if deck_missing:
        checks.append("error: 美化工程 locales 缺 %s（先补文案再出图）" % deck_missing)
    target_devices = {
        str(p.get("editorDevice")) for p in
        ((contract.get("devices") or {}).get("profiles") or {}).values()
        if p.get("editorDevice")
    } or {str(deck.get("device") or "")}
    if deck_locales:
        for device, slides in (deck.get("slidesByDevice") or {}).items():
            if device not in target_devices:
                continue
            for i, slide in enumerate(slides or [], 1):
                for key in ("label", "headline"):
                    localized = slide.get(key) or {}
                    missing = [code for code in editor if not localized.get(code)]
                    if missing:
                        checks.append("error: deck %s 第 %d 格 %s 缺 %s"
                                      % (device, i, key, missing))
    snap_langs = [x for x in (snap.get("languages") or []) if x]
    if snap_langs and set(snap_langs) != set(capture):
        checks.append("warn: Snapfile languages=%s ≠ 交付 capture=%s（改 Snapfile 或说明）"
                      % (snap_langs, capture))
    if run_locales and set(run_locales) != set(capture):
        checks.append("warn: run_locales 默认=%s ≠ 交付 capture=%s" % (run_locales, capture))
    listing_path = root / "asc-workspace/listing.json"
    if not listing_path.is_file():
        listing_path = root / "listing.json"
    listing_locales = []
    if listing_path.is_file():
        try:
            listing_locales = json.loads(C.read_text(listing_path)).get("locales") or []
        except json.JSONDecodeError:
            listing_locales = []
        if set(listing_locales) != set(deliver):
            checks.append("warn: listing.locales=%s ≠ 交付 ASC=%s" % (listing_locales, deliver))
    if store_only:
        checks.append("warn: ASC 有本地化但 UI 无此语言：%s（确认是否要补 UI 翻译）" % store_only)
    if excluded:
        checks.append("info: App 支持但商店暂无本地化（本轮不出图）：%s" % excluded)
    if not deliver:
        checks.append("error: 交付语言为空（UI 与商店无交集）")

    plan = {
        "appRoot": str(root),
        "version": version,
        "sources": {
            "ui": ui_sources,
            "store": store_source,
            "deck": rel(deck_path, root) if deck_path else "",
            "snapfile": rel(snap.get("source", root), root) if snap.get("source") else "",
        },
        "ui": ui,
        "store": store,
        "deliver": deliver,
        "excluded": excluded,
        "storeOnly": store_only,
        "capture": capture,
        "editor": editor,
        "map": contract_map,
        "deckLocales": deck_locales,
        "listingLocales": listing_locales,
        "checks": checks,
    }
    return plan, contract_path, listing_path, contract


def print_plan(plan: dict):
    print("▶ 语言计划：%s  v%s" % (plan["appRoot"], plan["version"] or "?"))
    print("  UI（项目支持）  %s" % plan["ui"])
    print("  商店（ASC）     %s" % plan["store"])
    print("  本轮交付        %s" % plan["deliver"])
    print("  capture         %s" % plan["capture"])
    print("  editor          %s" % plan["editor"])
    print("  排除（商店无）  %s" % plan["excluded"])
    if plan["storeOnly"]:
        print("  商店有/UI无     %s" % plan["storeOnly"])
    print("  来源            ui=%s store=%s deck=%s snapfile=%s"
          % (plan["sources"]["ui"], plan["sources"]["store"],
             plan["sources"]["deck"], plan["sources"]["snapfile"]))
    for item in plan["checks"]:
        print("  - " + item)


def write_back(plan: dict, contract_path: Path, listing_path: Path, contract: dict,
               patch_snapfile: bool, root: Path):
    if contract_path.is_file():
        contract = json.loads(C.read_text(contract_path))
        locales = contract.setdefault("locales", {})
        locales["ui"] = plan["ui"]
        locales["excluded"] = plan["excluded"]
        locales["capture"] = plan["capture"]
        locales["editor"] = plan["editor"]
        locales["asc"] = plan["deliver"]
        locales["map"] = plan["map"]
        contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        print("✓ 合同 locales 已更新：%s" % rel(contract_path, root))
    if listing_path.is_file():
        listing = json.loads(C.read_text(listing_path))
        listing["locales"] = plan["deliver"]
        listing_path.write_text(json.dumps(listing, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
        print("✓ listing.locales 已更新：%s" % rel(listing_path, root))
    if patch_snapfile:
        snapfile = root / "fastlane/Snapfile"
        if snapfile.is_file():
            text = C.read_text(snapfile)
            block = "languages([\n" + "".join('  "%s",\n' % c for c in plan["capture"]) + "])"
            new_text, n = re.subn(r"languages\(\s*\[[^\]]*\]\s*\)", block, text, count=1)
            if not n:
                new_text, n = re.subn(r"%w\[[^\]]*\]",
                                      "%w[" + " ".join(plan["capture"]) + "]", text, count=1)
            if n:
                snapfile.write_text(new_text, encoding="utf-8")
                print("✓ Snapfile languages 已更新：%s" % rel(snapfile, root))
            else:
                print("! Snapfile 里没找到 languages(...) / %w[...]，未改写", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description="从项目推导语言计划并传播到合同/listing")
    ap.add_argument("--app-root", required=True)
    ap.add_argument("--write", action="store_true", help="写回合同 locales 与 listing.locales")
    ap.add_argument("--patch-snapfile", action="store_true",
                    help="同时把 Snapfile languages 改为交付抓图语言（默认只报告）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    root = Path(args.app_root).expanduser().resolve()
    if not root.is_dir():
        print("✗ App 根不存在：%s" % root, file=sys.stderr)
        return 2
    plan, contract_path, listing_path, contract = build_plan(root)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print_plan(plan)
    errors = [c for c in plan["checks"] if c.startswith("error:")]
    if args.write and not errors:
        write_back(plan, contract_path, listing_path, contract, args.patch_snapfile, root)
    elif args.write and errors:
        print("✗ 有 error，未写回；先补齐 deck 文案/商店本地化", file=sys.stderr)
        return 1
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

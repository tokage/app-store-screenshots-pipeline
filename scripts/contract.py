#!/usr/bin/env python3
"""asc-contract：每个 App 项目一份的流水线合同（读取 / 校验 / 草稿）。

为什么需要它
------------
技能原先假设项目里存在 `listing.json`、`fastlane/device-profiles.json`、`asc-metadata/`
三套固定路径，但真实项目的布局、语言码、设备载体、格数各不相同。结果是每次运行都要
现场反推项目事实，推错一步就静默出错。合同把「项目事实」收进**项目自己的仓库**
（`fastlane/asc-contract.json`），技能只保留 schema 与读取器——数据在项目，能力在技能。

子命令
------
  validate --contract fastlane/asc-contract.json     校验（exit 1 = 有 error）
  show     --contract ... [--json]                   打印展开后的合同（路径按 App 根解析）
  draft    --app-root ~/Projects/MyApp         只读扫描项目，打印合同草稿（不写任何文件）

退出码：0 通过；1 校验失败/草稿不可用；2 用法或文件错误。

注意：draft 只读项目文件，**绝不写入** App 项目；确认后再由人把输出落到
`<app-root>/fastlane/asc-contract.json`。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "1.0"

TOP_ALLOWED = {
    "schemaVersion", "draft", "projectId", "generatedAt", "app", "ascMetadata",
    "locales", "frames", "devices", "commands", "paths", "workspace", "isolation",
    "knownQuirks", "provenance", "review", "notes",
}
NESTED_ALLOWED = {
    "app": {"name", "displayName", "bundleId", "scheme", "appId", "version",
            "versionSource", "projectFile"},
    "ascMetadata": {"root", "layout", "versionDir", "appInfoDir", "liveDir"},
    "locales": {"capture", "editor", "asc", "map", "ui", "excluded"},
    "frames": {"count", "slugs", "byDevice", "notes"},
    "devices": {"profileSource", "active", "profiles", "profilesPath"},
    "commands": {"capture", "pose", "install", "seed", "clean", "captureManagesPose"},
    "paths": {"shotsDir", "beautifiedDir", "scaffold", "uploadDir"},
    "workspace": {"root", "layoutVersion", "legacy", "editor", "patches",
                  "engineVersion", "capture", "beautified", "upload", "reports",
                  "review", "cache"},
    "isolation": {"editorPort", "storageKey", "cacheDir", "simulator", "derivedData"},
    "profile": {"name", "simType", "runtime", "ascType", "pixels", "shotsDir",
                "beautifiedDir", "udidFile", "editorDevice", "exportSize", "seedDir",
                "foldable"},
    "quirk": {"id", "note", "source", "appliesTo"},
    "review": {"conflicts", "missing", "notes"},
}
LAYOUTS = {"three-dir", "asc-metadata", "fastlane-asc-metadata", "none"}
VERSION_SOURCES = {"pbxproj", "asc", "manual"}
PROFILE_SOURCES = {"device-profiles.json", "inline-script", "snapfile"}

QUIRK_MARKERS = [
    ("sandbox-privilege",
     r"提权|apply2files|Library/Logs|dangerouslyDisableSandbox|SAFE_DELETE",
     "fastlane 必须前台+提权；后台发起会败在 ~/Library/Logs 或 DerivedData 日志清理。"),
    ("delete-guard",
     r"clear_previous_screenshots|递归删除|safe-delete|删除.{0,6}拦",
     "递归删除会被安全策略拦；清理旧产物用 mv，不用 rm -rf / 不开启递归删除。"),
    ("pose-runtime-guard",
     r"--keep|姿态守卫|运行中.{0,8}折回",
     "xcodebuild/snapshot 运行中会把 Duo 折回外屏；姿态需要运行中守卫，且守卫日志不得丢弃。"),
    ("no-shutdown-reset",
     r"Data Migration Failed|shutdown.{0,6}boot|不要用.{0,6}shutdown",
     "Duo 上 shutdown→boot 会 Data Migration Failed；轻复位用 simctl terminate，真重置 erase 后重播种子。"),
    ("frozen-framebuffer",
     r"帧缓冲冻结|逐字节相同|两次.{0,16}md5.{0,16}不同|md5.{0,16}不变",
     "27.x runtime 可能帧缓冲冻结：bootstatus 报 already booted 不代表可用，判据是两次截图 md5 不同。"),
]

PREFIX_ASSIGN_RE = re.compile(r"(?:VR|ODM|DEV|ASC)_DEV_([A-Z0-9_]+)='([^']*)'")
PROFILE_HEADER_RE = re.compile(r"^\s{2,}([A-Za-z0-9_.-]+)\)\s*$", re.M)
# 截图文件名：<设备名>-<格号>-<slug>.png。设备名本身含连字符，所以格号锚定在
# 「-两位/三位数字（可带字母）+ 其余」上，且用非贪婪前缀避免吃掉设备名。
FRAME_NAME_RE = re.compile(r"^(.*?)-(\d{2,3}[a-z]?(?:-[A-Za-z0-9]+)*)\.png$")
FIELD_MAP = {
    "NAME": "name", "TYPE": "simType", "RUNTIME": "runtime", "UDID_FILE": "udidFile",
    "ASC_TYPE": "ascType", "PX": "pixels", "SHOTS_DIR": "shotsDir",
    "SEED_DIR": "seedDir", "EDITOR_KEY": "editorDevice", "EXPORT_DIR": "exportSize",
    "BEAUTIFIED_DIR": "beautifiedDir", "FOLDABLE": "foldable",
}
ASC_MAP = {
    "en": "en-US", "en-US": "en-US", "en-GB": "en-GB",
    "de": "de-DE", "es": "es-ES", "es-MX": "es-MX", "fr": "fr-FR",
    "ja": "ja", "ja-JP": "ja", "ko": "ko", "ko-KR": "ko",
    "pt": "pt-BR", "pt-BR": "pt-BR", "zh": "zh-Hans", "zh-Hans": "zh-Hans",
    "zh-Hant": "zh-Hant", "it": "it", "nl": "nl-NL",
}


# ---------------------------------------------------------------- utils

class Issue:
    def __init__(self, level, where, detail):
        self.level = level
        self.where = where
        self.detail = detail

    def as_dict(self):
        return {"level": self.level, "where": self.where, "detail": self.detail}


def fail(msg: str) -> "None":
    print("✗ " + msg, file=sys.stderr)
    raise SystemExit(2)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def load_contract(path: Path) -> dict:
    if not path.is_file():
        fail("找不到合同文件：%s" % path)
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        fail("合同不是合法 JSON：%s（%s）" % (path, exc))


def app_root_for(contract_path: Path) -> Path:
    parent = contract_path.resolve().parent
    return parent.parent if parent.name == "fastlane" else parent


def expand(value, app_root: Path):
    if not isinstance(value, str):
        return value
    out = value.replace("$HOME", str(Path.home())).replace("${HOME}", str(Path.home()))
    out = out.replace("$TMPDIR", "/tmp").replace("${TMPDIR}", "/tmp")
    if out.startswith("~"):
        out = str(Path.home()) + out[1:]
    if out and not out.startswith("/") and not out.startswith("$"):
        return str(app_root / out)
    return out


def version_key(text: str):
    parts = re.split(r"[.\-]", text or "")
    out = []
    for part in parts:
        if part.isdigit():
            out.append(int(part))
        else:
            break
    return tuple(out) or (0,)


def _check_keys(obj, allowed, where, issues):
    if not isinstance(obj, dict):
        return
    for key in obj:
        if key not in allowed:
            issues.append(Issue("error", where, "未知字段 %r（schema 不允许，避免拼写错误被静默忽略）" % key))


def _is_str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def workspace_paths(ws: dict) -> dict:
    """workspace 块 → 实际路径（缺省值基于 root 推导）。"""
    root = (ws.get("root") or "").strip().rstrip("/")
    base = (root + "/") if root else ""
    return {
        "editor": ws.get("editor") or base + "editor",
        "patches": ws.get("patches") or base + "editor/patches",
        "capture": ws.get("capture") or base + "out/capture",
        "beautified": ws.get("beautified") or base + "out/beautified",
        "upload": ws.get("upload") or base + "out/upload",
        "reports": ws.get("reports") or base + "reports",
        "review": ws.get("review") or base + "review",
        "cache": ws.get("cache") or base + ".cache",
    }


# ---------------------------------------------------------------- validate

def validate(data: dict, app_root: Path) -> list:
    issues: list = []
    if not isinstance(data, dict):
        return [Issue("error", "$", "合同顶层必须是对象")]

    _check_keys(data, TOP_ALLOWED, "$", issues)
    for key in ("schemaVersion", "projectId", "app", "ascMetadata", "locales",
                "frames", "devices", "commands"):
        if key not in data:
            issues.append(Issue("error", "$", "缺少必需字段 %r" % key))
    if "paths" not in data and "workspace" not in data:
        issues.append(Issue("error", "$", "paths 与 workspace 至少要有一个（legacy 用 paths，新项目用 workspace）"))
    if issues and any(i.where == "$" and "缺少必需字段" in i.detail for i in issues):
        return issues

    if data.get("schemaVersion") != SCHEMA_VERSION:
        issues.append(Issue("error", "schemaVersion", "必须是 %r，实际 %r"
                            % (SCHEMA_VERSION, data.get("schemaVersion"))))
    project_id = data.get("projectId", "")
    if not isinstance(project_id, str) or not re.match(r"^[a-z0-9][a-z0-9-]*$", project_id or ""):
        issues.append(Issue("error", "projectId", "只允许小写字母/数字/连字符，实际 %r" % project_id))
    if data.get("draft") is True:
        issues.append(Issue("warn", "draft", "draft=true：未确认的草稿，不要用它上传"))

    app = data.get("app") or {}
    _check_keys(app, NESTED_ALLOWED["app"], "app", issues)
    for key in ("name", "bundleId", "scheme"):
        if not isinstance(app.get(key), str) or not app.get(key):
            issues.append(Issue("error", "app." + key, "必须是非空字符串"))
    if not isinstance(app.get("bundleId"), str) or \
            not re.match(r"^[A-Za-z0-9][A-Za-z0-9.-]*$", app.get("bundleId") or ""):
        issues.append(Issue("error", "app.bundleId", "不是合法 bundle id"))
    app_id = app.get("appId", "")
    if not isinstance(app_id, str):
        issues.append(Issue("error", "app.appId", "必须是字符串"))
    elif not app_id:
        issues.append(Issue("warn", "app.appId", "空：截图阶段可用，上传阶段必须是数字 App ID"))
    elif not app_id.isdigit():
        issues.append(Issue("error", "app.appId", "必须是纯数字（ASC App ID），实际 %r" % app_id))
    vs = app.get("versionSource")
    if vs is not None and vs not in VERSION_SOURCES:
        issues.append(Issue("error", "app.versionSource", "必须是 %s 之一" % sorted(VERSION_SOURCES)))
    if vs == "manual" and not app.get("version"):
        issues.append(Issue("error", "app.version", "versionSource=manual 时 version 必填"))

    meta = data.get("ascMetadata") or {}
    _check_keys(meta, NESTED_ALLOWED["ascMetadata"], "ascMetadata", issues)
    if meta.get("layout") not in LAYOUTS:
        issues.append(Issue("error", "ascMetadata.layout", "必须是 %s 之一" % sorted(LAYOUTS)))
    if not isinstance(meta.get("root"), str):
        issues.append(Issue("error", "ascMetadata.root", "必须是字符串（layout=none 可为空）"))
    elif meta.get("layout") != "none" and meta.get("root"):
        if not Path(expand(meta["root"], app_root)).is_dir():
            issues.append(Issue("warn", "ascMetadata.root",
                                "目录不存在（相对 App 根）：%s" % expand(meta["root"], app_root)))
    elif meta.get("layout") != "none" and not meta.get("root"):
        issues.append(Issue("error", "ascMetadata.root", "layout != none 时 root 不能为空"))

    locales = data.get("locales") or {}
    _check_keys(locales, NESTED_ALLOWED["locales"], "locales", issues)
    for key in ("capture", "editor", "asc"):
        if not _is_str_list(locales.get(key)) or not locales.get(key):
            issues.append(Issue("error", "locales." + key, "必须是非空字符串数组"))
    for key in ("ui", "excluded"):
        if locales.get(key) is not None and not _is_str_list(locales[key]):
            issues.append(Issue("error", "locales." + key, "必须是字符串数组"))
    lmap = locales.get("map")
    if _is_str_list(locales.get("ui")) and isinstance(lmap, dict):
        for code in locales["ui"]:
            if code not in lmap:
                issues.append(Issue("warn", "locales.map",
                                    "UI 语言 %r 未映射到 ASC（商店扩语种时会用到）" % code))
    if not isinstance(lmap, dict) or not all(isinstance(v, str) for v in (lmap or {}).values()):
        issues.append(Issue("error", "locales.map", "必须是 项目码→ASC 码 的字符串对象"))
        lmap = {}
    asc_list = locales.get("asc") if _is_str_list(locales.get("asc")) else []
    for key in ("capture", "editor"):
        for code in (locales.get(key) if _is_str_list(locales.get(key)) else []):
            if code not in lmap:
                issues.append(Issue("error", "locales.map",
                                    "%s 里的 %r 没有映射到 ASC 码" % (key, code)))
            elif asc_list and lmap[code] not in asc_list:
                issues.append(Issue("warn", "locales.map",
                                    "%r → %r，但 %r 不在 locales.asc 里"
                                    % (code, lmap[code], lmap[code])))
    for asc in asc_list:
        if not re.match(r"^[A-Za-z]{2,3}(-[A-Za-z]{2,4})?$", asc):
            issues.append(Issue("error", "locales.asc", "不像 ASC locale 码：%r" % asc))

    frames = data.get("frames") or {}
    _check_keys(frames, NESTED_ALLOWED["frames"], "frames", issues)
    count = frames.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        issues.append(Issue("error", "frames.count", "必须是 >=1 的整数"))
    slugs = frames.get("slugs")
    if slugs is not None:
        if not _is_str_list(slugs):
            issues.append(Issue("error", "frames.slugs", "必须是字符串数组"))
        else:
            if len(set(slugs)) != len(slugs):
                issues.append(Issue("error", "frames.slugs", "有重复 slug"))
            if slugs and isinstance(count, int) and len(slugs) != count:
                issues.append(Issue("error", "frames.slugs",
                                    "slug 数 %d ≠ frames.count %d" % (len(slugs), count)))

    devices = data.get("devices") or {}
    _check_keys(devices, NESTED_ALLOWED["devices"], "devices", issues)
    if devices.get("profileSource") not in PROFILE_SOURCES:
        issues.append(Issue("error", "devices.profileSource",
                            "必须是 %s 之一" % sorted(PROFILE_SOURCES)))
    profiles = devices.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        issues.append(Issue("error", "devices.profiles", "必须是非空对象"))
        profiles = {}
    for name, prof in profiles.items():
        if not isinstance(prof, dict):
            issues.append(Issue("error", "devices.profiles." + name, "必须是对象"))
            continue
        _check_keys(prof, NESTED_ALLOWED["profile"], "devices.profiles." + name, issues)
        if not prof.get("name"):
            issues.append(Issue("error", "devices.profiles.%s.name" % name, "必填"))
        for field in ("simType", "runtime", "ascType", "shotsDir", "pixels"):
            if not prof.get(field):
                issues.append(Issue("warn", "devices.profiles.%s.%s" % (name, field),
                                    "空：草稿可接受，运行前必须补"))
        if prof.get("pixels") is not None and not _is_str_list(prof["pixels"]):
            issues.append(Issue("error", "devices.profiles.%s.pixels" % name, "必须是字符串数组"))
        if prof.get("foldable") and _is_str_list(prof.get("pixels")):
            for px in prof["pixels"]:
                try:
                    w, h = (int(x) for x in px.split("x"))
                except (ValueError, TypeError):
                    continue
                if w > h:
                    issues.append(Issue(
                        "warn", "devices.profiles.%s.pixels" % name,
                        "横屏尺寸 %s 写进白名单：躺倒的图会静默通过探针门，只保留竖置" % px))
    active = devices.get("active", [])
    if not _is_str_list(active):
        issues.append(Issue("error", "devices.active", "必须是字符串数组"))
        active = []
    for name in active:
        if name not in profiles:
            issues.append(Issue("error", "devices.active", "档案 %r 不在 devices.profiles" % name))
    if not active:
        issues.append(Issue("warn", "devices.active", "空：本轮跑哪台设备需要用户确认"))
    if devices.get("profilesPath") is not None and not isinstance(devices["profilesPath"], str):
        issues.append(Issue("error", "devices.profilesPath", "必须是字符串"))

    commands = data.get("commands") or {}
    _check_keys(commands, NESTED_ALLOWED["commands"], "commands", issues)
    for key, value in (commands or {}).items():
        if key == "captureManagesPose":
            if not isinstance(value, bool):
                issues.append(Issue("error", "commands.captureManagesPose", "必须是布尔"))
            continue
        if not isinstance(value, str):
            issues.append(Issue("error", "commands." + key, "必须是字符串"))
    if not commands.get("capture"):
        issues.append(Issue("warn", "commands.capture", "空：抓图入口未登记"))
    if any((profiles.get(n) or {}).get("foldable") for n in active) and not commands.get("pose"):
        issues.append(Issue("warn", "commands.pose", "本轮含折叠设备但未登记姿态命令"))

    workspace = data.get("workspace")
    derived = {}
    if workspace is not None:
        if not isinstance(workspace, dict):
            issues.append(Issue("error", "workspace", "必须是对象"))
        else:
            _check_keys(workspace, NESTED_ALLOWED["workspace"], "workspace", issues)
            root = workspace.get("root")
            if not isinstance(root, str) or not root:
                issues.append(Issue("error", "workspace.root", "必须是非空相对路径"))
            elif Path(root).is_absolute() or root.startswith("~"):
                issues.append(Issue("error", "workspace.root",
                                    "必须是相对 App 根的路径，不要写绝对路径或 ~"))
            if workspace.get("layoutVersion") != 2:
                issues.append(Issue("error", "workspace.layoutVersion",
                                    "当前只支持 2（legacy 项目不要写 workspace 块）"))
            if workspace.get("legacy") is not None and not isinstance(workspace["legacy"], bool):
                issues.append(Issue("error", "workspace.legacy", "必须是布尔"))
            for key in ("engineVersion",):
                if workspace.get(key) is not None and not isinstance(workspace[key], str):
                    issues.append(Issue("error", "workspace." + key, "必须是字符串"))
            derived = workspace_paths(workspace)
            root_prefix = (root.rstrip("/") + "/") if isinstance(root, str) and root else ""
            for key, value in derived.items():
                if not isinstance(value, str) or not value:
                    issues.append(Issue("error", "workspace." + key, "必须是非空字符串"))
                    continue
                if root_prefix and not (value == root or value.startswith(root_prefix)):
                    issues.append(Issue("error", "workspace." + key,
                                        "必须在 workspace.root（%s）之下，实际 %s" % (root, value)))
            if isinstance(root, str) and root and not Path(expand(root, app_root)).is_dir():
                issues.append(Issue("warn", "workspace.root",
                                    "目录尚未创建（迁移或首次运行会建）：%s" % expand(root, app_root)))
            if derived.get("patches") and derived.get("editor") and \
                    not derived["patches"].startswith(derived["editor"].rstrip("/") + "/"):
                issues.append(Issue("error", "workspace.patches", "补丁包应在 editor 目录下"))

    paths = data.get("paths")
    if paths is not None:
        if not isinstance(paths, dict):
            issues.append(Issue("error", "paths", "必须是对象"))
            paths = {}
        _check_keys(paths, NESTED_ALLOWED["paths"], "paths", issues)
        for key in ("shotsDir", "beautifiedDir", "scaffold"):
            if not isinstance(paths.get(key), str) or not paths.get(key):
                issues.append(Issue("error", "paths." + key, "必须是非空字符串"))
        if paths.get("scaffold") and not Path(expand(paths["scaffold"], app_root)).is_dir():
            issues.append(Issue("warn", "paths.scaffold",
                                "目录不存在：%s（首次运行会从模板拷贝）"
                                % expand(paths["scaffold"], app_root)))
        if derived and paths:
            pairs = (("shotsDir", "capture"), ("beautifiedDir", "beautified"),
                     ("scaffold", "editor"), ("uploadDir", "upload"))
            for path_key, ws_key in pairs:
                if paths.get(path_key) and paths[path_key] != derived.get(ws_key):
                    issues.append(Issue("warn", "paths." + path_key,
                                        "与 workspace.%s 不一致（v2 以 workspace 为准）：%r vs %r"
                                        % (ws_key, paths[path_key], derived.get(ws_key))))
    elif workspace is None:
        issues.append(Issue("error", "paths", "legacy 合同必须提供 paths"))

    isolation = data.get("isolation") or {}
    if isolation:
        _check_keys(isolation, NESTED_ALLOWED["isolation"], "isolation", issues)
        port = isolation.get("editorPort")
        if port is not None and (not isinstance(port, int) or not 1 <= port <= 65535):
            issues.append(Issue("error", "isolation.editorPort", "必须是 1..65535 的整数"))
        project_id = data.get("projectId") if isinstance(data.get("projectId"), str) else ""
        expected_key = "asc:project:%s" % project_id if project_id else ""
        storage_key = isolation.get("storageKey")
        if storage_key in (None, "", "app-store-screenshots:project:v1"):
            issues.append(Issue(
                "warn", "isolation.storageKey",
                "应使用项目专属 key（建议 %r）；共用引擎默认 key 会让不同项目串 localStorage"
                % expected_key))
        elif expected_key and storage_key != expected_key:
            issues.append(Issue(
                "warn", "isolation.storageKey",
                "建议用 %r（当前 %r）；规则见 references/contract.md" % (expected_key, storage_key)))
        for key in ("storageKey", "cacheDir", "simulator", "derivedData"):
            if isolation.get(key) is not None and not isinstance(isolation[key], str):
                issues.append(Issue("error", "isolation." + key, "必须是字符串"))

    quirks = data.get("knownQuirks")
    if quirks is not None:
        if not isinstance(quirks, list):
            issues.append(Issue("error", "knownQuirks", "必须是数组"))
        else:
            seen = set()
            for i, quirk in enumerate(quirks):
                where = "knownQuirks[%d]" % i
                if not isinstance(quirk, dict):
                    issues.append(Issue("error", where, "必须是对象"))
                    continue
                _check_keys(quirk, NESTED_ALLOWED["quirk"], where, issues)
                qid = quirk.get("id")
                if not isinstance(qid, str) or not re.match(r"^[a-z0-9][a-z0-9-]*$", qid or ""):
                    issues.append(Issue("error", where + ".id", "只允许小写字母/数字/连字符"))
                elif qid in seen:
                    issues.append(Issue("error", where + ".id", "重复 id %r" % qid))
                else:
                    seen.add(qid)
                if not quirk.get("note"):
                    issues.append(Issue("error", where + ".note", "必填"))

    provenance = data.get("provenance")
    if provenance is not None and not (
            isinstance(provenance, dict) and all(isinstance(v, str) for v in provenance.values())):
        issues.append(Issue("error", "provenance", "必须是 字段→来源文件 的字符串对象"))
    review = data.get("review")
    if review is not None:
        _check_keys(review, NESTED_ALLOWED["review"], "review", issues)
        for key in ("conflicts", "missing", "notes"):
            if review.get(key) is not None and not _is_str_list(review[key]):
                issues.append(Issue("error", "review." + key, "必须是字符串数组"))
    return issues


def cross_check(data: dict, app_root: Path) -> list:
    """合同是项目事实的快照；项目里已有权威文件时必须逐字段一致，否则报错。"""
    issues: list = []
    profiles = (data.get("devices") or {}).get("profiles") or {}
    profiles_path = (data.get("devices") or {}).get("profilesPath")
    if profiles_path:
        dp_path = app_root / profiles_path
        if not dp_path.is_file():
            issues.append(Issue("warn", "devices.profilesPath", "文件不存在：%s" % dp_path))
    else:
        dp_path = app_root / "fastlane/device-profiles.json"
    if dp_path.is_file() and profiles:
        try:
            dp = json.loads(read_text(dp_path)).get("profiles") or {}
        except json.JSONDecodeError:
            dp = {}
        for name in sorted(set(profiles) & set(dp)):
            for field in ("name", "simType", "runtime", "ascType", "pixels", "shotsDir",
                          "foldable", "udidFile", "editorDevice", "exportSize",
                          "beautifiedDir", "seedDir"):
                ours = profiles[name].get(field)
                theirs = dp[name].get(field)
                if ours is not None and theirs is not None and ours != theirs:
                    issues.append(Issue(
                        "error", "devices.profiles.%s.%s" % (name, field),
                        "contract 与 fastlane/device-profiles.json 不一致：%r vs %r"
                        % (ours, theirs)))
        if (data.get("devices") or {}).get("profileSource") != "device-profiles.json":
            issues.append(Issue(
                "warn", "devices.profileSource",
                "项目已有 fastlane/device-profiles.json，profileSource 应为 device-profiles.json"))
    listing_path = app_root / "listing.json"
    if listing_path.is_file():
        try:
            slides = [s for s in (json.loads(read_text(listing_path)).get("slides") or [])
                      if isinstance(s, dict)]
        except json.JSONDecodeError:
            slides = []
        frames = data.get("frames") or {}
        if slides and isinstance(frames.get("count"), int) and len(slides) != frames["count"]:
            issues.append(Issue(
                "error", "frames.count",
                "listing.json 有 %d 格，frames.count=%d" % (len(slides), frames["count"])))
        listing_slugs = [s.get("slug") for s in slides if s.get("slug")]
        if listing_slugs and frames.get("slugs") and listing_slugs != frames["slugs"]:
            issues.append(Issue(
                "error", "frames.slugs", "与 listing.json 的 slides[].slug 顺序/内容不一致"))
    return issues


def print_issues(issues: list) -> int:
    errors = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]
    for i in errors:
        print("  ✗ %-40s %s" % (i.where, i.detail))
    for i in warns:
        print("  · %-40s %s" % (i.where, i.detail))
    print("\n%d error · %d warning" % (len(errors), len(warns)))
    return 1 if errors else 0


def cmd_validate(args) -> int:
    path = Path(args.contract).expanduser()
    data = load_contract(path)
    root = (Path(args.app_root).expanduser().resolve()
            if getattr(args, "app_root", "") else app_root_for(path))
    issues = validate(data, root) + cross_check(data, root)
    if args.json:
        print(json.dumps({"contract": str(path), "appRoot": str(root),
                          "issues": [i.as_dict() for i in issues],
                          "ok": not any(i.level == "error" for i in issues)},
                         ensure_ascii=False, indent=2))
        return 1 if any(i.level == "error" for i in issues) else 0
    print("▶ 校验合同：%s（App 根 %s）" % (path, root))
    rc = print_issues(issues)
    if rc == 0:
        print("✓ 通过：字段/引用/映射一致%s"
              % ("（有 warning，运行前逐条确认）" if issues else ""))
    else:
        print("✗ 未通过：先修 error 再运行流水线")
    return rc


def cmd_show(args) -> int:
    path = Path(args.contract).expanduser()
    data = load_contract(path)
    root = (Path(args.app_root).expanduser().resolve()
            if getattr(args, "app_root", "") else app_root_for(path))
    resolved = {
        "ascMetadata.root": expand((data.get("ascMetadata") or {}).get("root", ""), root),
    }
    if data.get("paths"):
        resolved.update({
            "paths.shotsDir": expand((data.get("paths") or {}).get("shotsDir", ""), root),
            "paths.beautifiedDir": expand((data.get("paths") or {}).get("beautifiedDir", ""), root),
            "paths.scaffold": expand((data.get("paths") or {}).get("scaffold", ""), root),
        })
    ws = data.get("workspace") or {}
    if ws:
        for key, value in workspace_paths(ws).items():
            resolved["workspace." + key] = expand(value, root)
    for name, prof in ((data.get("devices") or {}).get("profiles") or {}).items():
        resolved["devices.%s.shotsDir" % name] = expand(prof.get("shotsDir", ""), root)
        resolved["devices.%s.udidFile" % name] = expand(prof.get("udidFile", ""), root)
    iso = data.get("isolation") or {}
    for key in ("cacheDir", "derivedData"):
        if iso.get(key):
            resolved["isolation." + key] = expand(iso[key], root)
    out = {"appRoot": str(root), "contract": data, "resolved": resolved}
    print(json.dumps(out, ensure_ascii=False, indent=2 if not args.compact else None))
    return 0


# ---------------------------------------------------------------- draft

def detect_metadata(root: Path):
    candidates = [
        ("three-dir", root / "asc-metadata", root / "asc-metadata" / "metadata",
         root / "asc-metadata" / "canonical", root / "asc-metadata" / "live"),
        ("asc-metadata", root / "asc/metadata", None, root / "asc/metadata",
         root / "asc/live"),
        ("fastlane-asc-metadata", root / "fastlane/asc-metadata", None,
         root / "fastlane/asc-metadata", None),
    ]
    for layout, base, edit, canonical, live in candidates:
        if base.is_dir():
            return {
                "layout": layout,
                "root": rel(canonical, root),
                "editSource": rel(edit, root) if edit and edit.is_dir() else "",
                "versionDir": "version",
                "appInfoDir": "app-info",
                "liveDir": rel(live, root) if live and live.is_dir() else "",
                "canonicalAbs": canonical,
            }
    return {"layout": "none", "root": "", "editSource": "", "versionDir": "version",
            "appInfoDir": "app-info", "liveDir": "", "canonicalAbs": None}


def parse_pbxproj(root: Path):
    projs = sorted(root.glob("*.xcodeproj/project.pbxproj"))
    if not projs:
        return {}
    pbx = projs[0]
    text = read_text(pbx)
    bundles_raw = [m.strip().strip('"') for m in
                   re.findall(r"PRODUCT_BUNDLE_IDENTIFIER\s*=\s*([^;]+);", text)]
    versions_raw = [m.strip().strip('"') for m in
                    re.findall(r"MARKETING_VERSION\s*=\s*([^;]+);", text)]
    bundles = [b for b in bundles_raw if b and not re.search(
        r"(Tests|UITests|UITestHost|Watch|Widget|Extension|ShareExtension)", b, re.I)]
    bundle = Counter(bundles).most_common(1)[0][0] if bundles else (
        bundles_raw[0] if bundles_raw else "")
    # 同一工程里测试 target 常有 MARKETING_VERSION=1.0；只取宿主 bundle 所在
    # buildSettings 块里的版本，避免把 1.0 当成候选。
    host_versions = []
    if bundle:
        exact = re.compile(r"PRODUCT_BUNDLE_IDENTIFIER\s*=\s*\"?%s\"?\s*;" % re.escape(bundle))
        for block in re.finditer(r"isa = XCBuildConfiguration;.*?\n\s*\};", text, re.S):
            chunk = block.group(0)
            if not exact.search(chunk):
                continue
            match = re.search(r"MARKETING_VERSION\s*=\s*([^;]+);", chunk)
            if match:
                host_versions.append(match.group(1).strip().strip('"'))
    versions = sorted(set(host_versions)) or sorted(set(versions_raw))
    regions = []
    match = re.search(r"knownRegions\s*=\s*\(([^)]*)\);", text)
    if match:
        regions = [t.strip().strip('"') for t in re.split(r"[,\s]+", match.group(1)) if t.strip()]
        regions = [t for t in regions if t != "Base"]
    version = sorted(set(versions), key=version_key)[-1] if versions else ""
    return {
        "projectFile": rel(pbx.parent, root),
        "bundleIds": sorted(set(bundles_raw)),
        "bundleCandidates": sorted(set(bundles)),
        "bundleId": bundle,
        "versions": versions,
        "versionsAll": sorted(set(versions_raw)),
        "version": version,
        "knownRegions": regions,
        "source": pbx,
    }


def parse_snapfile(root: Path):
    info = {"languages": [], "scheme": "", "deviceDefault": "", "derivedData": "",
            "source": None}
    snap = root / "fastlane/Snapfile"
    if not snap.is_file():
        return info
    text = read_text(snap)
    info["source"] = snap
    match = re.search(r"%w\[([^\]]*)\]", text)
    if match:
        info["languages"] = [t for t in re.split(r"[,\s]+", match.group(1)) if t]
    if not info["languages"]:
        match = re.search(r"languages\(\s*\[([^\]]*)\]", text)
        if match:
            info["languages"] = [t.strip().strip('"\'') for t in match.group(1).split(",") if t.strip()]
    match = re.search(r'scheme\(\s*["\']([^"\']+)["\']', text)
    if match:
        info["scheme"] = match.group(1)
    match = re.search(r'devices\(\(ENV\[[^\]]*\]\s*\|\|\s*["\']([^"\']+)["\']', text)
    if match:
        info["deviceDefault"] = match.group(1)
    match = re.search(r'derived_data_path\(\s*["\']([^"\']+)["\']', text)
    if match:
        info["derivedData"] = match.group(1)
    return info


def parse_run_locales(root: Path):
    """项目自建的多区批跑脚本里通常写死了默认区清单（Snapfile 只留一个语种）。

    返回 (locales, source)；没有该脚本就返回 ([], None)。
    """
    path = root / "fastlane/scripts/run_locales.sh"
    if not path.is_file():
        return [], None
    text = read_text(path)
    match = re.search(r"&&\s*LOCALES=\(([^)]*)\)", text)
    if not match:
        match = re.search(r"^\s*LOCALES=\(([^)]*)\)\s*$", text, re.M)
    if not match:
        return [], path
    tokens = [t.strip().strip("\"'") for t in match.group(1).split() if t.strip()]
    return [t for t in tokens if t and not t.startswith("$")], path


def parse_inline_profiles(script: Path):
    text = read_text(script)
    profiles = {}
    if not text:
        return profiles
    headers = [(m.start(), m.group(1)) for m in PROFILE_HEADER_RE.finditer(text)]
    for index, (start, name) in enumerate(headers):
        end = headers[index + 1][0] if index + 1 < len(headers) else len(text)
        block = text[start:end]
        prof = {}
        for field, value in PREFIX_ASSIGN_RE.findall(block):
            key = FIELD_MAP.get(field)
            if not key:
                continue
            if key == "pixels":
                prof[key] = value.split()
            elif key == "foldable":
                prof[key] = value.strip() in ("1", "true", "TRUE", "yes")
            else:
                prof[key] = value
        if prof:
            profiles[name] = prof
    return profiles


def parse_device_profiles(root: Path, snap: dict):
    json_path = root / "fastlane/device-profiles.json"
    if json_path.is_file():
        try:
            data = json.loads(read_text(json_path))
            profiles = data.get("profiles") or {}
            active = [data["default"]] if data.get("default") in profiles else []
            return "device-profiles.json", profiles, active, json_path
        except json.JSONDecodeError:
            pass
    script = root / "fastlane/scripts/device_profile.sh"
    if script.is_file():
        profiles = parse_inline_profiles(script)
        if profiles:
            active = []
            if snap.get("deviceDefault"):
                for name, prof in profiles.items():
                    if prof.get("name") == snap["deviceDefault"]:
                        active = [name]
            return "inline-script", profiles, active, script
    profiles = {}
    if snap.get("deviceDefault"):
        profiles["snapfile-default"] = {"name": snap["deviceDefault"]}
        return "snapfile", profiles, ["snapfile-default"], snap.get("source")
    return "snapfile", {}, [], None


def find_app_id(root: Path):
    counter = Counter()
    sources = {}
    candidates = []
    for pattern in ("asc/README.md", ".asc/README.md", "docs/*.md", "docs/**/*.md"):
        candidates.extend(sorted(root.glob(pattern)))
    seen = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = read_text(path)
        for match in re.finditer(r'(?:--app[=\s]+|Apple\s*ID[^0-9]{0,12})(\d{6,})', text):
            value = match.group(1)
            counter[value] += 1
            sources.setdefault(value, path)
    if not counter:
        return "", None
    value = counter.most_common(1)[0][0]
    return value, sources.get(value)


def detect_asc_locales(meta: dict, version: str):
    canonical = meta.get("canonicalAbs")
    if not canonical:
        return []
    version_dir = canonical / meta.get("versionDir", "version")
    target = version_dir / version if version else None
    if target and target.is_dir():
        return sorted(p.stem for p in target.glob("*.json"))
    if version_dir.is_dir():
        dirs = sorted([p for p in version_dir.iterdir() if p.is_dir()],
                      key=lambda p: version_key(p.name))
        if dirs:
            return sorted(p.stem for p in dirs[-1].glob("*.json"))
    app_info = canonical / meta.get("appInfoDir", "app-info")
    if app_info.is_dir():
        return sorted(p.stem for p in app_info.glob("*.json") if p.stem != "default")
    return []


def build_locale_map(capture, editor, asc):
    lmap = {}
    for code in list(capture) + list(editor):
        if code in lmap:
            continue
        mapped = ASC_MAP.get(code)
        if not mapped:
            base = code.split("-")[0]
            mapped = ASC_MAP.get(base, code)
        lmap[code] = mapped
    for code in asc:
        lmap.setdefault(code, code)
    return lmap


def scan_quirks(root: Path, profiles: dict):
    """只读扫描项目里已记录的坑，产出 knownQuirks（带来源行号）。"""
    quirks = []
    seen = set()
    candidates = []
    for pattern in (".workbuddy/memory/*.md", "*/.workbuddy/memory/*.md",
                    "docs/*.md", "docs/**/*.md",
                    "fastlane/Fastfile", "fastlane/Snapfile", "fastlane/scripts/*.sh"):
        candidates.extend(sorted(root.glob(pattern)))
    marker_sources = {}
    for path in candidates:
        if not path.is_file():
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        text = read_text(path)
        for qid, pattern, _note in QUIRK_MARKERS:
            match = re.search(pattern, text)
            if not match:
                continue
            line = text[:match.start()].count("\n") + 1
            source = "%s:%d" % (rel(path, root), line)
            # 同一坑在多份文件里出现时，取最新文件（最近一次踩坑/更新）作为出处
            if qid not in marker_sources or mtime > marker_sources[qid][0]:
                marker_sources[qid] = (mtime, source)
    for qid, _pattern, note in QUIRK_MARKERS:
        if qid in marker_sources:
            seen.add(qid)
            quirks.append({"id": qid, "note": note, "source": marker_sources[qid][1]})

    # 复用同规格设备时，截图前缀 = 实际设备名（可能属于别的项目）
    mismatched = []
    first_source = ""
    for name, prof in profiles.items():
        shots_dir = prof.get("shotsDir")
        expected = prof.get("name")
        if not shots_dir or not expected:
            continue
        shots_abs = root / shots_dir
        if not shots_abs.is_dir():
            continue
        first = next((p for p in sorted(shots_abs.glob("*/*.png"))
                      if not p.parent.name.startswith("_")), None)
        if not first:
            continue
        match = FRAME_NAME_RE.match(first.name)
        prefix = match.group(1) if match else first.name.rsplit("-", 1)[0]
        if prefix and prefix != expected:
            mismatched.append("%s：档案名 %s，实际前缀 %s" % (name, expected, prefix))
            first_source = first_source or rel(first, root)
    if mismatched:
        quirks.append({
            "id": "shot-prefix-device-name",
            "note": "截图文件名前缀是实际模拟器名，不是档案标签；注入/收货必须按实际前缀取图。%s"
                    % "；".join(mismatched),
            "source": first_source,
            "appliesTo": [m.split("：")[0] for m in mismatched],
        })
    return quirks


def build_draft(app_root: Path, project_id: str):
    root = app_root.resolve()
    if not root.is_dir():
        fail("App 根不存在：%s" % root)
    pbx = parse_pbxproj(root)
    snap = parse_snapfile(root)
    meta = detect_metadata(root)
    source, profiles, active, profile_source_path = parse_device_profiles(root, snap)
    app_id, app_id_source = find_app_id(root)
    version = pbx.get("version", "")

    scaffold_path = root / "app-store-screenshots/app-store-screenshots.json"
    scaffold = {}
    if scaffold_path.is_file():
        try:
            scaffold = json.loads(read_text(scaffold_path))
        except json.JSONDecodeError:
            scaffold = {}
    scaffold_locales = scaffold.get("locales") if isinstance(scaffold.get("locales"), list) else []
    slides_by_device = scaffold.get("slidesByDevice") or {}
    display_name = scaffold.get("appName") if isinstance(scaffold.get("appName"), str) else ""

    capture = [x for x in (snap.get("languages") or []) if x]
    run_locales, run_source = parse_run_locales(root)
    if run_locales:
        capture = list(dict.fromkeys(run_locales + capture))
    capture_source = run_source if run_locales else snap.get("source")
    if not capture:
        capture = [x for x in (pbx.get("knownRegions") or [])]
    asc_locales = detect_asc_locales(meta, version)
    editor = [str(x) for x in scaffold_locales]
    lmap = build_locale_map(capture, editor, asc_locales)

    by_device = {}
    for name, prof in profiles.items():
        key = prof.get("editorDevice")
        slides = slides_by_device.get(key) if key else None
        if isinstance(slides, list):
            by_device[key] = len(slides)
    active_prof = profiles.get(active[0]) if active else (next(iter(profiles.values()), {}))
    active_key = active_prof.get("editorDevice")
    if active_key and active_key in by_device:
        frame_count = by_device[active_key]
    elif by_device:
        frame_count = max(by_device.values())
    else:
        tests = []
        for path in list(root.glob("**/*UITests/*.swift")) + list(root.glob("**/*Tests/*.swift")):
            tests.extend(re.findall(r'snapshot\(\s*"([^"]+)"', read_text(path)))
        frame_count = max(1, len(set(tests))) if tests else 1

    tests = []
    test_source = None
    for path in list(root.glob("**/*UITests/*.swift")) + list(root.glob("**/*Tests/*.swift")):
        if "Pods" in str(path):
            continue
        found = re.findall(r'snapshot\(\s*"([^"]+)"', read_text(path))
        if found and test_source is None:
            test_source = path
        tests.extend(found)
    test_frames = sorted(set(tests))

    listing_path = root / "listing.json"
    listing = {}
    if listing_path.is_file():
        try:
            listing = json.loads(read_text(listing_path))
        except json.JSONDecodeError:
            listing = {}
    listing_slugs = [s.get("slug") for s in (listing.get("slides") or [])
                     if isinstance(s, dict) and s.get("slug")]

    shots_dir = active_prof.get("shotsDir", "")
    beautified = active_prof.get("beautifiedDir", "")
    if not shots_dir:
        shots_dir = "fastlane/screenshots"

    commands = {}
    fastfile = root / "fastlane/Fastfile"
    fastfile_text = read_text(fastfile)
    if (root / "fastlane/scripts/run_locales.sh").is_file():
        commands["capture"] = "bash fastlane/scripts/run_locales.sh"
    elif (root / "fastlane/scripts/shoot_locale.sh").is_file():
        commands["capture"] = "bash fastlane/scripts/shoot_locale.sh <locale> %s" % (active[0] if active else "<profile>")
    elif re.search(r"lane\s+:raw_screenshots", fastfile_text):
        commands["capture"] = "fastlane raw_screenshots device:%s" % (active[0] if active else "<profile>")
    elif re.search(r"lane\s+:screenshots", fastfile_text):
        commands["capture"] = "fastlane screenshots"
    else:
        commands["capture"] = ""
    pose = root / "fastlane/scripts/duo_pose.sh"
    foldable_profiles = [n for n, p in profiles.items() if p.get("foldable")]
    pose_target = (active[0] if active and active_prof.get("foldable")
                   else (foldable_profiles[0] if foldable_profiles
                         else (active[0] if active else "<profile>")))
    pose_template = ""
    if pose.is_file():
        keep = " --keep" if "--keep" in read_text(pose) or "--keep" in fastfile_text else ""
        pose_template = "bash fastlane/scripts/duo_pose.sh %s%s" % (pose_target, keep)
        commands["pose"] = pose_template if active_prof.get("foldable") else ""
    else:
        commands["pose"] = ""
    for key, pattern in (("install", r"lane\s+:(install_and_grant|install\w*)"),
                         ("seed", r"lane\s+:(seed|copy_store|use_store)")):
        match = re.search(pattern, fastfile_text)
        commands[key] = ("fastlane " + match.group(1)) if match else ""
    commands["clean"] = ('mv %s "$TMPDIR/asc-archive/%s/screenshots" 2>/dev/null || true'
                         % (shots_dir, project_id))

    storage_key = ""
    for path in (root / "app-store-screenshots/src/lib/storage.ts",
                 root / "app-store-screenshots/src/lib/constants.ts"):
        text = read_text(path)
        match = re.search(r"STORAGE_KEY\s*=\s*[\"']([^\"']+)[\"']", text)
        if match:
            storage_key = match.group(1)
            break

    contract = {
        "schemaVersion": SCHEMA_VERSION,
        "draft": True,
        "projectId": project_id,
        "generatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "app": {
            "name": root.name,
            "displayName": display_name,
            "bundleId": pbx.get("bundleId", ""),
            "scheme": snap.get("scheme", "") or (sorted(
                p.stem for p in root.glob("*.xcodeproj/xcshareddata/xcschemes/*.xcscheme")
            )[0] if list(root.glob("*.xcodeproj/xcshareddata/xcschemes/*.xcscheme")) else ""),
            "appId": app_id,
            "version": version,
            "versionSource": "pbxproj",
            "projectFile": pbx.get("projectFile", ""),
        },
        "ascMetadata": {
            "root": meta.get("root", ""),
            "layout": meta.get("layout", "none"),
            "versionDir": meta.get("versionDir", "version"),
            "appInfoDir": meta.get("appInfoDir", "app-info"),
            "liveDir": meta.get("liveDir", ""),
        },
        "locales": {
            "capture": capture,
            "editor": editor,
            "asc": asc_locales,
            "map": lmap,
        },
        "frames": {
            "count": frame_count,
            "slugs": listing_slugs,
            "byDevice": by_device,
            "notes": ([] if not test_frames else
                      ["UI 测试有 %d 个 snapshot：%s" % (len(test_frames), ", ".join(test_frames))]),
        },
        "devices": {
            "profileSource": source,
            "active": active,
            "profiles": profiles,
        },
        "commands": commands,
        "paths": {
            "shotsDir": shots_dir,
            "beautifiedDir": beautified or "",
            "scaffold": "app-store-screenshots",
            "uploadDir": "",
        },
        "isolation": {
            "editorPort": 3000,
            "storageKey": "asc:project:%s" % project_id,
            "cacheDir": "$TMPDIR/asc-cache/%s" % project_id,
            "simulator": active[0] if active else "",
            "derivedData": snap.get("derivedData", "fastlane/DerivedData"),
        },
        "knownQuirks": scan_quirks(root, profiles),
        "provenance": {},
    }

    provenance = {
        "app.bundleId": rel(pbx.get("source", root), root) if pbx.get("source") else "",
        "app.version": rel(pbx.get("source", root), root) if pbx.get("source") else "",
        "app.appId": rel(app_id_source, root) if app_id_source else "",
        "app.displayName": rel(scaffold_path, root) if scaffold_path.is_file() else "",
        "app.scheme": rel(snap.get("source", root), root) if snap.get("source") else "",
        "ascMetadata.root": meta.get("root", ""),
        "locales.capture": rel(capture_source, root) if capture_source else "",
        "locales.editor": rel(scaffold_path, root) if scaffold_path.is_file() else "",
        "locales.asc": meta.get("root", ""),
        "frames.count": rel(scaffold_path, root) if scaffold_path.is_file() else "",
        "devices.profiles": rel(profile_source_path, root) if profile_source_path else "",
        "paths.shotsDir": rel(profile_source_path, root) if profile_source_path else "",
    }
    contract["provenance"] = {k: v for k, v in provenance.items() if v}

    conflicts = []
    missing = []
    notes = []
    if len(pbx.get("bundleCandidates") or []) > 1:
        conflicts.append("bundle id 有多个候选（已过滤测试/扩展）：%s"
                         % ", ".join(pbx["bundleCandidates"]))
    if len(pbx.get("versions") or []) > 1:
        conflicts.append("MARKETING_VERSION 有多个值：%s；草稿取最高的 %s"
                         % (", ".join(pbx["versions"]), version))
    if test_frames and len(test_frames) != frame_count:
        conflicts.append("格数不一致：scaffold=%d，UI 测试 snapshot=%d（%s）"
                         % (frame_count, len(test_frames), ", ".join(test_frames)))
    if listing_slugs and len(listing_slugs) != frame_count:
        conflicts.append("listing.slides=%d 与 scaffold 格数=%d 不一致"
                         % (len(listing_slugs), frame_count))
    if asc_locales and set(lmap.get(c, c) for c in capture) != set(asc_locales):
        conflicts.append("抓图语言映射到 ASC 后与元数据语言区不一致：capture→%s，asc=%s"
                         % (sorted({lmap.get(c, c) for c in capture}), asc_locales))
    if len(set(capture)) and len(editor) and set(capture) != set(editor):
        notes.append("抓图语言码 %s 与引擎 locales %s 不是同一套，已用 map 对齐"
                     % (capture, editor))
    if run_locales:
        notes.append("抓图区清单来自 run_locales.sh 默认值（%s）+ Snapfile（%s）；"
                     "en 的目录名是 en 还是 en-US 需确认" % (run_locales, snap.get("languages")))
    if snap.get("scheme"):
        notes.append("app.scheme 取自 Snapfile（%s），确认它也是构建/抓图实际使用的 scheme"
                     % snap["scheme"])
    if pose_template and not active_prof.get("foldable") and foldable_profiles:
        notes.append("本轮 active=%s 非折叠；若改跑 %s，姿态命令为：%s"
                     % (", ".join(active) or "(未定)", ", ".join(foldable_profiles), pose_template))

    quirks = contract["knownQuirks"]
    qids = {q["id"] for q in quirks}
    if test_frames and len(test_frames) != frame_count and "frame-count-drift" not in qids:
        quirks.append({
            "id": "frame-count-drift",
            "note": "格数不一致：scaffold=%d，UI 测试 snapshot=%d；先裁决本轮拍几格再开拍。"
                    % (frame_count, len(test_frames)),
            "source": rel(test_source, root) if test_source else "",
        })
    mapped_capture = {lmap.get(c, c) for c in capture}
    if "locale-triple" not in qids and (
            set(capture) != set(editor) or (asc_locales and mapped_capture != set(asc_locales))):
        quirks.append({
            "id": "locale-triple",
            "note": "语言码至少三套（抓图 %s / 引擎 %s / ASC %s），注入、staging、上传必须走同一张 map。"
                    % (capture, editor, asc_locales),
            "source": rel(scaffold_path, root) if scaffold_path.is_file() else "",
        })
    if not app_id:
        missing.append("app.appId（截图阶段可后补，上传前必须确认）")
    if not active:
        missing.append("devices.active（本轮跑哪台设备）")
    if not commands.get("capture"):
        missing.append("commands.capture（项目抓图入口）")
    if meta.get("layout") == "none":
        missing.append("ascMetadata（项目没有 ASC 元数据目录）")
    if not profile_source_path:
        missing.append("devices.profiles（未找到设备档案载体）")

    contract["review"] = {
        "conflicts": conflicts,
        "missing": missing,
        "notes": notes + [
            "draft=true：所有字段需人工确认，尤其 active/profile 与 frames。",
        ],
    }

    issues = validate(contract, root)
    contract["review"]["notes"].extend(
        ["草稿自检：%s %s" % (i.level, i.where) for i in issues[:10]])
    return contract


def cmd_draft(args) -> int:
    root = Path(args.app_root).expanduser()
    existing = root / "asc-workspace/asc-contract.json"
    if existing.is_file():
        fail("该项目已是 v2 workspace（%s）。用 validate/show 读取；"
             "要重新生成草稿，先备份并移除该合同" % existing)
    project_id = args.project_id or re.sub(r"[^a-z0-9-]+", "-", root.resolve().name.lower())
    project_id = project_id.strip("-") or "app"
    contract = build_draft(root, project_id)
    text = json.dumps(contract, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out).expanduser()
        try:
            out.resolve().relative_to(root.resolve())
        except ValueError:
            pass
        else:
            fail("拒绝把草稿写进 App 项目（%s）：draft 只读项目，请写到 skill 仓库或 /tmp" % out)
        out.write_text(text + "\n", encoding="utf-8")
        print("已写入草稿：%s（不在 App 项目内）" % out, file=sys.stderr)
    else:
        print(text)
    if args.sources:
        print("\n▶ 来源（字段 → 文件）", file=sys.stderr)
        for key, value in sorted((contract.get("provenance") or {}).items()):
            print("  %-24s %s" % (key, value), file=sys.stderr)
    conflicts = (contract.get("review") or {}).get("conflicts") or []
    review = contract.get("review") or {}
    print("\n▶ 草稿摘要（%s）" % contract["projectId"], file=sys.stderr)
    print("  app       %s  v%s  bundle=%s" % (
        contract["app"].get("appId") or "(缺 appId)",
        contract["app"].get("version") or "?", contract["app"].get("bundleId")),
        file=sys.stderr)
    print("  metadata  %s  (%s)" % (contract["ascMetadata"].get("root") or "-",
                                    contract["ascMetadata"].get("layout")), file=sys.stderr)
    print("  locales   capture=%s  asc=%s" % (
        contract["locales"]["capture"], contract["locales"]["asc"]), file=sys.stderr)
    print("  frames    %d（byDevice=%s）" % (contract["frames"]["count"],
                                             contract["frames"].get("byDevice")), file=sys.stderr)
    print("  devices   active=%s  profiles=%s" % (
        contract["devices"].get("active"), list(contract["devices"]["profiles"])), file=sys.stderr)
    print("  quirks    %s" % (", ".join(q["id"] for q in contract.get("knownQuirks") or []) or "-"),
          file=sys.stderr)
    if review.get("conflicts"):
        print("  conflicts %d 条：" % len(review["conflicts"]), file=sys.stderr)
        for item in review["conflicts"]:
            print("    - " + item, file=sys.stderr)
    if review.get("missing"):
        print("  missing   %s" % ", ".join(review["missing"]), file=sys.stderr)
    issues = validate(contract, root) + cross_check(contract, root)
    errors = [i for i in issues if i.level == "error"]
    if errors:
        print("\n✗ 草稿自检有 %d 个 error：先补齐项目事实，再落盘确认" % len(errors),
              file=sys.stderr)
        for item in errors[:6]:
            print("  - %s：%s" % (item.where, item.detail), file=sys.stderr)
        return 1
    return 0


# ---------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(
        description="asc-contract：项目合同读取 / 校验 / 只读草稿")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="校验合同（exit 1=有 error）")
    p.add_argument("--contract", default="fastlane/asc-contract.json")
    p.add_argument("--app-root", default="", help="覆盖 App 根（校验存放在别处的草稿时用）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("show", help="打印合同与解析后的路径")
    p.add_argument("--contract", default="fastlane/asc-contract.json")
    p.add_argument("--app-root", default="", help="覆盖 App 根")
    p.add_argument("--compact", action="store_true")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("draft", help="只读扫描 App 项目，打印合同草稿（不写 App 项目）")
    p.add_argument("--app-root", required=True)
    p.add_argument("--project-id", default="")
    p.add_argument("--out", default="", help="可选：把草稿写到 skill 仓库外的路径；不给则打印")
    p.add_argument("--sources", action="store_true", help="把字段来源打印到 stderr")
    p.set_defaults(func=cmd_draft)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

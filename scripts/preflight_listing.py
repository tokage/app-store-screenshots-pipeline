#!/usr/bin/env python3
"""截图前的文案门（BLOCKING）：两份材料没落位，不许开拍。

规矩只有一条：**没有截图场景文案，不启动抓图。**

为什么必须是门而不是提醒：美化阶段每一格都要显示 title / caption。没有文案就开拍，
只有两条路 —— 当场编（商店页出现我没依据的文案），或者拍完发现场景不对（整批白跑）。
两条都比"先停下来问一句"贵。

检查两份材料，缺任何一份都不放行：

  1. 截图场景文案
     listing.json 的 slides（每格 index/slug/scene/title/caption/expect）
     + sources.slides 指向的那份分镜文档（必须是真实存在的路径，不能是"我心里有数"）
  2. 最新版 ASC 元数据
     sources.releaseNotes 指向的编辑源
     + asc-metadata 里目标版本目录是否存在、每个语言区是否已有稿

阻塞项分两类，因为处置方式不同：

  must-fix  能机械判定的写错（slug 重复、index 不连续、格数不符）
  must-ask  **内容缺失，必须问用户**：文案在哪 / 这一版要不要推 / 沿不沿用旧套装

退出码
  0  通过（显式 --skip-metadata 时打印「未验证」）
  1  有阻塞项，不许开拍
  2  用法错误
"""

import argparse
import glob
import json
import os
import re
import sys

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# 工程内部码 → ASC 码。只列两边不同的，同名的不列（ja / ko / zh-Hans / zh-Hant）。
ASC_LOCALE = {
    "en": "en-US",
    "de": "de-DE",
    "es": "es-ES",
    "fr": "fr-FR",
    "pt": "pt-BR",
    "zh": "zh-Hans",
    "ja-JP": "ja",
    "ko-KR": "ko",
    "en-US": "en-US",
}

SLIDE_FIELDS = [
    ("slug", "文件名中段，必须与 --slugs 一字不差"),
    ("scene", "这一格是哪个界面/状态"),
    ("title", "图上大字"),
    ("caption", "图上小字（只有大字时填与 title 相同的值，不要留空）"),
    ("expect", "这一格应该看到什么，收尾逐格核对用"),
]


class Issue(object):
    def __init__(self, kind, where, detail):
        self.kind = kind          # must-fix | must-ask
        self.where = where
        self.detail = detail

    def render(self):
        return "  - %s：%s" % (self.where, self.detail)


def asc_code(locale):
    return ASC_LOCALE.get(locale, locale)


def as_paths(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def resolve(base, raw):
    """把 sources 里的值解析成实际存在的文件列表。

    支持三种写法：普通路径、带 ~ 的路径、含 * 的通配（如 asc-metadata/metadata/*/release_notes.txt）。
    """
    pattern = os.path.expanduser(raw)
    if not os.path.isabs(pattern):
        pattern = os.path.join(base, pattern)
    hits = sorted(glob.glob(pattern))
    return [h for h in hits if os.path.exists(h)]


def check_slides(listing, issues):
    slides = listing.get("slides")
    if not isinstance(slides, list) or not slides:
        issues.append(Issue(
            "must-ask", "slides",
            "没有截图场景文案。必须先定：这一版拍哪几格、每格是什么界面、图上写什么字。"))
        return []

    spec = listing.get("screenshotSpec") or {}
    want = spec.get("countPerDevice")
    if isinstance(want, int) and want > 0 and len(slides) != want:
        issues.append(Issue(
            "must-fix", "slides",
            "格数 %d 与 screenshotSpec.countPerDevice=%d 不一致。"
            "格数决定收货门的张数判据，两者必须对齐。" % (len(slides), want)))

    seen_slug = {}
    seen_index = {}
    for i, slide in enumerate(slides, 1):
        label = "slides[%d]" % i
        if not isinstance(slide, dict):
            issues.append(Issue("must-fix", label, "不是对象"))
            continue

        # index：缺省按位置补，出现重复或跳号就是人工编辑过的痕迹
        idx = slide.get("index", i)
        if not isinstance(idx, int):
            issues.append(Issue("must-fix", label + ".index", "不是整数：%r" % (idx,)))
            idx = i
        if idx in seen_index:
            issues.append(Issue(
                "must-fix", label + ".index", "与第 %d 格重复（%d）" % (seen_index[idx], idx)))
        seen_index[idx] = i
        if idx != i:
            issues.append(Issue(
                "must-fix", label + ".index",
                "位置是第 %d 格但写的是 %d，顺序错乱会让文案配错图" % (i, idx)))

        for field, why in SLIDE_FIELDS:
            raw = slide.get(field)
            value = raw.strip() if isinstance(raw, str) else raw
            if not value:
                issues.append(Issue(
                    "must-ask", "%s.%s" % (label, field),
                    "为空 —— %s。这一格不能靠猜。" % why))
                continue
            if field == "slug":
                if not SLUG_RE.match(value):
                    issues.append(Issue(
                        "must-fix", label + ".slug",
                        "只允许小写字母/数字/连字符：%r" % value))
                if value in seen_slug:
                    issues.append(Issue(
                        "must-fix", label + ".slug",
                        "与第 %d 格重复（%s）" % (seen_slug[value], value)))
                seen_slug[value] = i

    return slides


def check_sources(listing, base, issues):
    sources = listing.get("sources")
    if not isinstance(sources, dict) or not sources:
        issues.append(Issue(
            "must-ask", "sources",
            "没有 sources。两份材料的位置必须写下来 —— "
            "`slides`（分镜文档）与 `releaseNotes`（本版更新说明编辑源）。"))
        return

    for key, what in (
            ("slides", "截图场景文案（分镜文档）"),
            ("releaseNotes", "最新版 ASC 元数据里的更新说明")):
        raw_list = as_paths(sources.get(key))
        if not raw_list:
            issues.append(Issue(
                "must-ask", "sources." + key,
                "没写%s的位置。用户问「这段文案哪来的」时，答案必须是一个路径。" % what))
            continue
        for raw in raw_list:
            if not resolve(base, raw):
                issues.append(Issue(
                    "must-ask", "sources." + key,
                    "指向的路径不存在：%s —— 这是%s的位置。" % (raw, what)))


def check_metadata(listing, base, root_arg, version, issues, notes):
    root = root_arg
    if not os.path.isabs(root):
        root = os.path.join(base, root)

    if not os.path.isdir(root):
        issues.append(Issue(
            "must-ask", "asc-metadata",
            "元数据根不存在：%s。先确认这份 App 的 ASC 元数据放在哪 —— "
            "若还没建立，要用 `asc metadata pull` 从线上拉一份基线，"
            "否则不知道上一版写了什么，也没法判断这版该改什么。" % root))
        return

    # asc CLI 原生布局：<root>/version/<ver>/<locale>.json + <root>/app-info/
    is_asc_native = (os.path.isdir(os.path.join(root, "version"))
                     or os.path.isdir(os.path.join(root, "app-info")))
    if is_asc_native:
        mapped = [asc_code(l) for l in (listing.get("locales") or [])]
        if version:
            vdir = os.path.join(root, "version", version)
            if not os.path.isdir(vdir):
                issues.append(Issue(
                    "must-ask", "version/" + version,
                    "目标版本 %s 在 %s/version 下没有目录；新建版本不继承 whatsNew 与 "
                    "promotionalText，必须先确认这版文案有没有稿、在哪。" % (version, root)))
                return
            files = [f[:-5] for f in os.listdir(vdir) if f.endswith(".json")]
            missing = [c for c in mapped if c not in files]
            if missing:
                issues.append(Issue(
                    "must-ask", "version/%s" % version,
                    "这些 ASC 语言区还没有本版文案：%s（已有：%s）"
                    % (", ".join(missing), ", ".join(sorted(files)) or "无")))
            else:
                notes.append("version/%s：%d 个 ASC 语言区（asc-native 布局）"
                             % (version, len(files)))
        else:
            notes.append("⚠ 未指定 --version：只检查了 asc-native 元数据根存在，未校验版本稿")
        return

    # 每个语言区是否已有更新说明稿（目录名是 ASC 码）
    locales = listing.get("locales") or []
    missing = []
    for loc in locales:
        code = asc_code(loc)
        cand = [
            os.path.join(root, "metadata", code),
            os.path.join(root, code),
        ]
        if not any(os.path.isdir(c) for c in cand):
            missing.append(code)
    if missing:
        issues.append(Issue(
            "must-ask", "asc-metadata/metadata",
            "这些语言区还没有元数据目录：%s。要么补稿，要么明确这版只推部分语言区。"
            % ", ".join(missing)))

    # 目标版本的 canonical 目录
    if version:
        vdir = os.path.join(root, "canonical", "version", version)
        if not os.path.isdir(vdir):
            issues.append(Issue(
                "must-ask", "canonical/version/" + version,
                "目标版本 %s 还没有 canonical。新建版本不继承 whatsNew 与 promotionalText"
                "（实测为空），所以必须先确认这版更新说明有没有稿、在哪。" % version))
        else:
            files = [f for f in os.listdir(vdir) if f.endswith(".json")]
            if not files:
                issues.append(Issue(
                    "must-fix", vdir, "目录存在但没有 .json"))
            else:
                notes.append("canonical/version/%s：%d 个语言区" % (version, len(files)))
    else:
        notes.append("⚠ 未指定 --version：无法校验目标版本元数据，只做了存在性检查")


def main():
    ap = argparse.ArgumentParser(
        description="截图前的文案门：没有场景文案不放行（退出码 1 = 不许开拍）")
    ap.add_argument("--listing", default="listing.json", help="listing.json 路径")
    ap.add_argument("--metadata-root", default="asc-metadata",
                    help="ASC 元数据根（含 metadata/ canonical/ live/），默认 asc-metadata")
    ap.add_argument("--version", default="",
                    help="目标发布版本，如 1.7.0；给了才会检查该版本的 canonical")
    ap.add_argument("--skip-metadata", action="store_true",
                    help="项目尚未使用 asc-metadata 时跳过元数据检查（会打印「未验证」）")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    listing_path = os.path.abspath(os.path.expanduser(args.listing))
    base = os.path.dirname(listing_path)
    issues = []
    notes = []

    if not os.path.isfile(listing_path):
        issues.append(Issue(
            "must-ask", args.listing,
            "没有 listing.json。抓图前必须先有它（拍什么、每格什么文案）；"
            "项目里没有就从 README / PRD / *.xcstrings / Fastfile 抽取草稿，"
            "逐条请用户确认后才算定稿。"))
        listing = None
    else:
        try:
            with open(listing_path, "r", encoding="utf-8-sig") as fh:
                listing = json.load(fh)
        except Exception as exc:      # noqa: BLE001 —— 解析失败就是不能用，原因要原样给出
            issues.append(Issue("must-fix", args.listing, "解析失败：%s" % exc))
            listing = None

    slides = []
    if isinstance(listing, dict):
        locales = listing.get("locales")
        if not isinstance(locales, list) or not locales:
            issues.append(Issue(
                "must-ask", "locales",
                "没有语言区清单。九区跑成同一语言是静默失败，必须先定要出哪些区。"))
        else:
            notes.append("语言区 %d 个：%s" % (
                len(locales), " ".join(asc_code(str(l)) for l in locales)))

        slides = check_slides(listing, issues)
        check_sources(listing, base, issues)

        if args.skip_metadata:
            notes.append("⚠ 未验证：ASC 元数据位置（--skip-metadata 显式跳过）")
        else:
            check_metadata(listing, base, args.metadata_root, args.version, issues, notes)

    if slides:
        notes.insert(0, "场景文案 %d 格：%s" % (
            len(slides),
            " ".join(str((s or {}).get("slug", "?")) for s in slides if isinstance(s, dict))))

    must_fix = [i for i in issues if i.kind == "must-fix"]
    must_ask = [i for i in issues if i.kind == "must-ask"]

    if args.json:
        print(json.dumps({
            "ok": not issues,
            "listing": listing_path,
            "notes": notes,
            "mustFix": [{"where": i.where, "detail": i.detail} for i in must_fix],
            "mustAsk": [{"where": i.where, "detail": i.detail} for i in must_ask],
        }, ensure_ascii=False, indent=2))
        return 1 if issues else 0

    print("▶ 文案门：%s" % listing_path)
    for n in notes:
        print("  · %s" % n)

    if not issues:
        if args.skip_metadata:
            print("✓ 通过，但 ASC 元数据位置**未验证**（--skip-metadata）—— 别把它当成验过")
        else:
            print("✓ 通过：两份材料都已落位，可以开拍")
        return 0

    print("")
    print("✗ 不放行 —— 不许启动抓图（不许 xcodebuild、不许 shoot lane）")
    if must_fix:
        print("")
        print("必须补（写错了，改掉即可）")
        for i in must_fix:
            print(i.render())
    if must_ask:
        print("")
        print("必须问（内容缺失，我不能替你定）")
        for i in must_ask:
            print(i.render())

    print("")
    print("按下面三选一向用户取得答复，答复之前不要开拍：")
    print("  A 用户给路径：分镜文档在哪 / 本版更新说明在哪 → 我按它填进 listing.json，再跑一次本门")
    print("  B 授权起草：我按 App 现状写出草稿，**逐条**给用户确认，确认后才开拍")
    print("  C 沿用线上：先 asc screenshots list 看线上现有套装，逐张反推分镜请用户确认；")
    print("    更新说明则 asc metadata pull 拉本版或上一版原文作基线")
    print("")
    print("⛔ 不许：自己编文案 / 留 TODO 占位 / 说「先拍着文案后补」——")
    print("   美化每格都要字，后补等于重导一遍；场景也可能一开始就选错。")
    return 1


if __name__ == "__main__":
    sys.exit(main())

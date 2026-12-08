# shipp 模板与 app-store-screenshots 模板：对比、可用度与增强

> 对比对象：
> - 本仓库美化工程 `resources/template/app-store-screenshots/`（Next.js + DOM 渲染）
> - `~/Projects/shipp`（MockupShip，Tauri v2 + React + Konva）与 `~/Projects/shipp-backend`
>
> 取证时间：2026-11-21。仓库版本：本仓库 HEAD `0fb2f71`（2026-10-25）；shipp HEAD `f193c21`（2026-05-18，落后约 6 个月）；shipp-backend HEAD `00f6506`（2026-05-18）。
> 标注：**[实读]** = 读代码/数据得到；**[实测]** = 本机运行得到；**[推断]** = 由证据推导。

---

## 0. 结论摘要

1. **shipp 的 `tmpl/*.json` 不是可直接使用的模板包，只是一组旧版设计参考。** 运行时没有任何代码加载这 8 个文件；真正被使用的是 `src/store/templates.ts` 里手工重写的 8 套 `BUILT_IN_TEMPLATES`。原始 JSON 的字段形状（`background.value.url`、负数字号 `scale`、`devices` 顶层键）与当前 `Template` 接口不一致，`red note.json` 的渐变甚至被序列化成了 `{"0":"#","1":"e",...}` 这种坏对象。**[实读]**
2. **shipp 模板的坐标是“单画布 + 绝对像素”导向，换设备就会散架。** 注释说 `scale` 是机身绝对倍率，`LayoutEngine` 实际按“画布高度占比”算；同一份 `.70` 在两套语义下相差约 6.1%。`background.offsetX` 直接写 `-1290` 的倍数，只对 1290×2796 手机画布成立。**[实读 + 计算]**
3. **shipp 的模板接口有相当多字段是“死字段”。** `TemplateTypography.scale` 没有被任何渲染逻辑使用；`textAlign` 也没有进入 `TextLayer`（它把 `align="center"` 写死）。模板里写的字号/对齐不会真正生效。**[实读]**
4. **shipp 的能力边界与 App Store 交付不匹配。** 只有 phone/tablet/watch 三类画布（1290×2796、1488×2266、422×514），没有 6.9"/6.5"/6.3"/6.1"、Duo、Android 多尺寸或 feature graphic；模板本身没有多语言字段；导出是 Konva 画布导出，没有本仓库的逐尺寸/逐语言/回读门。后端只有 AI 分析和 waitlist，没有模板存储或模板 API。**[实读]**
5. **shipp 仍有三类真价值：** 整屏“配方”而非单个版式、任意数量设备图层（fan-out/peek/tilt）、照片背景 + 跨屏 panorama + `real/solid/none` 边框。这些是它比本仓库旧模板灵活的地方。**[实读]**
6. **本仓库的强项是“可交付性”，不是视觉自由度：** ASC 设备与尺寸覆盖、逐字段多语言、Connected canvas、标题自适应、逐张导出与门禁、可被真浏览器验证的 DOM 渲染。它缺的正是 shipp 的视觉组合能力。**[实读 + 实测]**
7. **本次已把“可借的部分”落进模板，且没有牺牲门禁：**
   - 逐屏背景：纯色 / 双色渐变 / 图片，支持焦点、压暗 scrim、Connected 模式 panorama；
   - 边框样式：`real` / `solid` / `none`，solid 可配颜色；
   - 任意数量额外设备图层：各自的截图（空则回退主图）、边框、透明度、旋转、层级；
   - 8 套预设 + 画廊：按设备和方向过滤，应用时保留文案、截图、文字图层和屏数；
   - 预设几何改为归一化锚点（`x`/`w` 为画布宽比例，纵向用 `bottom`/`centerY`，设备高度由真实机身比例算出），从根上避开 shipp 的“单画布像素”问题。**[实测]**
8. **验证结果：** `tsc --noEmit` 0；`next build` 成功；8 套预设 × 所有兼容设备/方向无非法或不可见变换；真浏览器 DOM 运行时错误 0；CDP 驱动“打开画廊 → 应用 Midnight Aurora”成功且文案保留；实际导出 24 张 JPG，尺寸精确；带额外设备图层的单屏导出也通过。**[实测]**

---

## 1. 两套模板的定位与架构

| 维度 | shipp | 本仓库美化模板 |
|---|---|---|
| 形态 | Tauri 桌面应用（v2），React 19 + Konva | Next.js 15 页面，DOM/CSS + `modern-screenshot` |
| 运行方式 | 桌面进程 + IndexedDB + 本地文件；模板在 `src/store/templates.ts` 硬编码 | 浏览器打开，`/api/project` 读写项目 JSON，可 headless 验证 |
| 画布 | 按 device type 固定三档：phone 1290×2796、tablet 1488×2266、watch 422×514 | 每个 ASC 设备一档，含导出尺寸表；iPhone 6.9/6.5/6.3/6.1、Duo、iPad、watch、Android 手机/7"/10"、feature graphic |
| 模板载体 | 8 套手写 TS；`tmpl/*.json` 是未接入的旧数据 | 5 套主题 + 语义版式；本次新增 8 套预设与逐屏覆盖 |
| 多语言 | 画布有 locale 标记；模板文案是单字符串，无逐字段多语言 | `LocalizedText` 逐字段、en 回退、整批导出 |
| 排版模型 | 每屏 1–2 个设备（数组可更多）+ 主/副标题 + 背景 | 语义 layout + 每元素可拖拽/缩放/旋转 + 文字图层 + 任意设备图层 |
| 设备素材 | 7 款真实 PNG 机身；`frameStyle` real/solid/none | CSS/PNG 机身；本次补齐 real/solid/none |
| 背景 | 全局模板背景 + 逐屏纯色/渐变/图片 + `offsetX` 像素全景 | 主题渐变/装饰；本次补齐逐屏背景/图片/panorama/scrim |
| 导出 | Konva `toDataURL`，像素倍率 1.5×/3× | `modern-screenshot` 抓 DOM，再按 ASC 精确尺寸缩放；逐张/逐语言/逐尺寸 |
| 门禁 | 无 | 阶段 0–5，机器判据 + 真浏览器 DOM + 逐张回读 |

**一句话：shipp 是“视觉编辑器 + 模板配方”，本仓库是“可验证的商店图流水线”。** 前者的模板值得借的是**构图自由度**，不是数据格式或渲染代码。

---

## 2. shipp 模板逐项可用度

### 2.1 模板文件 ≠ 运行时模板

- `src/store/templates.ts` 定义 `Template` 接口与 `BUILT_IN_TEMPLATES`，8 套模板全部是手写 TS 对象，来源注释写着 `Source: blank street.json` 等，属于“手工重写”，不是加载。**[实读]**
- `tmpl/` 下 8 个 JSON 在 `src/`、`scripts/` 中零引用（`grep -rn "tmpl/" src scripts` 无结果）。**[实读]**
- 原始 JSON 每屏字段为 `title/subtitle/background/screenshots`，背景图片在 `background.value.url`；运行时 `Template` 用的是 `background.imageUrl`、`mainTitle/subTitle`、`screens[]`，两者不是同一套 schema。**[实读]**
- `tmpl/red note.json` 的渐变值是一个坏对象：

  ```json
  "value": { "0": "#", "1": "e", "2": "0", "3": "e", "4": "0", "5": "e", "6": "0",
             "direction": "to bottom", "from": "#ffffff", "to": "#dddddd" }
  ```

  明显是把字符串/数组错误展开成的对象；当前运行时无法消费。**[实读]**
- 原始 JSON 的 `title.scale` 取值有 `0.21`、`0.3`、`-0.05`、`-0.2`，`subtitle.scale` 有 `-0.53`；运行时 `TemplateTypography.scale` 虽然声明了，却没有被渲染使用（见 2.2）。**[实读]**

**判定：** 这 8 个 JSON 可以读来做构图参考，不能当模板包导入。直接照抄字段会得到错位、黑底或不可见文案。

### 2.2 坐标语义自相矛盾，且有死字段

- `src/store/templates.ts:8` 注释：`scale: direct shell size multiplier (absolute)`；同文件 `:11-14` 给出“1290×2796 画布、机身 1464×2978 下 `.70 → 1025×2085`”的标定。**[实读]**
- `src/engine/layout-engine.ts:42-43` 注释：`dT.scale represents percentage of canvas height occupied by the device shell`，实际计算是：

  ```ts
  resolvedScale = (position.scale * viewport.height) / shellH
  ```

  即 `.70` 在 1290×2796 画布上得到 `.70 * 2796 / 2978 = .657`，机身约 **962×1957**，而不是注释里的 **1025×2085**，相差 **-6.1%**。**[实读 + 计算]**
- `backgroundOffsetX` 在 `BUILT_IN_TEMPLATES` 里直接写 `-1290`、`-2580`、`-3870` 等；这是按 1290 宽画布的像素步进。换成 1488 宽的 iPad 或 1320 宽的新 iPhone，接缝必然错位。**[实读]**
- `TemplateTypography.scale` / `textAlign` 没有被 `applyTemplateToCanvases` 消费（它只写 `fontFamily/fontWeight/color`，见 `src/services/template-service.ts:91-106`）；`TextLayer.tsx:124` 把 `align="center"` 写死；标题字号取 `canvas.titles.main.fontSize` 默认值，不由模板决定。**[实读]**
- `TemplateScreen.background.offsetY` 在 `template-service.ts:90` 被显式赋 `undefined`，等于不支持纵向偏移。**[实读]**

**判定：** 即便忽略“旧 JSON 不兼容”，运行时的 TS 模板本身也有语义漂移和死配置。借用时必须重新定义“模板字段 → 像素”的契约。

### 2.3 设备、画布与导出的边界

- `src/constants/canvas.ts:16-25` 只有 phone/tablet/watch/desktop 四类画布；phone 固定 1290×2796。没有 iPhone 6.9" 1320×2868、6.5"/6.3"/6.1"、Duo 2007×2853、Android 手机/平板、feature graphic。**[实读]**
- 模板的 `scale`、`xOffset`、`yOffset` 都是相对单一画布调出来的；切换 `globalDevice` 只换机身 PNG，不会重算模板。**[实读]**
- 导出走 Konva，像素倍率 1.5×/3×；没有本仓库的“按 ASC 尺寸精确缩放 + 逐张尺寸门 + 逐语言 md5 + staging 树”。**[实读]**
- 模板文案是单字符串（`canvas.titles.main.content`），没有 `LocalizedText`。多语言导出是后来加的 UI 能力，模板本身仍不提供九语矩阵。**[实读]**

### 2.4 素材与可复现性

- `shipp/public/backgrounds` **不存在**；`BUILT_IN_TEMPLATES` 里 `fanka` 的 `/backgrounds/7-0.png` 是死路径。**[实读]**
- 其余照片背景直接热链 Pexels/Unsplash（如 `https://images.pexels.com/photos/...`）。离线、CI、跨机器复现都会断；Konva 导出远程图还需要 CORS/crossOrigin。**[实读]**
- 模板卡片的背景预览只画抽象色块，`TemplatesPage` 的“预览”是占位文字，卡片本身不可点；真正的模板应用在编辑器属性面板里。**[实读]**

### 2.5 独立软件包带来的可用度折扣

- 技术栈是 Tauri v2 + Konva + IndexedDB；渲染发生在桌面 WebView 里，不能像本仓库那样用 `Chrome --headless --dump-dom` 直接验证。**[实读]**
- 状态在 Zustand + IndexedDB，项目导入/导出是 `.mship` 压缩包；没有“项目 JSON + git”这种可审查、可迁移的单一事实源。**[实读]**
- 后端 `shipp-backend` 只有 `POST /api/ai/analyze`、`POST /api/waitlist`、`GET /api/health`；D1 表只有 `waitlist`、`api_analytics`，没有模板目录/模板 API。**[实读]**
- 因此不能把 shipp 当“模板服务”复用；它没有可调用的模板后端，模板只是前端硬编码。**[实读]**

### 2.6 仍然值得借的部分

| shipp 能力 | 为什么值得借 | 本次如何处理 |
|---|---|---|
| 整屏配方（每屏不同构图，而非只换主题） | 商店图的节奏靠“首屏 hero → 功能 → 对比 → 收尾” | 8 套 preset，每套 4–6 条 screen recipe |
| 任意数量设备图层 | fan-out、双机 peek、前后景层次 | `Slide.extraDevices[]`，第三台起任意加 |
| 照片背景 + 跨屏 panorama | 生活方式/品牌氛围图，单张横图贯穿多屏 | 逐屏 `background.type=image` + `panorama` |
| `real/solid/none` 边框 | 真实机身 / 纯色剪影 / 无边框卡片三种语气 | 每屏 `frameStyle` + `frameColor` |
| 模板画廊 + 冲突保护 | 换模板前提示会覆盖背景 | 预设应用保留文案/截图/文字图层；背景面板有“Theme”复位 |
| JSON 作为模板数据 | 便于非开发者写模板 | 本次**不**采用运行时 JSON：用类型化 TS，`tsc` 先拦坏配方 |

---

## 3. 本仓库模板的基线强项与缺口

### 3.1 强项（不应为了“像 shipp”而丢）

- **设备/尺寸覆盖**：`CANVAS` + `EXPORT_SIZES` + `EXPORT_SIZES_LANDSCAPE` 覆盖 ASC 与 Play 的交付尺寸；导出按目标尺寸精确缩放，商店拒图的 1px 偏差不会发生。**[实读]**
- **多语言**：`LocalizedText` + `pickText/pickScreenshot` 的 en 回退、`{locale}` 路径替换、逐语言整批导出。**[实读]**
- **Connected canvas**：元素可跨屏拖动，导出按屏裁切；`tile`/thumb 用局部切片近似。**[实读]**
- **标题自适应**：`--cap` 变量 + `fitCaptionEl` 二分，导出前对将被截图的 DOM 重跑；`transform: scale` 被明确禁止。**[实读]**
- **门禁**：阶段 0–5，DOM 无运行时错误、真实文案存在、逐张尺寸/张数/跨语言 md5。**[实读]**
- **可迁移**：项目 JSON 入库、schema 迁移、补丁审计；没有 IndexedDB 黑盒。**[实读]**

### 3.2 增强前的缺口

| 缺口 | 后果 |
|---|---|
| 主题只能在 `constants.ts` 改，编辑器里没有主题/预设选择 | 每个项目改代码；非技术用户无法换风格 |
| 背景只有主题渐变 + 两个 accent blob | 无法做照片、品牌色块、单屏强调 |
| 没有 `frameStyle` | 不能做无边框卡片/纯色剪影，只能真实机身 |
| 每屏最多主/副两台设备 | 做不了 fan-out、三机层次 |
| 版式是固定语义 layout | 换设备/换风格时缺少可复用的整屏配方 |

---

## 4. 本次“取长补短”的实现

### 4.1 新增/扩展的数据模型

全部为**可选字段**，`PROJECT_SCHEMA_VERSION` 仍为 2，旧项目无需迁移；`storage.ts` 的 `cleanBackground/cleanDeviceLayer` 会丢弃非法值。**[实读]**

```ts
// Slide
background?: {
  type?: "theme" | "solid" | "gradient" | "image";
  color?: string;
  gradient?: [string, string];
  gradientAngle?: number;
  image?: string;                 // /public path 或 data:
  imagePositionX?: number;        // 0..100
  imagePositionY?: number;
  panorama?: boolean;             // connected mode only
  overlay?: "none" | "dark" | "light" | "bottom" | "top";
  blobs?: boolean;
};
frameStyle?: "real" | "solid" | "none";
frameColor?: string;              // solid 边框填充
captionAlign?: "left" | "center";
extraDevices?: Array<{
  id: string;
  screenshot: LocalizedText;      // 空 = 回退主截图
  transform: ElementTransform;
  frameStyle?: "real" | "solid" | "none";
  opacity?: number;
}>;
```

关键文件：

- 类型：`src/lib/types.ts`（`FrameStyle`、`SlideBackground`、`DeviceLayer`、`ExtraDeviceId`）
- 背景渲染：`src/components/editor/slide-background.tsx`（主题/纯色/渐变/图片、panorama、scrim、blob）
- 边框与多设备：`src/components/editor/slide-canvas.tsx`（`DeviceVisual`、`renderExtraDevice`）
- 控件：`src/components/editor/background-panel.tsx`、`src/components/editor/inspector.tsx`
- 预设：`src/lib/presets.ts`、`src/components/editor/preset-gallery.tsx`
- 迁移与清洗：`src/lib/storage.ts`

### 4.2 八套预设

主题层从 5 套扩到 9 套，新增 `midnight-glow`、`sunset-pop`、`paper-ink`、`mint-studio`，让预设不必都落在原来的 Clean Light/Dark Bold 上。**[实读]**

| id | 主题 | 适用 | 特征 |
|---|---|---|---|
| `clean-studio` | Clean Light | 手机/平板 | 居中、留白、真实机身 |
| `midnight-aurora` | Midnight Glow | 手机/平板 | 极光照片 panorama、solid 边框、浅字 |
| `warm-editorial` | Warm Editorial | 手机/平板 | 纸张背景、左对齐、设备偏心 |
| `bold-pop` | Sunset Pop | 手机/平板 | 纯色块、无边框卡片、高对比 |
| `paper-ink` | Paper & Ink | 手机/平板 | 纸张肌理、墨色 solid 边框 |
| `tablet-split` | Mint Studio | Android 7"/10" 横屏 | `split-landscape` 左右分栏 |
| `duo-unfolded` | Midnight Glow | iPhone Duo | 宽画布极光、solid 边框 |
| `watch-focus` | Mint Studio | Apple Watch | 紧凑单屏、少装饰 |

预设应用行为：

- **保留**：`label`、`headline`、`screenshot`、`screenshotSecondary`、`textElements`、屏数。
- **替换**：`themeId`、每屏 `layout`、`background`、`frameStyle/frameColor`、`captionAlign`、主/副/额外设备的 transform 与 extraDevices。
- 若 deck 屏数多于预设 recipe 数，**复用最后一条 recipe**（与 shipp 的 `Math.min(index, screens.length - 1)` 一致）。**[实读]**
- 兼容性：按 `devices` / `orientation` / `platform` 过滤；不兼容的卡片禁用并标注“not for this device”。**[实测]**

### 4.3 归一化几何：这次最重要的“避坑”

shipp 的配方是像素值，换设备就失真。本次 preset 的几何单位：

- `x` / `w`：画布宽度比例；
- 设备高度：由当前设备的机身比例（`frameAspectFor`）算出，不写死；
- 纵向：`y`（顶边比例）、`bottom`（距底边比例）、`centerY`（元素中心比例）三选一；
- caption 的 `h`：画布高度比例。

所以同一套 `bottom: 0.02` 在 1320×2868 和 2064×2752 上都会贴着底边，而不是像 shipp 的 `offsetX: -1290` 那样只对一档画布成立。**[实读 + 实测]**

### 4.4 有意不借的部分

| 不借 | 原因 |
|---|---|
| `tmpl/*.json` 直接导入 | 字段形状是旧 runtime，含坏对象/负 scale；直接导入会静默出错 |
| Konva 渲染器 | 本仓库的导出/门禁依赖 DOM 快照；换 Konva 会破坏 `modern-screenshot` 链路与浏览器验证 |
| 单画布 1290×2796 | 会丢掉 6.9"/6.5"/Duo/Android 的尺寸覆盖 |
| Pexels/Unsplash 热链 | 不可复现、CORS 风险；改为本地 `public/backgrounds/*.svg` |
| 运行时 JSON preset loader | 类型化 recipe 在 `tsc` 阶段就能拦住坏字段；模板作者仍需跑构建 |

---

## 5. 验证

### 5.1 静态与构建

```bash
cd resources/template/app-store-screenshots
bun install --frozen-lockfile        # 本机需把 TMPDIR/BUN_INSTALL_CACHE_DIR 指到工作区
tsc --noEmit                         # exit 0
next build                           # ✓ Compiled successfully；/ 149 kB
```

### 5.2 预设几何

仓库内脚本 `resources/template/app-store-screenshots/scripts/check-presets.ts` 对 8 套 preset × 所有兼容设备/方向（iPhone、Duo、iPad、Watch、Android 手机、7"/10" 竖横屏）应用 6 屏假数据：

- 所有 transform 的 `x/y/width/height` 有限且 >0；
- 每个设备元素至少 10% 面积落在画布内；
- 额外设备图层 transform 合法。

结果：`ALL PRESETS OK`。**[实测]**

### 5.3 真浏览器 DOM

```bash
next start -p 3100
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --user-data-dir="$PWD/.tmp/chrome-profile" \
  --virtual-time-budget=12000 --dump-dom http://127.0.0.1:3100/ > dom.html
```

- DOM 约 4.4 MB（截图内联为 `data:` 属正常）；
- `grep -cEi "Unhandled Runtime Error|Application error|TypeError"` = **0**；
- 真实文案 “Test the aurora” 存在；
- 背景 `/backgrounds/aurora.svg` 出现在 DOM 中。**[实测]**

### 5.4 画廊与应用预设（CDP）

用 Chrome DevTools Protocol 驱动：

1. 点击工具栏 **Presets** → 画廊出现（`Preset gallery` 文本为 true）；
2. 点击 **Midnight Aurora**；
3. 回读 `/api/project`：

```json
{
  "theme": "midnight-glow",
  "inverted": false,
  "frame": "solid",
  "background": { "type": "image", "image": "/backgrounds/aurora.svg", "panorama": true, "overlay": "top" },
  "headline": "Test the aurora\nbackground.",
  "label": "MEET"
}
```

- 文案与截图保留，主题/边框/背景换掉；
- 运行时异常 **0**。**[实测]**

### 5.5 导出

- 3 屏 × 2 语言 × 4 个 iPhone 尺寸 = **24 张 JPG**；
- 抽查 `1320×2868/en/01-hero.jpg`，`sips` 像素精确为 1320×2868；
- 实际查看导出图：极光背景、solid 边框、浅色标题正确；
- 带额外设备图层的单屏项目导出 4 档尺寸，额外图层（solid、旋转 -10°、opacity .8）出现在成品左侧。**[实测]**

> 测试用的临时项目 JSON/截图已恢复/删除，未污染模板自带样例。

---

## 6. 已知边界与下一步

1. **预设不增删屏。** 它按现有屏数应用，超出 recipe 数复用最后一条。若需要“一键 6 屏故事线”，应另加“替换 deck”动作并明确会覆盖现有屏。**[实读]**
2. **额外设备共用当前设备族。** `extraDevices` 都用当前 `device` 的机身比例；不能在同一屏混 iPhone + iPad。shipp 也只有一个 global device；若要做混合设备，需要给 `DeviceLayer` 增加 `device` 字段并扩展注入/导出。**[实读]**
3. **Connected 模式会跨屏。** 预设里的边缘设备可能侵入相邻屏（这是 Connected 的设计），导出会按屏裁切。若希望每屏严格独立，切到 **Isolated**。**[实读 + 实测]**
4. **panorama 缩略图是近似。** thumb 只渲染三屏切片，横向位置不等于整副 deck；最终导出按真实屏序，已验证。**[实读]**
5. **solid/none 是等比近似。** 它们保持当前机身比例，截图用 `object-fit: cover; object-position: top`；极端长宽比的截图可能裁切。`real` 仍是默认和最精确的机身。**[实读]**
6. **文字对比度不自动推断。** 深色照片要浅字，需 `inverted=false`（深色主题）或 `inverted=true`（浅色主题）+ scrim；`inverted` 的语义是“切到 theme.bgAlt/fgAlt”，不是“深色”。**[实读 + 实测]**
7. **背景图不逐语言。** `background.image` 是单字符串；若某语言需要不同照片，当前要按语言拆项目。可作为下一步把 `image` 扩展为 `LocalizedText`。**[实读]**
8. **不提供 shipp JSON 转换器。** 若未来确有存量 shipp 模板要迁移，建议写“一次性转换 + 人工核对”的脚本，只映射构图概念（screen count、device count、背景类型、frameStyle），不映射像素/负 scale；转换结果仍要过本仓库的预设几何检查。**[推断]**

---

## 7. 在其他项目升级到最新模板

模板 `src/` 是复制进每个项目的，改完不会自动生效；而项目里的 `editor/src/` 不入库，本地改动只存在 `editor/patches/`。所以**不能**直接 `cp -a 模板/src editor/src`，否则本地补丁丢失；也不能只改 `editor/src` 不重生成 patch，下一次升级会被整体覆盖。

本次新增的 `scripts/update_template.py` 按 workspace 做受控升级：

```bash
# 先 dry-run：只打印模板 hash、旧 hash、patch 数、备份位置
python3 scripts/update_template.py --app-root ~/Projects/MyApp

# 确认执行：旧 patch 应用到新模板 → 审计 → 备份 → 替换 → 重生成 patch/hash
python3 scripts/update_template.py --app-root ~/Projects/MyApp --confirm

# 批量（脚本逐个 workspace 执行，任一失败即非零）
python3 scripts/update_template.py \
  --app-root ~/Projects/OneDayMemory \
  --app-root ~/Projects/VoiceRefine \
  --confirm

# 新鲜度门：TEMPLATE_VERSION 必须等于当前模板 hash
cd ~/Projects/MyApp/asc-workspace
python3 <skill>/scripts/audit_editor_patch.py --fail-on-drift
```

行为与边界：

- `TEMPLATE_VERSION` 的 `src_sha256` 已是当前模板 → 不改。
- 有本地 patch：在 staging 里应用旧 patch；`.rej`、反向 patch、二进制 patch、`[BLOCKING]` 任一出现即中止，`editor/src` 不动，staging 留在 `<ws>/.cache/template-update/` 供排查。
- 通过后备份到 `<ws>/.cache/template-update/<name>-<hash>-<timestamp>/`，替换 `editor/src`，把差异重生成单份 `0001-local-src.patch`，并重算 `TEMPLATE_VERSION`。
- 没有本地 patch：直接更新，写 `00-no-local-changes.md`。
- 只支持 v2 的 `<app>/asc-workspace/editor/`；legacy `app-store-screenshots/` 先跑 `migrate_workspace.py`。
- 旧 patch 冲突时不要逐条塞 `.rej`：其中可能混着「旧模板退版」。按 `references/git-boundary.md` 的
  「patch 冲突：三路合并」处理；ODM 1.7.x 的 1027 行旧 patch 复核后只剩 93 行真正的本地功能
  （`no-device` 收尾格小字）。
- 升级后必须 `cd editor && bun install && bun run build`，重开编辑器，**全量重导**并重跑门 3/4；模板改动会改变像素，`tsc` 通过不代表画面没变。

CI / 导出前建议把 `--fail-on-drift` 设为硬门：

```bash
python3 "$SKILL/scripts/audit_editor_patch.py" --fail-on-drift
```

这样项目只要还没升级到最新模板，就会在审计阶段失败，而不是带着旧模板继续出图。

## 8. 证据索引

| 事实 | 位置 |
|---|---|
| 8 套运行时模板为手写 TS | `~/Projects/shipp/src/store/templates.ts:90-483` |
| `tmpl/*.json` 无引用 | `grep -rn "tmpl/" ~/Projects/shipp/src ~/Projects/shipp/scripts`（0 命中） |
| scale 语义冲突 | `src/store/templates.ts:8-14` vs `src/engine/layout-engine.ts:42-43` |
| 模板字体 scale/textAlign 未使用 | `src/services/template-service.ts:91-106`；`src/components/canvas/TextLayer.tsx:124` |
| 背景 offsetX 为 1290 像素步进 | `src/store/templates.ts:118-148` |
| 固定画布尺寸 | `src/constants/canvas.ts:16-25` |
| 坏渐变对象 | `~/Projects/shipp/tmpl/red note.json` |
| 背景目录缺失 | `~/Projects/shipp/public/backgrounds`（不存在） |
| 后端无模板 API | `~/Projects/shipp-backend/schema.sql`；`src/index.ts` |
| 本仓库新增预设 | `resources/template/app-store-screenshots/src/lib/presets.ts` |
| 本仓库背景渲染 | `resources/template/app-store-screenshots/src/components/editor/slide-background.tsx` |
| 本仓库边框/多设备 | `resources/template/app-store-screenshots/src/components/editor/slide-canvas.tsx` |
| 本仓库背景/边框/图层控件 | `resources/template/app-store-screenshots/src/components/editor/background-panel.tsx`、`inspector.tsx` |
| 本仓库画廊 | `resources/template/app-store-screenshots/src/components/editor/preset-gallery.tsx` |

---

## 9. 复现命令（摘要）

```bash
# 静态检查 / 构建
cd resources/template/app-store-screenshots
TMPDIR="$PWD/.tmp" BUN_INSTALL_CACHE_DIR="$PWD/.tmp/bun-cache" bun install --frozen-lockfile
./node_modules/.bin/tsc --noEmit
TMPDIR="$PWD/.tmp" bun run build

# 预设几何（模板自带脚本）
bun run check:presets

# 浏览器验证（另起 next start -p 3100）
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --no-sandbox \
  --user-data-dir="$PWD/.tmp/chrome-profile" \
  --virtual-time-budget=12000 --dump-dom http://127.0.0.1:3100/
```

> `shipp` 侧只做了只读检查；没有启动 Tauri、没有改 `~/Projects/shipp` 或 `shipp-backend` 的任何文件。

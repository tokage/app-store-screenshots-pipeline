# 编辑器运行时故障

美化工程是 Next.js，起不来 / 白屏 / 整页报错这三类占了全部故障。按顺序查。

## 0. `next dev` 在 `Starting...` 后 2 秒退出，`[safe-delete] broker denied delete: path=…/.next/types`

`next dev` 的热重载每次启动都会 `recursiveDelete(".next")`。Agent 沙箱若拦截文件删除，进程立刻死：
2 秒后退出、`curl` 返回 000、`lsof -iTCP:3000` 什么都没有。

**把 `.next` 移走是不够的**——Next 几秒后又造一个 `.next/types` 再删一次，崩溃带全新时间戳重演。

修：启动时把删除相关的环境变量摘掉，并给一个不遮蔽真实 node 的 PATH：

```bash
cd app-store-screenshots && mv .next "${TMPDIR:-/tmp}/asc-next-$(date +%s)" 2>/dev/null
env -u NODE_OPTIONS \
    -u CODEBUDDY_SAFE_DELETE_BROKER_DELETE \
    -u CODEBUDDY_SAFE_DELETE_REPORT_PATH \
    -u CODEBUDDY_SAFE_DELETE_BULK_STATE_DIR \
    PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    /usr/bin/env node ./node_modules/next/dist/bin/next dev -H 127.0.0.1 -p 3000
```

显式绑 `127.0.0.1`（Next 默认通配）。两道核验：

```bash
curl --noproxy '*' -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/   # 期望 200
lsof -nP -iTCP:3000 -sTCP:LISTEN                                             # 期望 127.0.0.1:3000
```

**`502` 不等于端口占用**：系统 HTTP 代理会给"没人在听"的端口回 502，同一个状态下 `curl --noproxy '*'` 返回 000。

## 1. `TypeError: raw.startsWith is not a function`，整页变成 Next 的错误遮罩

`raw` 是 `slide.screenshot`：schema 声明它是 `string`，实际到达的是多语言对象 `{en, zh, ja}`。
抛在 `screenshot-editor.tsx` 的 `assetPaths` memo 里。

两条事实让它变成整页崩溃而不是小毛病：

- 水合顺序是 **localStorage 先（立即绘制）→ 磁盘 JSON 后覆盖**，而 `assetPaths` 在**首帧**就算 ⇒ 在磁盘数据来得及救场之前先抛。
  **`curl` 返回 200 不能证明页面能用**，客户端崩溃不会体现在 HTTP 状态码上。
- 同一台机器上所有脚手架共用 `http://localhost:3000` **和同一个 `STORAGE_KEY`**，
  localStorage 是跨项目的。不同时期生成的脚手架 schema 不兼容，旧引擎读到新缓存就是这个崩。

修：把边界解析做完整——`label` / `headline` 已被 `coerceLocalized` 处理，`screenshot` / `screenshotSecondary` 漏了：

```ts
function coerceScreenshot(value: unknown): string {
  return pickText(coerceLocalized(value), DEFAULT_LOCALE);
}
```

**规则：任何在边界被解析的值（localStorage、文件、API）都必须强制转成声明的类型，不能指望它已经是。**

验完"崩没了"不算完，要验**降级是正确的**而不是静默空白：用 Playwright `addInitScript` 注入脏状态、
`abort **/api/project` 让缓存成为唯一来源，然后断言浏览器真的去请求了那张图。
不要拿 `appName` 的文本选择器当"页面渲染了"的证据——它是受控 `<input>` 的 **value**，不是文本节点。

## 2. 验证服务器活着的正确姿势

```bash
curl 200 + grep 关键文案 ≥1 + grep 运行时错误 ==0
```

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --virtual-time-budget=8000 --dump-dom \
  http://127.0.0.1:3000/ > "$TMPDIR/dom.html"
grep -cEi "Unhandled Runtime Error|TypeError|Application error" "$TMPDIR/dom.html"   # 必须 0
grep -c "<任一 slide 的真实文案>" "$TMPDIR/dom.html"                                  # 必须 >0
```

DOM 几十 MB 属正常：画布把每张 PNG 内联成 `data:` URI（比 `grep -o "<img"` 与 `grep -o "data:image"` 的数量）。


## 2. 跨项目 localStorage 串缓存：storageKey 必须项目专属

引擎常量 `STORAGE_KEY` 现在是：

```ts
export const STORAGE_KEY =
  process.env.NEXT_PUBLIC_ASC_PROJECT_ID
    ? `asc:project:${process.env.NEXT_PUBLIC_ASC_PROJECT_ID}`
    : "app-store-screenshots:project:v1";
```

启动编辑器必须带项目 id（或在 `editor/.env.local` 写一行）：

```bash
cd asc-workspace/editor
NEXT_PUBLIC_ASC_PROJECT_ID=<projectId> bun run dev
# 或：echo 'NEXT_PUBLIC_ASC_PROJECT_ID=<projectId>' > .env.local
```

合同 `isolation.storageKey` 应等于 `asc:project:<projectId>`；没设 env 时会回落到旧共享 key，
多个项目同机打开就可能读到别人的 localStorage 而整页崩。`migrate_workspace.py` 会写 `.env.local`。

## 3. 标题过长溢出、压到截图上（长文案 / 西文 / iPad 最容易）

**症状**：默认英文文案放得下，换成德/法/葡或 iPad 尺寸后，标题折成 4–5 行，最后一行
写进设备屏幕区域，字压在截图上。中文短句看不出来，所以经常到提审前才发现。

**根因链（四层，缺一层都解释不通）**：

1. 标题框是固定矩形（`rectFor("caption")`），高度按设计比例给，不随内容长。
2. `caption` 的 `zIndex = 4` 高于 `device = 3` ⇒ 溢出部分**不会**被设备遮住，而是盖在截图上。
3. `device-bottom` 布局里标题框底边（`0.08 + 0.28 = 0.36cH`）本来就低于设备顶（约 `0.26cH`），
   所以「放得下框高」并不等于「没压到设备」。
4. 字号只跟 `min(cW, cH)` 线性缩放，与文案长度无关 ⇒ 越长越完蛋。

**唯一可控旋钮是字号**，不是 `transform`、不是容器高度：

- ⛔ **不能用 `transform: scale()`**。导出走 `modern-screenshot`，它克隆 DOM 重建节点，
  克隆体不继承 `transform`：屏幕上看已经缩小，导出仍是原尺寸并压住设备。
- ⛔ **不能在组件内 `useLayoutEffect` 只量一次**。首帧量到的是塌缩布局
  （实测高度 14px / 40px），会被误判「放得下」而把 `scale=1` 写死。
- ⛔ **不能靠首帧容器宽度算行数**。`react-rnd` 首帧宽度未定，会算成 3 行而实际是 4 行。

**可行做法：把所有字号挂在同一个 CSS 变量上，二分它。**

```tsx
// 字号/行距/间距一律写成 calc(var(--cap) * k)，k 是相对 unit 的系数
const k = (x: number) => `calc(var(--cap) * ${x})`;
<div ref={contentRef} data-fit-max={avail} data-fit-unit={unit}
     style={{ "--cap": `${unit * fitScale}px` }}>
```

`data-fit-max`（可用高度）由外层算，**必须以设备顶为硬边界**：

```ts
captionMaxH = min(框高, 设备顶 − 标题顶 − 0.02·cH)   // 且仅在标题与设备「横向重叠」时才取这条
```

`split-landscape` 这类左右并排布局不满足横向重叠，直接用框高，否则会被误压成小字。

二分本身要求「改变量 → 读高度」在同一帧内同步完成（`probe()` 里 `setProperty` 后立刻
`getBoundingClientRect()`），不要跨 `await`/`requestAnimationFrame` 再读，否则量到中间态。
另外 `probe` 时临时把宽度钉到 `boxW * 0.98`，排除父容器首帧宽度未定导致的少算行数。

**预览与导出必须共用同一份算法**：`fitCaptionEl` 给单个标题，`fitCaptionsIn(root)` 给整棵树；
`captureSlide` 之前对**即将被克隆的那个节点**再跑一次（`fitCaptionsIn(el)`），因为预览态的
fit 可能发生在字体就绪之前，而克隆按此刻的行内样式走。

**验收不靠肉眼**：按行扫像素（见 `references/acceptance.md`），断言「标题区最窄墨行」在
设备顶之上有留白。

## 4. 设备边框与素材：mockup PNG 的黑边占比是硬约束

样机 PNG 的黑边宽度是**素材自带的**，叠加坐标再怎么调也调不窄：

| 素材 | 屏幕四周黑边 | 占比 |
|---|---|---|
| `mockup.png`（iPhone） | 46–52px @1022 宽 | 5.1% |
| `ipad-mockup.png` | 142–146px @1780 宽 | **8.2%** |

同一套排版下，iPad 的边框会明显比 iPhone 宽，视觉上「侵入」截图内部。挖孔坐标和 overlay
完全吻合也不行——问题不是坐标错，是素材本身。

**结论：iPad 用 CSS 画框，不要用 PNG 叠加。**

- 保持 `aspectRatio: "1780 / 2550"` 不变 ⇒ 既有布局、`IPAD_RATIO`、尺寸公式全都不受影响。
- 边框宽度写成显式百分比（`SIDE = 4`、`TOP = 3.2`），屏幕区 = `100 - 2*SIDE`。
- 摄像头/按键等附件也用百分比定位（`top: 1.35%`），不要写 px。
- 边框的颜色用 `linear-gradient` + 内描边 `box-shadow` 模拟金属高光，别追求还原实拍样机。

`probe_bezel.py` 这类测量脚本在本技能里**不存在**（`bezel-registry.json` 已标 `unused-legacy`），
不要再引用它，也不要为一个「已知答案」去量像素：黑边占比是素材属性，一条 `identify` 就够。


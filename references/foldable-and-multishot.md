# 折叠设备与一次启动多格

这一份只讲两件在普通手机上不会遇到的事：**折叠设备的姿态**，以及**把多格压进一次启动**。

## 一、折叠设备：姿态必须自动化，且旋转后要等画面

折叠屏模拟器每次重启都回到外屏（折叠态），而 ASC 的 `IPHONE_DUO` 槽只认**内屏展开态**。
不摆姿态的后果是：脚本一切正常，图的尺寸却是外屏 1398×2034，收货门报尺寸不符。

### 工具

`simctl` / `devicectl` / `XCUIDevice.shared.orientation` **都报成功但不生效**。可用的是厂商自定义 HID：

```bash
brew install skarol/tap/duoctl
# duoctl 通过 simctl spawn 起 helper，发 usage page 0xFF61 / 0x5B 的铰链滑块事件（0–180°），
# 由 locationd 折算成铰链角度。
```

### 顺序：先展开，再判方向，横置才转

目标姿态只有一个：**内屏 + 竖置**。展开和旋转是两件事，不能串成一个无条件序列。

```bash
duoctl open                       # 内屏（已在内屏就别再 open，白等一次展开转场）
sleep "$POSE_SETTLE"              # 等 4s；state 先于画面就报新姿态
duoctl state                      # 读 activeScreen 与 orientation
#   竖置 → 到此为止，一次都不转
#   横置 → 只转一次：
# ⛔ 不要用 `duoctl rotate` 做单步：它是高层封装，内部会依次尝试
# portrait / landscape-left / landscape-right / pud 四个方向（每个 0.6s），
# 表现就是「2 秒内来回转」。单步用 devicectl：
xcrun devicectl device orientation get -d "$UDID"
xcrun devicectl device orientation rotate right -d "$UDID"   # 相对 90°
xcrun devicectl device orientation set portrait -d "$UDID"   # 绝对（物理方向）
# 每次都读回 get + active display；≥10s 后再决定是否下一步
sleep "$POSE_SETTLE"              # 再等；⛔ 不要在 rotate 后立刻判定
duoctl state                      # 校验 inner + portrait
# 兜底判据：拍一张探针图，比像素是否落在 profile 的 pixels 集合里
```

**⛔ 不要连转。** 展开后系统给的方向不一定是竖的（宽屏常落在横置），所以「先读再转」
是必须的；而一旦转过就**不要再转第二次**——第二次 rotate 会把刚转好的画面再转回去，
而 duoctl 每次调用都返回成功，现场表现就是"怎么摆都摆不上"。转一次仍不竖，说明原因
不在方向（铰链角度、App 支持的 orientations），先 `shutdown` 重来，别继续转。

这组规则有脚本出口，不要手写：`bash scripts/duo_pose.sh <profile>`。

**⛔ 最常见的坑**：`state` 已经报 `inner + portrait`，画面还在旧姿态上。判定必须以**图像像素**为准，
不以 `state` 为准。

### 半折（有折痕）时的布局约束

折痕落在内容里就会把一张卡片切成两半。列表类布局要满足：

- 折痕激活时列数取**偶数**（`n - (n % 2)`），让分界落在列间；
- 判据取"折痕是否激活"（`isActive`），**不要拿屏宽当门**——同一块宽屏在展开与半折下宽度可能相同；
- 只有一列时不做偶数化（两列会比目标宽度还窄，此时折痕只能落在内容内）。

## 二、一次启动多格：省掉 N 份启动开销

### 能压就压

区级整批（一次 `xcodebuild` 跑完该区全部格）已是标配；格级也能压：前 N-1 格在同一用例里顺序拍完，
避免每格一次冷启（实测一个区从 6 次启动压到 2 次，单区省 2–3 分钟）。

### 但有一格必须单独启动

最后一格若停在「信息态」（正文 + 地图 + 动效），App 会持续重绘、永不静默，`snapshot()` 内部的
`Wait for app to idle` 会永久挂住——和"模拟器卡死"长得一模一样。详见 [failure-patterns.md](failure-patterns.md) 的“测试/截图”模式。

拆分原则：

```swift
// 一次启动拍前五格，中间任何一格失败都不中断，保证能收回尽可能多的图
func testShotAllFive() { continueAfterFailure = true; … }

// 最后一格独立启动；名字要排在字母序**之后**（testShot06 会先跑并把状态搞脏）
func testShotLastPhotoDetail() { continueAfterFailure = false; … }
```

- 用例按**方法名字母序**执行，不是书写顺序。
- 最后一格无论断言成败都要拍一张再关详情；断言失败后不要读 `.frame`（元素已无匹配，会抛异常终止整条用例）。

### 首屏日期要钉死

按"今天"筛照片的 App，演示照片的 EXIF 日期是准备那天写死的，**过了那天第一格就是空的**。
症状是超时而不是报错（一次实测在一个 AX 查询里从 38.97s 直接跳到 792.60s，日志零 error）。

```swift
// 启动参数钉死首屏日期；截图不需要"真的是今天"
private static let pinnedDisplayDate: Date? = {
    let args = ProcessInfo.processInfo.arguments
    guard let i = args.firstIndex(of: "-DisplayDate"), i + 1 < args.count else { return nil }
    let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.timeZone = TimeZone(identifier: "UTC")
    return f.date(from: args[i + 1])
}()
var displayDate: Date = Self.pinnedDisplayDate ?? Date()
```

抓图脚本每区都要把这个值写进 ephemeral 的 `display-date.txt`，和 `language.txt` 一样是运行期输入。

## 三、区级批量：一门一区

```bash
for loc in $LOCALES; do
  terminate_app                                  # 先把残留进程收掉，否则上一区状态污染下一区
  use_store    "$loc"   || { echo "✗ $loc 种子库"; exit 1; }
  shoot_locale "$loc"   || { echo "✗ $loc 出图";   exit 1; }
  verify_shots --root "$SHOTS" --locales "$loc" || { echo "✗ $loc 收货门"; exit 1; }
done
```

无门链式（`for l in …; do shoot $l; done`）会把一次失败放大成 N 次排查——
这也是"跑了九区只收到三区图"的唯一成因。

### 长批次的后台收口

后台跑时 `xcodebuild` 可能卡在 AX 会话上不退出，批次永远不结束。给每区设**墙钟上限**，
超时先 `SIGTERM`，15s 后补 `SIGKILL`；并且**只在收到足够张数后才允许宽限**，否则宽限会把失败拖成静默通过。

### 别在运行中改脚本

正在跑的批次读的是启动那一刻的脚本。中途编辑会得到 `syntax error`，而产物已经被拷走一半——
比"跑失败"更难收拾。要改就先停批次。


## 三、运行中姿态：fastlane snapshot 会重启 Simulator

实测（2026-10-26）：姿态摆成 `inner + portrait` 后启动 `fastlane snapshot`，
第一张图仍是 **1398×2034 外屏**；同时 `duoctl state` 报 `inner/portrait`。
原因是 `snapshot` 会 `open -a Simulator` 并卸载/重装 App，设备姿态在这期间被折回，
而状态查询仍可能报旧值。

规则：

- **判据必须是像素**（2007×2853），不能只看 `duoctl state`。
- 运行中守卫（`--keep`）必须把日志写文件，不能丢 `/dev/null`；日志是唯一能判断
  「守卫是否纠正过」的证据。
- 如果守卫仍压不住：改**直调 `xcodebuild test`**（不经过 snapshot 的 Simulator 重启），
  或先 `simctl terminate` App 再摆姿态，保证测试启动时是内屏。
- 收货门必须拿最终产物再判一次尺寸；跑前姿态正确不等于产物正确。


## 四、运行模式

自动化默认 headless：`xcrun simctl boot` + `bootstatus`，不打开 Simulator/Device Hub 窗口。
姿态与截图都通过 `simctl`/`duoctl`/host capture 完成；GUI 只用于人工排障。

## 五、Duo 姿态控制方法（2026-10 调研）

| 动作 | 推荐命令 | 说明 |
|---|---|---|
| 铰链展开/半折 | `duoctl open` / `half` / `hinge <deg>` | IOHID/Device Hub 同源；duoctl 只适合铰链 |
| 读方向 | `xcrun devicectl device orientation get -d <udid>` | simctl 没有 orientation 命令 |
| **单步 90°（内屏）** | `xcrun simctl spawn <udid> ~/.cache/duoctl/duoctl-helper-* orientation landscape-left` | 实测：一次 guest 事件即从横屏到竖屏；Device Hub 同源 |
| 物理方向读回 | `xcrun devicectl device orientation get -d <udid>` | `set` 只改物理传感器，**不保证 UI 旋转**（实测 get=portrait 时 UI 仍 rot90） |
| 读面板/rotation | `duoctl state` 或 `xcrun devicectl device info displays -d <udid> --json-output -` | 以 active display 为准 |
| 禁止 | `duoctl rotate` | 内部循环四个方向，2 秒内连续转，黑屏时更糟 |

**实测映射**：内屏竖屏 `rot0` ↔ guest helper `orientation landscape-left`（一次事件，等 10s 后读回）。
`devicectl get` 是物理传感器，可能显示 `portrait`/`portraitUpsideDown`，不能当 UI 方向；
`devicectl set` 也不保证 UI 跟着转（实测失败）。合同字段：`innerPortraitGuestOrientation: landscape-left`。

**黑屏**：停止发旋转；先等/重读面板，必要时重启模拟器或回 Device Hub 手动摆。连续转只会更糟。

参考：[auto-mobile #8351](https://github.com/kaeawc/auto-mobile/issues/8351)（simctl 无 orientation；
devicectl get/set/rotate 在模拟器可用；Duo 可能需 hinge/orientation relay）、
[auto-mobile #8343](https://github.com/kaeawc/auto-mobile/pull/8343)（hinge 经 IOHID/CtrlProxy，
Device Hub 同源信号）、[baguette #97](https://github.com/tddworks/baguette/pull/97)
（Duo 旋转走 guest pose helper；orientation 曾“报成功但不转”；超时要停）。

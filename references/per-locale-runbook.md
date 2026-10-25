# 出图 Runbook：一次性准备 → 每区循环 → 收尾

这不是读物，是**打勾表**。每一行都有判据，判据不过就停在原地，不许跳到下一行。

为什么要有它：出图的失败几乎全是静默的 —— 文件名对、张数看着差不多、打开也像那么回事，
但像素是上一区的、语言没生效、尺寸是外屏的、第六格其实是空态。这些都不是"报错"，
是"看起来成功了"。所以每一步都要一个**能立刻判死的回执**，而不是"应该没问题"。

---

## 0 先做项目适配：把占位符换成你自己项目的值

清单的**骨架和约束对所有项目一样**，只有下面这几个值不同。全部从项目自己的两个文件取，
不要手抄：

| 占位符 | 来自 | 说明 |
|---|---|---|
| `<BUNDLE_ID>` | `listing.json` 的 `bundleId` | `simctl terminate` / `get_app_container` 都要 |
| `<APP>` | `listing.json` 的 `appName` 或 pbxproj 的 scheme | `xcodebuild -scheme` |
| `$LOCALES` | `listing.json` 的 `locales` | **工程内部码**（`en`），不是 ASC 码（`en-US`） |
| `$FRAMES` | `listing.json` 的 `screenshotSpec.countPerDevice` | 每区几格 |
| `$SLUGS` | `listing.json` 的 `slides[].slug` | 顺序即格序，与文件名中段一致 |
| `$PX` | `device_profiles.json` 的 `pixels` | 第一个值就是目标尺寸 |
| `$UDID` | `init_simulator.sh --status-bar` 的输出，或 `udidFile` | **不要手抄 UDID** |
| `$CACHE` | `~/Library/Caches/tools.fastlane/screenshots` | fastlane snapshot 的固定缓存目录 |
| `<SHOT_PREFIX>` | 抓图产物文件名前缀 | 文件名形如 `<前缀>-01-on-today.png`，与 `slides[].slug` 拼成完整名 |
| `<SHOOT_LANE>` / `<SEED_LANE>` | 项目 Fastfile | 技能不替你定 lane 名 |
| `$VERSION` | 本轮要发布的 ASC 版本号（如 `1.7.0`） | 文案门用它定位 `canonical/version/$VERSION/` |

两个 lane 名、启动参数、种子库路径是项目自己的事；下面只规定**顺序**和**判据**。

> 若项目没有对应的 lane/脚本，就在 `fastlane/scripts/` 下补一个薄的，不要把这些步骤
> 散在对话里手工执行 —— 手工执行的东西，第二轮就一定漏。

---

## A 一次性准备：只做一遍，产物要归档

### A0 过文案门：两份材料没落位就停

```bash
python3 scripts/preflight_listing.py --listing listing.json \
  --metadata-root asc-metadata --version "$VERSION"
```

检查两样东西：**截图场景文案**（`slides` 每格 `slug/scene/title/caption/expect` 齐全，
`sources.slides` 指向真实分镜文档）与**最新版 ASC 元数据**（`sources.releaseNotes` 指向
各语言区更新说明，`canonical/version/$VERSION/` 存在）。

**判据**：`exit 0`。`--skip-metadata` 得到的通过必须记成「未验证」，不许写成通过。

**不合格的含义**：`exit 1` —— 此时**一步都不许往下走**，尤其不许"先抓图，文案后补"。
输出里「必须问」的那些只能由用户答复，按三选一（给路径 / 授权起草 / 沿用线上）问完再动手。
契约与询问模板见 `listing-and-devices.md` 的「截图前的文案门」。

### A1 样片进相册，日期必须"落在当天"

演示照片的 EXIF 日期决定 App 里"某年某月某天"的分组。按「从今年往前数五年」分布写入，
**每张的月日要等于今天**（这样首屏"去年今天"才有内容）。

```bash
# 逐张 -set filecreationdate / 或用脚本改写 EXIF，再一次性导入
xcrun simctl addmedia "$UDID" prepared/*.jpg
```

**判据**：App 里能看到 ≥3 个年份分组，且最近一组就是今天。
**不合格的含义**：首屏是空态，抓图会拍到一个空页面且不报错（超时而不是失败）。

> 日期不能写死成"准备那天"。过了那天，第一格就永远是空的。
> 要么按今天生成，要么用启动参数把首屏日期钉死（见 `foldable-and-multishot.md` 末节）。

### A2 编译 + 安装 + 授相册权限，一次做完

```bash
fastlane install_and_grant config:Release
```

**判据**（两条缺一不可）：
- 产物 mtime 晚于你最后一次改码的时间
  `ls -la fastlane/build/Build/Products/Release-iphonesimulator/<APP>.app/<APP>`
- 日志里该文件真被编译过：`grep -c "Compiling <File>.swift" "$TMPDIR"/asc-*.log` ≥ 1

**不合格的含义**：`shoot_locale` 只跑 UI 用例、**不构建 App**，拍的是模拟器上的旧包。
截图与改前逐像素相同，你会以为是修复没生效，然后换方向重做。

### A3 首次冷启动一次，让初始化跑完

```bash
xcrun simctl launch "$UDID" <BUNDLE_ID> && sleep 45 && xcrun simctl terminate "$UDID" <BUNDLE_ID>
```

首次启动会做数据库迁移、相册索引、引导页。**不做这一步，第一区第一格拍到的就是引导页或空白。**
45s 是经验值（通常 30–45s 足够），判据是：再打开时直接进主界面、没有引导层。

> 这是**装完 App 后**的一次冷启（空库 + 引导页），一次就够。
> 换完种子库之后每区还要再做一次，那是 B4，两件事不是同一件。

### A4 九语演示数据：造一次，归档，之后只换不造

```bash
fastlane <SEED_LANE> locale:all
# 归档到仓库外，换库时直接替换容器文件，比跑 lane 快一个量级
md5 ~/asc-seeds/*/seed.store | awk '{print $NF, $2}'
```

**判据**：九区 `md5` **互不相同**。全同 = 你其实只造了一份，语言根本没进种子库。

> ⛔ `prepare`（导入照片）与 `seed`（造 store）**不可重跑**。重跑 `prepare` 会重新分配
> `localIdentifier`，种子里写的照片 id 全部失效，整段旅程照片变空白。详见
> `multilocale-batch.md` §7。

---

## B 每个语言区：一区一事务，14 步

> **一区 = 一个事务。要么全部绿，要么停在原地修。**
> 任何"失败了就继续跑下一区"的写法，都会把一次失败放大成 N 次排查 ——
> 这也是"跑了九区只收到三区图"的唯一成因。

### B1 收掉残留进程，让它放手数据库文件

```bash
xcrun simctl terminate "$UDID" <BUNDLE_ID> 2>/dev/null || true
```

**为什么必须先做**：App 活着时 SwiftData 持着 `default.store` 的文件句柄，
直接替换会被旧库在下次写入时盖回去，症状是"换了库但数据没变"。

**判据**：`simctl spawn "$UDID" launchctl list | grep <BUNDLE_ID>` 无输出。

### B2 换本区的种子库

```bash
C=$(xcrun simctl get_app_container "$UDID" <BUNDLE_ID> data)
D="$C/Library/Application Support"
rm -f "$D"/default.store*                     # 连 -wal / -shm 一起清，残留会把内容盖回去
for f in ~/asc-seeds/"$L"/seed.store*; do
  cp "$f" "$D/default.store${f##*seed.store}" # 后缀原样带过去：'' / -wal / -shm
done
```

**判据**：`ls -la "$D"` 里三个文件（`.store` / `.store-wal` / `.store-shm`）的 mtime 都是刚才。

> 不是 `cp 通配 单个目标文件` —— 三个文件拷成同一个名字只会报错。
> SQLite 的 `-wal` / `-shm` 必须与主库**成对**替换。

### B3 写语言与地区，**读回来确认**

```bash
echo "$LANG_CODE"   > ~/Library/Caches/tools.fastlane/language.txt
echo "$LOCALE_CODE" > ~/Library/Caches/tools.fastlane/locale.txt
cat ~/Library/Caches/tools.fastlane/language.txt ~/Library/Caches/tools.fastlane/locale.txt
```

**判据**：`cat` 出来的两个值 == 本区目标值，逐字节相同（注意别多出换行以外的空格）。

**不合格的含义**：九区拍出来全是同一种语言，而且**不会报错**。唯一的暴露方式是
九区同帧 `md5` 全同（见 B14）。

> 这两个文件是 `fastlane snapshot` 的私有接口。绕过 fastlane 直调 `xcodebuild` 时
> **不会自动发生**，必须自己写。写完不读回，就是靠运气。

### B4 换库后冷启一次，让迁移跑完、让语言生效

```bash
xcrun simctl launch "$UDID" <BUNDLE_ID> && sleep 45
xcrun simctl terminate "$UDID" <BUNDLE_ID>
```

**这一步每区都要做，不是只做一次。** 理由有两个，都跟"为什么必须在 B2、B3 之后"有关：

1. **换库 = 打开一个新数据库**。App 首次打开新库要做 schema 迁移、索引重建。
   不做这一步，xcodebuild 的用例会在迁移未完成时开始点界面 —— 表现是找不到元素或超时，
   看起来像 UI 测试不稳定。
2. **语言只在首次初始化时被完整应用**。某些一次性初始化（日期格式器、本地化字符串缓存）
   在 App 第一次启动时确定。所以顺序必须是 **B3 写语言 → B4 冷启**，
   反过来的话 App 已经按旧语言初始化过，再写文件只对下一次启动有效。

**判据**：`sleep` 结束后 `terminate` 不报错，且再启动时直接进主界面（没有引导层、没有空态）。

> 45s 是经验值（通常 30–45s 够）。判据不是"等够 45 秒"，是"再打开时初始化已经完成"。
> 设备慢、照片多就往上加。

> 跟 A3 的区别：A3 是**装完 App 后**的第一次冷启（空库 + 引导页），一次就够；
> B4 是**换完种子库后**的冷启，每区一次。两件事不是同一件。

### B5 清掉缓存目录里上一区的图

```bash
rm -f "$CACHE"/<SHOT_PREFIX>-*.png
ls "$CACHE"/*.png 2>/dev/null | wc -l     # 必须是 0
```

**为什么不能省**：`snapshot` 把图先落在这个固定缓存目录。本区少拍一格时，
上一区留下的同名文件会**冒充本区成果被拷走** —— 张数对、尺寸对、内容是别的语言。
这是最难查的一种错。

**判据**：清零。

### B6 折叠设备摆姿态（非折叠设备跳过）

目标姿态固定为**内屏 + 竖置**。脚本内部是「展开 → 读方向 → 横置才转一次 → 校验 → 探针图比像素」，
**竖置时不发任何 rotate**：

```bash
bash scripts/duo_pose.sh <profile>
```

手工做时同理，顺序不能省：

```bash
duoctl open; sleep "$POSE_SETTLE"     # 已在内屏就别再 open
duoctl state                           # 看 activeScreen + orientation
#   竖置 → 直接进 B7，不要再转
#   横置 → duoctl rotate portrait 只转这一次
```

**⛔ 不要连转**：转过一次仍不竖就别再转第二下 —— 第二下会把刚转好的画面转回去，
而 `duoctl` 每次都返回成功，看起来像"姿态摆不上"。此时先 `shutdown` 再重来。

**判据**：`exit 0`。两点要说清：

- **非折叠档案静默跳过**，一个字节都不打印 —— 所以它可以无条件调用，判据就是返回 0 本身，
  不要等它输出。
- 折叠档案会打印方向处理结果（`已竖置不转屏` / `转竖一次`）与探针尺寸，尺寸必须落在
  `$PX` 集合里（它内部已 `sips` 比过，打印出来是为让你能贴进 C2 的汇总）。

**不合格的含义**：抓到外屏 1398×2034，或抓到内屏横置。`duoctl state` 报 `inner + portrait`
而画面还在旧姿态是常态 —— 判定必须以**像素**为准。

### B7 探针图确认尺寸，不符不许继续

```bash
duoctl screenshot "$TMPDIR/probe.png"
sips -g pixelWidth -g pixelHeight "$TMPDIR/probe.png"
```

**判据**：`== $PX`。不符就回去做 B6，别指望"后面会自己好"。

### B8 跑本区用例

```bash
bash fastlane/scripts/<SHOOT_LANE> "$L" <device>
```

- 前 `$FRAMES-1` 格压进**一条**用例顺序拍完（省掉 N 份冷启开销）；
- **最后一格单独一条用例**：它停在"信息态"时 App 持续重绘、永不静默，
  `snapshot()` 的 `Wait for app to idle` 会永久挂住，和"模拟器卡死"一模一样。

**判据**：日志出现 `** TEST SUCCEEDED **`，且有 `$FRAMES` 条 `Test Case ... passed`。

### B9 超时就杀，并且看日志最后一行判断卡在哪

给整区设**墙钟上限**（经验值：每格 ≤3 分钟）。超时先 `SIGTERM`，15s 后 `SIGKILL`。

```bash
tail -1 fastlane/logs/"$L".log      # 最后一条 Test Case 就是卡住/失败的那一格
```

**为什么看最后一行**：`| tail -8` 会把 `** TEST FAILED **` 之后的报错整段吞掉，
只剩批次状态，看起来像"随机失败"。

### B10 最后一格可以放弃，前五格照样能用

若 B9 判定卡在最后一格，**不要重跑整个区**。先收前 `$FRAMES-1` 格，最后一格按 B13 单独补。

**判据**：确认前 `$FRAMES-1` 格文件都在且 mtime 是本次。

> 这条是降级策略，不是"容忍失败"。放弃的那一格必须在 C2 里明确记成"缺第 N 格"，
> 不许含糊成"跑完了"。

### B11 六张图从缓存拷到本区结果目录

```bash
mkdir -p "$SHOTS/$L"
cp "$CACHE"/<SHOT_PREFIX>-*.png "$SHOTS/$L/"
ls "$SHOTS/$L"/*.png | wc -l        # 必须 == $FRAMES
```

**判据**：张数 == `$FRAMES`。

### B12 逐张比尺寸，不符的删掉

```bash
for f in "$SHOTS/$L"/*.png; do
  read w h < <(sips -g pixelWidth -g pixelHeight "$f" | awk '/pixel/{print $2}' | tr '\n' ' ')
  [ "${w}x${h}" = "$PX" ] || { echo "尺寸不符: $f (${w}x${h})"; rm "$f"; }
done
```

> 比较串必须两边同形。`${w}x${h}` 是 ASCII `x`，`$PX` 也必须是 ASCII `x`。
> 写成全角 `×` 会永远不相等 —— 每张都被判尺寸不符然后删光。
> 另外 macOS 自带 `sips` 输出带前导空格，用 `awk '/pixel/{print $2}'` 取第二列即可。

也可以直接用技能自带的门（一次判四类）：

```bash
python3 scripts/verify_shots.py --root "$SHOTS/$L" --pattern "*.png" \
  --expect-size "$PX" --expect-count "$FRAMES" --since "$RUN_STARTED_AT"
```

**判据**：无删除动作、`verify_shots` 全绿。

### B13 记下本区缺第几格，只补那一格

```bash
for n in $(seq 1 "$FRAMES"); do
  i=$(printf '%02d' "$n")                       # 必须自己补零，见下
  find "$SHOTS/$L" -name "*-${i}-*.png" | grep -q . || echo "缺第 ${i} 格"
done
```

> ⛔ **`seq -w 1 "$FRAMES"` 在 macOS 上不补零**。BSD 版 `seq` 不认 `-w`，输出是
> `1 2 3`，配 `*-1-*` 匹配不到 `*-01-*` —— 结果是六格全判缺格。补零只能用 `printf '%02d'`。
> ⛔ 同理 `sed 's/.*-//'` 是贪婪匹配，`01-on-this-day.png` 会变成 `day`。别用它取 slug。
> 用 `find -name` 而不是 `ls *.png` 匹配：无匹配时 `ls` 会往 stderr 写一行并返回非零，
> 在 zsh 下还会直接报 `no matches found`，把真正的结果淹没掉。

缺哪格就单独跑那一条用例，**不要重跑整个语言区**。

### B14 本区门：四判据全过才进下一区

| 判据 | 怎么查 | 不合格意味着 |
|---|---|---|
| 张数 | 目录下 png 个数 == `$FRAMES`（`verify_shots` 直接数） | 某个分支没进 |
| 尺寸 | 全 == `$PX` | 抓错设备 / 外屏 |
| mtime | 全晚于 `$RUN_STARTED_AT` | 拍到了上一轮残留 |
| 跨区互异 | 同格在不同区的 md5 各不同 | 语言没生效，或拷了别的区的图 |

```bash
python3 scripts/verify_shots.py --root "$SHOTS" --pattern "*.png" \
  --locales "$LOCALES" --expect-size "$PX" --expect-count "$FRAMES" --since "$RUN_STARTED_AT"
```

**不过就停在这一区。** 九区跑完再统一查，等于把一区的失败成本乘了九倍。

---

## C 九区收尾

### C1 逐格核对内容判据，不只是尺寸

尺寸对不等于内容对。每格"应该看到什么"写在 `listing.json` 的 `slides[].expect` 里
（项目自己填，例如"照片铺满整宽、下半屏是文字卡"、"首页有照片与年份分组"），逐格核对。

**判据**：每格都符合自己的 `expect`。
**一律不许出现**：付费墙、加载中、空态、调试悬浮球、系统权限弹窗。

> 内容是审美与产品判断，机器判不了。尺寸、张数、md5 机器判；构图和文案交给人看。
> 但"看哪几项"必须提前写进 `expect`，否则每次看的标准都不一样。

### C2 汇总缺口，一区一行

```
zh-Hans   6/6
de        5/6   缺 06-photo-detail（B9 判定超时）
...
```

缺口必须写成"缺第几格 + 原因"，写"跑完了"不算。

### C3 状态栏固定，废弃帧归档不删

```bash
xcrun simctl status_bar "$UDID" override --time "9:41" --batteryState charged --batteryLevel 100
```

废弃帧移到 `screenshots/_obsolete/`，不要删 —— 下一轮比对"是不是又拍成上次那样"要靠它。

---

## D 缺格处置表

| 现象 | 先查 | 不要做 |
|---|---|---|
| 整区同一种语言 | B3 两个文件是否写对并读回 | 不要改 App 的本地化资源 |
| 某几格断言失败、其余通过 | 锚点是否用了本地化文案（`multilocale-batch.md` §2） | 不要换另一种语言的文案去匹配 |
| 图与上一轮逐像素相同 | A2 二进制是否真的更新 | 不要以为是"修复无效"就换方向 |
| 拍到外屏尺寸 | B6 姿态、B7 探针图 | 不要拿屏宽当折叠判据 |
| 最后一格永不结束 | 是否单独一条用例（B8） | 不要加长 timeout，它不会结束 |
| 张数对但内容是别区的 | B5 缓存是否清零 | 不要把缓存目录当结果目录 |
| 首屏是空的 | A1 日期是否"落在当天"、A3 是否冷启过 | 不要重跑 `prepare`（会让 localIdentifier 失效） |

---

## E 硬约束

- **不许跳步**。每一步的判据是"停下来的理由"，不是"参考"。
- **不许把"跳过的步"写成"通过"**。跳了就在 C2 里记成未验证。
- **不许在跑批途中改脚本**。正在跑的任务读的是启动那一刻的脚本，中途编辑会得到
  `syntax error`，而产物已被拷走一半，比"跑失败"更难收拾。
- **不许 `for l in …; do shoot $l; done`**。每区一门，失败即停。
- **不许拿缓存目录当结果目录**，也不许把九个区的图拷进同一个目录。
- **不许按界面观感点坐标**。点之前先在源码里找到那个控件的 identifier，找不到就不写坐标。

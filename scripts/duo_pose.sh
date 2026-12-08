#!/usr/bin/env bash
# 把折叠设备摆成「内屏 + 竖屏」并**验证真的摆成了**（非折叠档案直接跳过）。
#
# 为什么需要它：
#   折叠屏模拟器**每次开机都回到外屏折叠态**。抓内屏截图的土办法是"抓图前人工在
#   Device Hub 里展开一次"—— 忘了就抓出外屏尺寸，靠收货门的像素判据兜底，代价是整轮白跑。
#
#   `simctl` / `devicectl` 都没有 hinge 命令，`XCUIDevice.shared.orientation` 在折叠设备上
#   报成功但不生效（实测）。真正能改姿态的是 duoctl：它通过 `simctl spawn` 在模拟器内起
#   一个小 helper，发设备厂商自定义 HID 事件（usage page 0xFF61 / usage 0x5B，
#   hinge-slider-control 与 orientation-picker-control），由 locationd 折算成铰链角度与方向。
#   这正是 Device Hub 铰链滑杆走的那条路。
#
#   ⛔ 转完必须等画面转过去再判定：`rotate` 返回时只是事件发出去了，界面还在转。
#   立刻读状态会读到过渡中的画面（实测：duoctl state 已报 portrait，抓出来的图仍是上一姿态）。
#
#   ⛔ 目标姿态是「内屏 + 竖置」。展开之后**先读方向再决定要不要转**：
#       已是竖置 → 一次都不转，直接进探针
#       是横置   → 只转一次
#   连转的后果不只是多花几秒：第二次 rotate 会把刚转好的画面再转回去，而 duoctl
#   每次调用都返回成功，现场看起来像是"姿态怎么都摆不上"。
#
# 用法
#   bash scripts/duo_pose.sh                    # 默认档案
#   bash scripts/duo_pose.sh iphone-duo         # 显式档案
#   bash scripts/duo_pose.sh iphone-duo --profiles fastlane/device-profiles.json
#   POSE_SETTLE=6 bash scripts/duo_pose.sh iphone-duo
#
# 退出码
#   0 已是内屏竖屏（或该档案不是折叠设备，无需摆姿态）
#   1 三次 open 仍未进内屏；或方向转过一次仍不竖；或出图不是内屏竖置（横置/像素不符）
#   2 缺 duoctl / 缺 UDID 文件 / 缺档案

set -uo pipefail

PROFILE=""
PROFILES_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profiles)   PROFILES_ARGS=(--profiles "${2:?}"); shift 2 ;;
    --profiles=*) PROFILES_ARGS=(--profiles "${1#*=}"); shift ;;
    -h|--help)    sed -n '2,28p' "$0"; exit 0 ;;
    -*)           echo "未知参数: $1" >&2; exit 2 ;;
    *)            PROFILE="$1"; shift ;;
  esac
done

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ⛔ 必须先把取值和 eval 拆成两步：`eval "$(...)"` 会把命令替换的退出码丢掉，
# 档案名写错时 python 已经 exit 2，脚本却继续往下跑（静默用了空变量）。
# 数组展开写成 ${arr[@]+...}：macOS 自带 bash 3.2 在 set -u 下展开空数组会直接报错。
if ! EXPORTS="$(bash "$SELF_DIR/device_profile.sh" ${PROFILES_ARGS[@]+"${PROFILES_ARGS[@]}"} --export "${PROFILE:-}")"; then
  exit 2
fi
eval "$EXPORTS"

# 非折叠设备没有姿态可摆：静默通过，调用方无需分支。
if [[ "${DEV_FOLDABLE:-0}" != "1" ]]; then
  exit 0
fi

UDID_FILE="${DEV_UDID_FILE:-}"
[[ -n "$UDID_FILE" && -f "$UDID_FILE" ]] || { echo "✗ 缺 UDID 文件: ${UDID_FILE:-未配置 udidFile}" >&2; exit 2; }
export DUOCTL_UDID="$(cat "$UDID_FILE")"

# ── 单入口：同一台设备同一时刻只允许一个姿态进程 ─────────────────────
# 多个入口（init / guard / 手动 / 合同命令）即使都被调用，也只有拿到锁的那个会发 rotate；
# 后来者拿到锁后会重新检查目标姿态，已达标就不转。
POSE_LOCK="${TMPDIR:-/tmp}/duo-pose-${DUOCTL_UDID}.lock"
POSE_TS="${TMPDIR:-/tmp}/duo-pose-${DUOCTL_UDID}.last-rotate"
LOCK_WAIT="${POSE_LOCK_WAIT:-60}"
_pose_has_lock=0
release_pose_lock() {
  if [[ "$_pose_has_lock" == "1" ]]; then rm -rf "$POSE_LOCK"; _pose_has_lock=0; fi
}
acquire_pose_lock() {
  local waited=0 pid
  while ! mkdir "$POSE_LOCK" 2>/dev/null; do
    if [[ -f "$POSE_LOCK/pid" ]]; then
      pid="$(cat "$POSE_LOCK/pid" 2>/dev/null || true)"
      if [[ -n "$pid" ]] && ! kill -0 "$pid" 2>/dev/null; then
        rm -rf "$POSE_LOCK"; continue
      fi
    fi
    if (( waited >= LOCK_WAIT )); then
      echo "✗ 另一个姿态进程仍持有锁（${POSE_LOCK}）；本次不重复转屏" >&2
      return 1
    fi
    sleep 1; waited=$((waited + 1))
  done
  echo $$ > "$POSE_LOCK/pid"
  _pose_has_lock=1
  trap 'release_pose_lock' EXIT
  return 0
}

# 姿态是独占操作：拿不到锁就说明另一个入口正在摆，不要重复发 rotate。
acquire_pose_lock || exit 1

# 展开/启动的固定等待；转屏不用固定 sleep，改为「轮询到姿态稳定」。
SETTLE="${POSE_SETTLE:-4}"
POLL="${POSE_POLL:-0.5}"
ROTATE_TIMEOUT="${POSE_ROTATE_TIMEOUT:-12}"
MAX_ROTATE="${POSE_MAX_ROTATE:-1}"   # 默认只转一次；失败就停，不自动重试
ROTATE_MIN_INTERVAL="${POSE_ROTATE_MIN_INTERVAL:-10}"  # 两次 rotate 之间至少 10s

if ! command -v duoctl >/dev/null 2>&1; then
  echo "✗ 缺 duoctl（折叠姿态唯一可脚本化的出口）" >&2
  echo "  brew install skarol/tap/duoctl" >&2
  echo "  不装就只能人工在 Device Hub 展开，且每次开机都要重来。" >&2
  exit 2
fi

# duoctl state 的 JSON 很小，直接用字段名判，不引入 jq / python 依赖。
pose_field() {
  duoctl state 2>/dev/null | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\{0,1\}\([^\",]*\)\"\{0,1\}.*/\1/p" | head -1
}

# 截图像素：判断「画面真的转过去了」，而不只是 state 先变了。
shot_px() {
  local out="${TMPDIR:-/tmp}/duo-wait-$$.png" px
  duoctl screenshot "$out" >/dev/null 2>&1 || { rm -f "$out"; return 1; }
  px="$(sips -g pixelWidth -g pixelHeight "$out" 2>/dev/null \
         | awk '/pixelWidth/{w=$2}/pixelHeight/{h=$2}END{print w"x"h}')"
  rm -f "$out"
  [[ "$px" =~ ^[0-9]+x[0-9]+$ ]] && echo "$px"
}

# 发送 rotate 后，**等姿态真的转到位**再判定/发下一次：
#   - orientation 必须已经离开旧值；
#   - 像素方向必须与 orientation 一致（portrait 则宽<高）；
#   - 连续两次读数一致才算稳定（避免过渡帧）。
# 超时没稳定就返回 1，调用方**不得**再发 rotate。
wait_rotate_settled() {
  local old="$1" i=0 max cur px w h prev="" stable=0
  max="$(awk -v t="$ROTATE_TIMEOUT" -v p="$POLL" 'BEGIN{printf "%d", t/p + 1}')"
  echo "  · 等待转屏稳定（旧值 ${old:-?}，最多 ${ROTATE_TIMEOUT}s）" >&2
  while (( i < max )); do
    sleep "$POLL"
    cur="$(pose_field orientation)"
    px="$(shot_px || true)"
    if [[ -n "$cur" && "$cur" != "$old" && -n "$px" ]]; then
      w="${px%%x*}"; h="${px##*x}"
      local ok=0
      if [[ "$cur" == *portrait* ]]; then
        [[ "$w" =~ ^[0-9]+$ && "$h" =~ ^[0-9]+$ ]] && (( w < h )) && ok=1
      else
        [[ "$w" =~ ^[0-9]+$ && "$h" =~ ^[0-9]+$ ]] && (( w > h )) && ok=1
      fi
      if (( ok )); then
        if [[ "$cur" == "$prev" ]]; then stable=$((stable + 1)); else prev="$cur"; stable=1; fi
        if (( stable >= 2 )); then echo "$cur"; return 0; fi
      fi
    fi
    i=$((i + 1))
  done
  return 1
}

verify() {
  local screen orientation
  screen="$(pose_field activeScreen)"
  orientation="$(pose_field orientation)"
  if [[ "$screen" == "inner" && "$orientation" == "portrait" ]]; then
    return 0
  fi
  echo "  ✗ 姿态未到位：activeScreen=${screen:-?} orientation=${orientation:-?}" >&2
  return 1
}

# ---------------------------------------------------------------- 1. 展开内屏
# 只做 open，**不做 rotate**。展开与旋转是两件事，混在一个循环里必然出现
# 「本来就竖着，又被转了一次」的连转。
# 已经在内屏就不 open：多一次 open 就多一次展开转场，白等 SETTLE。
ensure_inner() {
  local i
  for i in 1 2 3; do
    [[ "$(pose_field activeScreen)" == "inner" ]] && return 0
    duoctl open >/dev/null 2>&1
    sleep "$SETTLE"
  done
  [[ "$(pose_field activeScreen)" == "inner" ]]
}

if ! ensure_inner; then
  echo "✗ [${DEV_PROFILE:-?}] 三次 open 仍未进内屏，抓图会得到外屏尺寸。" >&2
  echo "  duoctl state 现状：" >&2
  duoctl state >&2
  exit 1
fi

# ---------------------------------------------------------------- 2. 方向
# 内屏只有两个 UI 姿态：竖屏 rot0 与横屏（内屏常报 rot270/landscape-flipped）。
# Device Hub 手动旋转也只有这两站，没有中间态。因此非竖置时只做**一次**绝对方向设置，
# 不遍历、不连转。物理方向与内屏 UI 差 90°：竖屏 = devicectl 的 landscapeLeft（实测）。
TARGET_GUEST_ORIENTATION="${DEV_INNER_PORTRAIT_GUEST_ORIENTATION:-}"
ROTATED=0

guest_helper_path() {
  local h
  h="$(ls -t "${XDG_CACHE_HOME:-$HOME/.cache}"/duoctl/duoctl-helper-* 2>/dev/null | head -1)"
  [[ -n "$h" && -x "$h" ]] && echo "$h"
}

set_inner_portrait_orientation() {
  local target="$1" now last wait helper
  if [[ -z "$target" ]]; then
    echo "✗ 档案缺 innerPortraitGuestOrientation（内屏竖屏对应的 guest helper 方向）" >&2
    return 1
  fi
  helper="$(guest_helper_path)" || {
    echo "✗ 找不到 duoctl guest helper（~/.cache/duoctl/duoctl-helper-*）" >&2
    echo "  先跑一次 duoctl open（会触发 helper 构建）再重试。" >&2
    return 1
  }
  now="$(date +%s)"
  last="$(cat "$POSE_TS" 2>/dev/null || echo 0)"
  wait=$(( ROTATE_MIN_INTERVAL - (now - last) ))
  if (( wait > 0 )); then
    echo "  · 距上次方向操作不足 ${ROTATE_MIN_INTERVAL}s，等待 ${wait}s" >&2
    sleep "$wait"
  fi
  echo ">> 用 guest helper 发送单次 orientation=${target}（Device Hub 同源；不调用 duoctl rotate）"
  if ! xcrun simctl spawn "$DUOCTL_UDID" "$helper" orientation "$target" >/dev/null 2>&1; then
    echo "✗ guest helper 方向事件失败（${target}）" >&2
    return 1
  fi
  date +%s > "$POSE_TS"
  echo "  · 已发出，等待 ${ROTATE_MIN_INTERVAL}s 后读回姿态" >&2
  sleep "$ROTATE_MIN_INTERVAL"
  return 0
}

ORIENT="$(pose_field orientation)"
if [[ "$ORIENT" == "portrait" ]]; then
  echo ">> 内屏已是竖置，不操作方向"
else
  echo ">> 内屏当前 ${ORIENT:-未知}（横屏），只做一次方向设置"
  if ! set_inner_portrait_orientation "$TARGET_GUEST_ORIENTATION"; then
    exit 1
  fi
  ROTATED=1
  if ! NEW_ORIENT="$(wait_rotate_settled "$ORIENT")"; then
    echo "✗ [${DEV_PROFILE:-?}] 方向设置已发出，但 ${ROTATE_TIMEOUT}s 内姿态未稳定。" >&2
    echo "  不再发下一次；停止并人工检查。" >&2
    duoctl state >&2
    exit 1
  fi
  echo "  ✓ 姿态已稳定：${NEW_ORIENT}"
fi

if ! verify; then
  echo "✗ [${DEV_PROFILE:-?}] 姿态未到位，抓图会得到错误尺寸。" >&2
  if (( ROTATED )); then
    echo "  已转 ${ROTATED}/${MAX_ROTATE} 次仍未竖置：停止，不自动重试；先人工检查/重置设备。" >&2
    echo "  不要已在竖置时继续转（第二下会把画面转回去）。" >&2
  else
    echo "  本来就是竖置却校验不过，说明不是方向问题（多半还在展开转场里）。" >&2
    echo "  处置：shutdown 该设备后重跑本脚本。" >&2
  fi
  echo "  duoctl state 现状：" >&2
  duoctl state >&2
  exit 1
fi

# 像素预检：姿态对了不等于分辨率对了（横屏也满足「内屏」）。
# 用一次真抓图 + sips 比 DEV_PIXELS 允许集，避免「摆了两分钟才发现抓的是横屏」。
probe="${TMPDIR:-/tmp}/duo-pose-probe-$$.png"
duoctl screenshot "$probe" >/dev/null 2>&1
dims=$(sips -g pixelWidth -g pixelHeight "$probe" 2>/dev/null \
         | awk '/pixelWidth/{w=$2}/pixelHeight/{h=$2}END{print w"x"h}')
rm -f "$probe"

if [[ ! "$dims" =~ ^[0-9]+x[0-9]+$ ]]; then
  echo "✗ [${DEV_PROFILE:-?}] 探针图读不到尺寸（${dims:-空}），不能确认姿态" >&2
  exit 1
fi

# ⛔ 竖置是硬规则，不靠白名单兜底：宽 ≥ 高就是横置。即便有人把横屏尺寸写进
# DEV_PIXELS，这一条也不放行 —— 躺倒的截图上了商店页不会报错，只会很难看。
# 2007×2853 是 Duo 内屏竖置，2853×2007 是横置，两者像素总数一样。
probe_w="${dims%x*}"
probe_h="${dims#*x}"
if (( probe_w >= probe_h )); then
  echo "✗ [${DEV_PROFILE:-?}] 出图 ${dims} 是横置，本流水线只出内屏竖置。" >&2
  echo "  处置：shutdown 后重跑，别在横置上继续转 —— 连转会把画面转回去。" >&2
  exit 1
fi

hit=0
for allowed in ${DEV_PIXELS:-}; do
  [[ "$dims" == "$allowed" ]] && hit=1 && break
done

if (( hit == 0 )); then
  echo "✗ [${DEV_PROFILE:-?}] 姿态已是内屏竖置，但出图 ${dims:-未知} ∉ {${DEV_PIXELS:-空}}" >&2
  exit 1
fi

echo "✓ [${DEV_PROFILE:-?}] 内屏竖屏已就位（${dims}）"
exit 0

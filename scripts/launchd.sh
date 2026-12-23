#!/bin/bash
# collector を LaunchAgent で常駐させ、カタログの差分更新を週1回、来期の情報が出る月はその更新も走らせる。plist は実行時にこの場所から作る（リポジトリに自分のパスを残さない）
set -euo pipefail

usage() {
  cat <<'EOF'
scripts/launchd.sh install       collector の常駐・週1の差分更新・来期の更新を登録して起動（入れ直しにも使う）
scripts/launchd.sh restart       backend を変えた後に読み込み直す
scripts/launchd.sh status        動いているか・自動の更新の最後の呼び出し
scripts/launchd.sh logs [n]      collector のログの末尾
scripts/launchd.sh weekly-run    週1の差分更新を今すぐ1回走らせる
scripts/launchd.sh upcoming-run  来期の更新を今すぐ1回走らせる
scripts/launchd.sh uninstall     全部止めて plist を消す

install の時に付けた次の環境変数を collector に渡す（入れ直す時も同じものを付ける。付けなければ渡さない）:
  TRIPTYCH_HOST        待ち受けるアドレス（既定 127.0.0.1）。127.0.0.1 の外で待たせる時は TRIPTYCH_TOKEN が要る
  TRIPTYCH_PORT        ポート（既定 18000）
  TRIPTYCH_TOKEN       Bearer トークン（週1と来期の更新もこれを付けて呼ぶ）
  TRIPTYCH_CATALOG_DB  カタログの SQLite ファイル
  TRIPTYCH_ANILIST / TRIPTYCH_SYOBOI  0 でその部品を切る（部品を自分で足した時だけ意味がある）
EOF
}

LABEL="dev.torifo.triptych"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/triptych"
LOG="$LOG_DIR/collector.log"
DOMAIN="gui/$(id -u)"
PORT="${TRIPTYCH_PORT:-18000}"
HOST="${TRIPTYCH_HOST:-127.0.0.1}"
PYTHON="$ROOT/.venv/bin/python"
# plist の EnvironmentVariables に写す変数（install した時のシェルに値がある分だけ）
PASS_VARS=(TRIPTYCH_TOKEN TRIPTYCH_CATALOG_DB TRIPTYCH_ANILIST TRIPTYCH_SYOBOI)

# 週1の更新と案内で呼ぶアドレス。すべてのアドレスで待つ時は 127.0.0.1 で届く
case "$HOST" in
  0.0.0.0 | ::) CALL_HOST="127.0.0.1" ;;
  *:*) CALL_HOST="[$HOST]" ;;
  *) CALL_HOST="$HOST" ;;
esac

# 週1の差分更新: 月曜 5:30（放送日の区切りの後）に設定画面と同じジョブ API を呼ぶ。眠っていた時は起きた時に1回走る
WEEKLY_LABEL="$LABEL.weekly"
WEEKLY_PLIST="$HOME/Library/LaunchAgents/$WEEKLY_LABEL.plist"
WEEKLY_LOG="$LOG_DIR/weekly.log"
WEEKLY_WEEKDAY=1
WEEKLY_HOUR=5
WEEKLY_MINUTE=30

# 来期の更新（build --upcoming: 来期・再来期のアニメを AniList から期で取り直し、公式サイトの PV と映画の前売り券を集める）。
# 各期が始まる前の2か月（冬=11・12月、春=2・3月、夏=5・6月、秋=8・9月）は発表が続くので、週1の間の木曜にも走らせる
UPCOMING_LABEL="$LABEL.upcoming"
UPCOMING_PLIST="$HOME/Library/LaunchAgents/$UPCOMING_LABEL.plist"
UPCOMING_LOG="$LOG_DIR/upcoming.log"
UPCOMING_MONTHS="2 3 5 6 8 9 11 12"
UPCOMING_WEEKDAY=4
UPCOMING_HOUR=5
UPCOMING_MINUTE=30
# 眠っていて週1と一緒に起きた時は週1（来期の分も含む）を先に通す。後から来た方はジョブ API が 409 で断る
UPCOMING_DELAY=180

# bash の置き換え（${v//…}）は版で & の意味が変わるので sed で
xml_escape() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

# PASS_VARS のうち値のあるものを <key>/<string> の組で出す
env_entries() {
  local name
  for name in "${PASS_VARS[@]}"; do
    if [[ -n "${!name:-}" ]]; then
      printf '    <key>%s</key>\n    <string>%s</string>\n' "$name" "$(xml_escape "${!name}")"
    fi
  done
}

write_plist() {
  if [[ ! -x "$PYTHON" ]]; then
    echo "見つかりません: ${PYTHON}（先に python3 -m venv .venv && .venv/bin/pip install -r requirements.txt）" >&2
    exit 1
  fi
  if [[ ! -f "$ROOT/dist/index.html" ]]; then
    echo "dist/ がありません。先に npm run build" >&2
    exit 1
  fi
  if [[ "$HOST" != "127.0.0.1" && "$HOST" != "localhost" && -z "${TRIPTYCH_TOKEN:-}" ]]; then
    echo "TRIPTYCH_HOST=$HOST で待たせる時は TRIPTYCH_TOKEN も付けてください（docs/phone.md）" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$PLIST")" "$LOG_DIR"
  local envs
  envs="$(env_entries)"
  # トークンが入るので自分だけが読める（前からあるファイルも中身を書く前に絞る）
  (umask 077 && : >"$PLIST") && chmod 600 "$PLIST"
  cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PYTHON</string>
    <string>-m</string>
    <string>uvicorn</string>
    <string>backend.app:app</string>
    <string>--app-dir</string>
    <string>$ROOT</string>
    <string>--host</string>
    <string>$(xml_escape "$HOST")</string>
    <string>--port</string>
    <string>$PORT</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$ROOT</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>$ROOT/.venv/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>PYTHONUNBUFFERED</key>
    <string>1</string>
$envs
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>10</integer>
  <key>StandardOutPath</key>
  <string>$LOG</string>
  <key>StandardErrorPath</key>
  <string>$LOG</string>
</dict>
</plist>
EOF
  plutil -lint "$PLIST" >/dev/null
}

# ジョブ API 経由なので、ロック・ログ（local/catalog-build-recent-*.log）・設定画面の表示は手動の更新と同じ。collector の起動待ちは curl の再試行で吸収する
# トークンは環境変数で渡し、ヘッダーは標準入力から curl に読ませる（コマンドラインに出さない）
write_weekly_plist() {
  mkdir -p "$(dirname "$WEEKLY_PLIST")" "$LOG_DIR"
  local token_env=""
  if [[ -n "${TRIPTYCH_TOKEN:-}" ]]; then
    token_env="  <key>EnvironmentVariables</key>
  <dict>
    <key>TRIPTYCH_TOKEN</key>
    <string>$(xml_escape "$TRIPTYCH_TOKEN")</string>
  </dict>"
  fi
  (umask 077 && : >"$WEEKLY_PLIST") && chmod 600 "$WEEKLY_PLIST"
  cat >"$WEEKLY_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$WEEKLY_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>date '+%Y-%m-%d %H:%M:%S weekly catalog update'; if [ -n "\$TRIPTYCH_TOKEN" ]; then printf 'Authorization: Bearer %s\n' "\$TRIPTYCH_TOKEN"; fi | /usr/bin/curl -sS --max-time 30 --retry 6 --retry-delay 10 --retry-connrefused -H @- -X POST -w ' -&gt; HTTP %{http_code}\n' http://$(xml_escape "$CALL_HOST"):$PORT/api/catalog/jobs/recent</string>
  </array>
$token_env
  <key>StartCalendarInterval</key>
  <dict>
    <key>Weekday</key>
    <integer>$WEEKLY_WEEKDAY</integer>
    <key>Hour</key>
    <integer>$WEEKLY_HOUR</integer>
    <key>Minute</key>
    <integer>$WEEKLY_MINUTE</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>$WEEKLY_LOG</string>
  <key>StandardErrorPath</key>
  <string>$WEEKLY_LOG</string>
</dict>
</plist>
EOF
  plutil -lint "$WEEKLY_PLIST" >/dev/null
}

upcoming_intervals() {
  local month
  for month in $UPCOMING_MONTHS; do
    printf '    <dict><key>Month</key><integer>%d</integer><key>Weekday</key><integer>%d</integer><key>Hour</key><integer>%d</integer><key>Minute</key><integer>%d</integer></dict>\n' \
      "$month" "$UPCOMING_WEEKDAY" "$UPCOMING_HOUR" "$UPCOMING_MINUTE"
  done
}

write_upcoming_plist() {
  mkdir -p "$(dirname "$UPCOMING_PLIST")" "$LOG_DIR"
  local token_env=""
  if [[ -n "${TRIPTYCH_TOKEN:-}" ]]; then
    token_env="  <key>EnvironmentVariables</key>
  <dict>
    <key>TRIPTYCH_TOKEN</key>
    <string>$(xml_escape "$TRIPTYCH_TOKEN")</string>
  </dict>"
  fi
  (umask 077 && : >"$UPCOMING_PLIST") && chmod 600 "$UPCOMING_PLIST"
  cat >"$UPCOMING_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$UPCOMING_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>sleep $UPCOMING_DELAY; date '+%Y-%m-%d %H:%M:%S upcoming seasons update'; if [ -n "\$TRIPTYCH_TOKEN" ]; then printf 'Authorization: Bearer %s\n' "\$TRIPTYCH_TOKEN"; fi | /usr/bin/curl -sS --max-time 30 --retry 6 --retry-delay 10 --retry-connrefused -H @- -X POST -w ' -&gt; HTTP %{http_code}\n' http://$(xml_escape "$CALL_HOST"):$PORT/api/catalog/jobs/upcoming</string>
  </array>
$token_env
  <key>StartCalendarInterval</key>
  <array>
$(upcoming_intervals)
  </array>
  <key>StandardOutPath</key>
  <string>$UPCOMING_LOG</string>
  <key>StandardErrorPath</key>
  <string>$UPCOMING_LOG</string>
</dict>
</plist>
EOF
  plutil -lint "$UPCOMING_PLIST" >/dev/null
}

is_loaded() {
  launchctl print "$DOMAIN/${1:-$LABEL}" >/dev/null 2>&1
}

# bootout は外し終わる前に戻るので、外れたのを待つ（すぐ bootstrap すると EIO で失敗し、止まったままになる）
unload() {
  local label="$1" i
  is_loaded "$label" || return 0
  launchctl bootout "$DOMAIN/$label" || true
  for i in $(seq 1 50); do
    is_loaded "$label" || return 0
    sleep 0.2
  done
}

load() {
  local label="$1" plist="$2" i
  unload "$label"
  for i in 1 2 3; do
    launchctl bootstrap "$DOMAIN" "$plist" 2>/dev/null && return 0
    sleep 1
  done
  launchctl bootstrap "$DOMAIN" "$plist"
}

case "${1:-}" in
  install)
    write_plist
    write_weekly_plist
    write_upcoming_plist
    load "$LABEL" "$PLIST"
    load "$WEEKLY_LABEL" "$WEEKLY_PLIST"
    load "$UPCOMING_LABEL" "$UPCOMING_PLIST"
    echo "起動しました: http://$CALL_HOST:$PORT （待ち受け: ${HOST}、ログ: ${LOG}）"
    printf '週1の差分更新: 毎週月曜 %d:%02d（ログ: %s、更新の中身は local/catalog-build-recent-*.log）\n' "$WEEKLY_HOUR" "$WEEKLY_MINUTE" "$WEEKLY_LOG"
    printf '来期の更新: %s 月の木曜 %d:%02d（ログ: %s、更新の中身は local/catalog-build-upcoming-*.log）\n' "$UPCOMING_MONTHS" "$UPCOMING_HOUR" "$UPCOMING_MINUTE" "$UPCOMING_LOG"
    ;;
  restart)
    launchctl kickstart -k "$DOMAIN/$LABEL"
    echo "読み込み直しました"
    ;;
  status)
    if is_loaded; then
      launchctl print "$DOMAIN/$LABEL" | grep -E $'^\t(state|pid|last exit code) =' || true
    else
      echo "collector は登録されていません（scripts/launchd.sh install）"
    fi
    if is_loaded "$WEEKLY_LABEL"; then
      printf '週1の差分更新: 毎週月曜 %d:%02d／最後の呼び出し: ' "$WEEKLY_HOUR" "$WEEKLY_MINUTE"
      if [[ -s "$WEEKLY_LOG" ]]; then tail -n 2 "$WEEKLY_LOG" | tr '\n' ' '; echo; else echo "まだ"; fi
    else
      echo "週1の差分更新は登録されていません（scripts/launchd.sh install）"
    fi
    if is_loaded "$UPCOMING_LABEL"; then
      printf '来期の更新: %s 月の木曜 %d:%02d／最後の呼び出し: ' "$UPCOMING_MONTHS" "$UPCOMING_HOUR" "$UPCOMING_MINUTE"
      if [[ -s "$UPCOMING_LOG" ]]; then tail -n 2 "$UPCOMING_LOG" | tr '\n' ' '; echo; else echo "まだ"; fi
    else
      echo "来期の更新は登録されていません（scripts/launchd.sh install）"
    fi
    ;;
  logs)
    tail -n "${2:-50}" "$LOG"
    ;;
  weekly-run)
    launchctl kickstart "$DOMAIN/$WEEKLY_LABEL"
    echo "差分更新を呼びました（進み具合は設定画面か local/catalog-build-recent-*.log）"
    ;;
  upcoming-run)
    launchctl kickstart "$DOMAIN/$UPCOMING_LABEL"
    echo "来期の更新を呼びました（${UPCOMING_DELAY} 秒待ってから始まります。進み具合は設定画面か local/catalog-build-upcoming-*.log）"
    ;;
  uninstall)
    for label in "$UPCOMING_LABEL" "$WEEKLY_LABEL" "$LABEL"; do
      if is_loaded "$label"; then launchctl bootout "$DOMAIN/$label" || true; fi
    done
    rm -f "$PLIST" "$WEEKLY_PLIST" "$UPCOMING_PLIST"
    echo "止めて plist を消しました"
    ;;
  *)
    usage
    exit 1
    ;;
esac

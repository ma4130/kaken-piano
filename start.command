#!/bin/bash
# ===== 床ピアノ：Mac で起動（USB の中継つき） =====
#  使いかた：このファイルをダブルクリック。終わるときは Cmd+Q。
cd "$(dirname "$0")" || exit 1
HERE="$(pwd)"

if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "$HOME/Applications/Google Chrome.app" ]; then
  echo "Google Chrome が見つかりませんでした。"
  read -r -p "Enter キーで閉じます"
  exit 1
fi

# ふだんの Chrome と分けた専用の設定フォルダ（位置合わせ・設定はここに残る）
# -W は、ピアノを閉じるまで待つ（閉じたら中継も終わる）
OPEN=(open -n -W -a "Google Chrome" --args
  --user-data-dir="$HERE/browser-data" --no-first-run --no-default-browser-check
  --kiosk --autoplay-policy=no-user-gesture-required --use-fake-ui-for-media-stream
  --disable-session-crashed-bubble --disable-features=Translate "$HERE/index.html")

if /usr/bin/xcode-select -p >/dev/null 2>&1 || command -v python3 | grep -qv '^/usr/bin/'; then
  python3 "$HERE/usb-relay.py" --run "${OPEN[@]}"
else
  echo "Python 3 がないので、USB の中継なしで始めます（Wi-Fi とカメラは使えます）。"
  "${OPEN[@]}"
fi

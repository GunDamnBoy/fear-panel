#!/bin/bash
# 安裝 Mac mini 的準時觸發：週二到週六 06:45。重複執行也安全。
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
DIR="$HOME/Library/Application Support/fear-panel-clock"
LABEL="com.kenny.fear-panel-clock"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$DIR" "$HOME/Library/LaunchAgents"
cp "$SRC/trigger.sh" "$DIR/trigger.sh"; chmod +x "$DIR/trigger.sh"
[ -d "$DIR/repo/.git" ] || git clone -q --depth 1 git@github.com:GunDamnBoy/fear-panel.git "$DIR/repo"
git -C "$DIR/repo" config user.name "fear-panel-clock"
git -C "$DIR/repo" config user.email "fear-panel-clock@users.noreply.github.com"
DAYS=""
for d in 2 3 4 5 6; do
  DAYS="$DAYS<dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>6</integer><key>Minute</key><integer>45</integer></dict>"
done
cat > "$PLIST" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$LABEL</string>
<key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIR/trigger.sh</string></array>
<key>StartCalendarInterval</key><array>$DAYS</array>
<key>StandardOutPath</key><string>$DIR/clock.log</string>
<key>StandardErrorPath</key><string>$DIR/clock.log</string>
</dict></plist>
P
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
sleep 1
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "已安裝，現在用排程的方式試觸發一次…"
: > "$DIR/clock.log"
launchctl kickstart "gui/$(id -u)/$LABEL"
for i in $(seq 1 30); do grep -q "已觸發\|失敗" "$DIR/clock.log" && break; sleep 2; done
cat "$DIR/clock.log"

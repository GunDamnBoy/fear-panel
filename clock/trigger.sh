#!/bin/bash
# 推送 trigger 檔，讓 GitHub 立刻開始更新。由 launchd 執行，用自己的一份 clone，不會動到 ~/fear-panel。
set -u
cd "$(dirname "$0")/repo" || exit 1
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=20"
for i in 1 2 3 4 5; do
  if git fetch -q --depth 1 origin main && git reset -q --hard FETCH_HEAD \
     && date "+%F %T" > trigger && git add trigger \
     && git commit -q -m "clock: $(date '+%F %H:%M')" && git push -q origin HEAD:main; then
    echo "$(date '+%F %T') 已觸發（第 $i 次）"; exit 0
  fi
  echo "$(date '+%F %T') 第 $i 次失敗，60 秒後重試"; sleep 60
done
echo "$(date '+%F %T') 五次都失敗，今天改由 GitHub 備援排程更新"; exit 1

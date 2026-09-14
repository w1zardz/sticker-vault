#!/usr/bin/env bash
# Выкладывает бота на FI3 Brachium и (пере)запускает в PM2.
set -euo pipefail
cd "$(dirname "$0")/.."
HOST=root@45.136.126.207
DEST=/opt/sticker-vault-bot
ssh "$HOST" "mkdir -p $DEST/src"
rsync -az bot/bot.mjs bot/.env docs/data.json "$HOST:$DEST/"
rsync -az --delete src/ "$HOST:$DEST/src/"
ssh "$HOST" "cd $DEST && (pm2 restart sticker-vault-bot --update-env || pm2 start bot.mjs --name sticker-vault-bot) && pm2 save >/dev/null"

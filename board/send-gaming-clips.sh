#!/bin/bash
# Sends the gaming screen's GIFs from this PC (data/gaming-clips/, never committed: they're other people's clips) to
# the board's ~/nestor/data/gaming-clips/, replacing what's there. Run it in Git Bash from anywhere:
#   board/send-gaming-clips.sh aden@<board address>
set -e
board="${1:?give the board, like aden@<board address>}"
cd "$(dirname "$0")/.."

# Nothing to send without the folder
if [ ! -d data/gaming-clips ]; then
  echo "Put the GIFs in data/gaming-clips/ first" >&2
  exit 1
fi
ssh "$board" 'rm -rf ~/nestor/data/gaming-clips && mkdir -p ~/nestor/data'
tar -cf - data/gaming-clips | ssh "$board" 'tar -xf - -C ~/nestor'
echo "Sent $(ls data/gaming-clips | wc -l) clips to $board"

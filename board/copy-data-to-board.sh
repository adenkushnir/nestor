#!/bin/bash
# Hands Nestor back to the board after the PC stood in for it: copies the PC's data/ (reminders, moods, pairings,
# sign-ins) onto the board, puts the board on main and starts it. Run in Git Bash on the PC, with Start Nestor closed:
# bash board/copy-data-to-board.sh [board address], e.g. bash board/copy-data-to-board.sh aden@192.168.1.35
set -e
board=${1:-aden@192.168.1.35}
pc_data="C:/Vibes/Datebook/nestor-live/data"
stamp=$(date +%Y%m%d-%H%M)

# The PC's Nestor must be stopped, or it could still be writing the files being copied
if curl -s -o /dev/null --max-time 3 http://localhost:8765/; then
    echo "STOP: Nestor is still running on this PC. Close the Start Nestor window first."
    exit 1
elif [ ! -d "$pc_data" ]; then
    echo "STOP: there's no $pc_data"
    exit 1
fi
echo "== stop Nestor on the board (it may ask for the board's password)"
ssh -t "$board" "sudo systemctl stop nestor"
echo "== keep the board's own data as ~/nestor/data.before-pc-$stamp"
ssh "$board" "mv ~/nestor/data ~/nestor/data.before-pc-$stamp && mkdir ~/nestor/data"
echo "== copy the PC's data (not its logs or the PC's shortcut backups)"
tar -C "$pc_data" --exclude=./logs --exclude=./board-return -cf - . | ssh "$board" "tar -C ~/nestor/data -xf -"
echo "== put the board on main and start it"
ssh -t "$board" "cd ~/nestor && git switch main && git pull --ff-only && sudo systemctl start nestor"
echo "Done. The board's old data is in ~/nestor/data.before-pc-$stamp."

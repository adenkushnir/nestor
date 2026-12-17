#!/bin/bash
# Get a copy of this board's system (made with copy-to-emmc.sh onto an SD card) ready for a second Tinker Board S with
# an HDMI screen: its own machine id (so the router gives it its own address), Nestor in trial mode without John or the
# lights until the switch-over (two full Nestors would both ring and answer; the wall's kiosk still starts it), and the
# wall's kiosk on in place of the 7-inch screen's overlay and touch poller. Safe to run again.
# Run as root: bash prepare-new-board.sh /dev/mmcblk0
set -e
card=$1
target=/mnt/new-board
wants=$target/etc/systemd/system/multi-user.target.wants
config=$target/home/aden/nestor/config.yaml

# Only a disk that's there, and never the one the system is running from
if [ ! -b "${card}p1" ]; then
    echo "STOP: there's no copy on ${card}p1 (lsblk lists the disks)"
    exit 1
elif findmnt -n -o SOURCE / | grep -q "^${card}p"; then
    echo "STOP: the system is running from $card"
    exit 1
fi
mkdir -p $target
mount "${card}p1" $target
echo "== machine id"
tr -d - < /proc/sys/kernel/random/uuid > $target/etc/machine-id
cat $target/etc/machine-id
echo "== Nestor off until the switch-over"
rm -f $wants/nestor.service
echo "== trial mode until the switch-over (the real settings stay in config.yaml.before-new-board)"

# Keep the real settings once (a second run mustn't save the trial ones over them)
if [ ! -f "$config.before-new-board" ]; then
    cp -p "$config" "$config.before-new-board"
fi
sed -i -e '/^trial:/d' -e '/^john:/d' -e '/^govee:/d' -e '$a\' "$config"
printf 'trial: true\njohn: false\ngovee: false\n' >> "$config"
grep -E "^(trial|john|govee):" "$config"
echo "== HDMI screen: no 7-inch overlay or touch poller, the wall's kiosk on"
sed -i 's/^user_overlays=.*/user_overlays=/' $target/boot/armbianEnv.txt
rm -f $wants/nestor-touch.service
ln -sf /etc/systemd/system/nestor-screen.service $wants/nestor-screen.service
grep -H "user_overlays" $target/boot/armbianEnv.txt
ls -la $wants | grep nestor
umount $target
echo "NEW-BOARD-READY"

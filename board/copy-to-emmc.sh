#!/bin/bash
# Copy the running Armbian system to another disk and make it bootable: from the SD card to the built-in eMMC (the
# default), or from the eMMC to an SD card (for a second board, see prepare-new-board.sh). Run as root:
# bash copy-to-emmc.sh [disk], e.g. bash copy-to-emmc.sh /dev/mmcblk0 for the card
set -e
emmc=${1:-/dev/mmcblk2}

# Only a disk that's there, and never the one the system is running from
if [ ! -b "$emmc" ]; then
    echo "STOP: there's no disk $emmc (lsblk lists them)"
    exit 1
elif findmnt -n -o SOURCE / | grep -q "^${emmc}p"; then
    echo "STOP: the system is running from $emmc"
    exit 1
fi
echo "== partition"
umount ${emmc}p* 2>/dev/null || true
wipefs -a -q ${emmc}
echo "8192,,83" | sfdisk -q ${emmc}
sleep 2
mkfs.ext4 -q -F -L armbi_emmc ${emmc}p1
new_uuid=$(blkid -s UUID -o value ${emmc}p1)
echo "new UUID: $new_uuid"
echo "== copy"
mkdir -p /mnt/emmc
mount ${emmc}p1 /mnt/emmc
rsync -aAXHx --info=stats1 --exclude=/mnt/emmc / /mnt/emmc/
mkdir -p /mnt/emmc/dev /mnt/emmc/proc /mnt/emmc/sys /mnt/emmc/run /mnt/emmc/tmp /mnt/emmc/var/log
echo "== settings"
old_uuid=$(findmnt -n -o UUID /)
sed -i "s/$old_uuid/$new_uuid/" /mnt/emmc/etc/fstab /mnt/emmc/boot/armbianEnv.txt
grep -H "$new_uuid" /mnt/emmc/etc/fstab /mnt/emmc/boot/armbianEnv.txt
echo "== bootloader"
dd if=/dev/zero of=${emmc} bs=32k count=63 seek=1 status=none
dd if=$(ls /usr/lib/linux-u-boot-*/u-boot-rockchip-with-spl.bin | head -1) of=${emmc} bs=32k seek=1 conv=notrunc status=none
sync
ls /mnt/emmc/boot/overlay-user/
df -h /mnt/emmc
umount /mnt/emmc
echo "EMMC-COPY-OK"

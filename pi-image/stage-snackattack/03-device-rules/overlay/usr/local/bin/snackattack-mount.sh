#!/bin/bash
DEVICE="/dev/$1"
MOUNT_DIR="/media/snackattack_usb"
mkdir -p "$MOUNT_DIR"
for FS in auto vfat exfat ntfs; do
    mount -t "$FS" "$DEVICE" "$MOUNT_DIR" 2>/dev/null && exit 0
done
exit 1

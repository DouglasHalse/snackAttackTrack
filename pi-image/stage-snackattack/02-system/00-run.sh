#!/bin/bash -e

CONFIG="${ROOTFS_DIR}/boot/firmware/config.txt"
CMDLINE="${ROOTFS_DIR}/boot/firmware/cmdline.txt"

[ -f "$CONFIG" ] || { echo "missing $CONFIG" >&2; exit 1; }
[ -f "$CMDLINE" ] || { echo "missing $CMDLINE" >&2; exit 1; }

insert_global() {
    local key="$1"
    local line="$2"
    if grep -Fqx "$line" "$CONFIG"; then
        return 0
    fi
    awk -v key="$key" -v line="$line" '
        BEGIN { inserted = 0 }
        {
            if (!inserted && $0 ~ /^\[/) {
                print line
                inserted = 1
            }
            if ($0 ~ ("^" key "=")) {
                next
            }
            print
        }
        END {
            if (!inserted) {
                print line
            }
        }
    ' "$CONFIG" > "${CONFIG}.tmp"
    mv "${CONFIG}.tmp" "$CONFIG"
}

insert_global "dtparam=spi" "dtparam=spi=on"
insert_global "display_auto_detect" "display_auto_detect=1"
insert_global "dtoverlay=vc4-kms-v3d" "dtoverlay=vc4-kms-v3d"
insert_global "max_framebuffers" "max_framebuffers=2"
insert_global "lcd_rotate" "lcd_rotate=2"
insert_global "disable_fw_kms_setup" "disable_fw_kms_setup=1"
insert_global "arm_64bit" "arm_64bit=1"
insert_global "disable_overscan" "disable_overscan=1"
insert_global "arm_boost" "arm_boost=1"
insert_global "gpu_mem" "gpu_mem=256"

if ! grep -Fq "fbcon=rotate:2" "$CMDLINE"; then
    sed -i '1s/$/ fbcon=rotate:2/' "$CMDLINE"
fi
if ! grep -Fq "cfg80211.ieee80211_regdom=" "$CMDLINE"; then
    sed -i '1s/$/ cfg80211.ieee80211_regdom=SE/' "$CMDLINE"
fi

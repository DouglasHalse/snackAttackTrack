#!/bin/bash -e

cp -a ./overlay/. "${ROOTFS_DIR}/"
chmod 0755 "${ROOTFS_DIR}/usr/local/bin/snackattack-mount.sh"
chmod 0644 "${ROOTFS_DIR}"/etc/polkit-1/rules.d/*snackattack*.rules
chmod 0644 "${ROOTFS_DIR}"/etc/udev/rules.d/*snackattack*.rules
install -d -m 0755 "${ROOTFS_DIR}/media/snackattack_usb"

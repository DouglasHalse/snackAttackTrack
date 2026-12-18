#!/bin/bash -e

cp -a ./overlay/. "${ROOTFS_DIR}/"
chmod 0755 "${ROOTFS_DIR}/etc" "${ROOTFS_DIR}/usr" "${ROOTFS_DIR}/usr/local" \
    "${ROOTFS_DIR}/usr/local/bin" \
    "${ROOTFS_DIR}/etc/polkit-1" "${ROOTFS_DIR}/etc/polkit-1/rules.d" \
    "${ROOTFS_DIR}/etc/udev" "${ROOTFS_DIR}/etc/udev/rules.d"
chmod 0755 "${ROOTFS_DIR}/usr/local/bin/snackattack-mount.sh"
chmod 0644 "${ROOTFS_DIR}"/etc/polkit-1/rules.d/*snackattack*.rules
chmod 0644 "${ROOTFS_DIR}"/etc/udev/rules.d/*snackattack*.rules
install -d -m 0755 "${ROOTFS_DIR}/media/snackattack_usb"

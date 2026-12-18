#!/bin/bash -e

DEST="${ROOTFS_DIR}/home/pi/snackAttackTrack"
rm -rf "${DEST}"
mkdir -p "${DEST}"
cp -a ./app/. "${DEST}/"
chmod +x "${DEST}/run.sh"
chmod -R a+rX,go-w "${DEST}"
chown -R 1000:1000 "${DEST}"

if [ -f ./source-meta.txt ]; then
    cp ./source-meta.txt "${ROOTFS_DIR}/etc/snackattack-image"
    chmod 0644 "${ROOTFS_DIR}/etc/snackattack-image"
fi

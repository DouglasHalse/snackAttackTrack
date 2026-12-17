#!/bin/bash -e

install -d -m 1730 -o root -g crontab /var/spool/cron/crontabs
cat > /var/spool/cron/crontabs/pi <<'CRON'
@reboot /home/pi/snackAttackTrack/run.sh
CRON
chown root:crontab /var/spool/cron/crontabs/pi
chmod 0600 /var/spool/cron/crontabs/pi

for group in spi i2c gpio video input render plugdev netdev; do
    if getent group "$group" >/dev/null; then
        usermod -aG "$group" pi
    fi
done

systemctl enable cron.service
systemctl enable udisks2.service
systemctl enable NetworkManager.service

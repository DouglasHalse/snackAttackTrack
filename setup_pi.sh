#!/bin/bash

# Update apt
sudo apt update

# Install dependencies for kivy
sudo apt -y install python3-setuptools git-core python3-dev libsdl2-dev libsdl2-image-dev libsdl2-mixer-dev libsdl2-ttf-dev pkg-config libgl1-mesa-dev libgles2-mesa-dev \
   libgstreamer1.0-dev \
   gstreamer1.0-plugins-{bad,base,good,ugly} \
   libmtdev-dev \
   xclip xsel libjpeg-dev python3-venv udisks2

# Let the pi user mount and unmount USB drives via udisksctl without an
# interactive desktop session (the app runs from cron on boot).
sudo tee /etc/polkit-1/rules.d/50-snackattack-usb.rules > /dev/null <<'EOF'
polkit.addRule(function(action, subject) {
    if (subject.user === "pi" &&
        action.id.lastIndexOf("org.freedesktop.udisks2.filesystem-", 0) === 0) {
        return polkit.Result.YES;
    }
});
EOF

# Let the kiosk manage Wi-Fi connections (NetworkManager) from the app.
sudo tee /etc/polkit-1/rules.d/50-snackattack-network.rules > /dev/null <<'EOF'
polkit.addRule(function(action, subject) {
    if (subject.user !== "pi") {
        return;
    }
    if (action.id === "org.freedesktop.NetworkManager.network-control" ||
        action.id === "org.freedesktop.NetworkManager.wifi.scan" ||
        action.id === "org.freedesktop.NetworkManager.enable-disable-wifi" ||
        action.id === "org.freedesktop.NetworkManager.enable-disable-network" ||
        action.id === "org.freedesktop.NetworkManager.settings.modify.system" ||
        action.id === "org.freedesktop.NetworkManager.settings.modify.own" ||
        action.id === "org.freedesktop.NetworkManager.settings.modify.hostname") {
        return polkit.Result.YES;
    }
});
EOF

# Let the kiosk change time/timezone and reboot/shutdown the device.
sudo tee /etc/polkit-1/rules.d/50-snackattack-system.rules > /dev/null <<'EOF'
polkit.addRule(function(action, subject) {
    if (subject.user !== "pi") {
        return;
    }
    if (action.id === "org.freedesktop.timedate1.set-time" ||
        action.id === "org.freedesktop.timedate1.set-timezone" ||
        action.id === "org.freedesktop.timedate1.set-ntp" ||
        action.id === "org.freedesktop.login1.power-off" ||
        action.id === "org.freedesktop.login1.power-off-multiple-sessions" ||
        action.id === "org.freedesktop.login1.reboot" ||
        action.id === "org.freedesktop.login1.reboot-multiple-sessions") {
        return polkit.Result.YES;
    }
});
EOF

# Keep the DSI backlight writable by the pi (video group) from the app.
sudo tee /etc/udev/rules.d/99-snackattack-backlight.rules > /dev/null <<'EOF'
SUBSYSTEM=="backlight", ACTION=="add", RUN+="/bin/chgrp video /sys/class/backlight/%k/brightness", RUN+="/bin/chmod 0664 /sys/class/backlight/%k/brightness"
EOF

# Check if venv already exists
if [ -d "./venv" ]
then
    # Remove old venv
    sudo rm -r ./venv
fi

# Install virtualenv
python3 -m pip install --upgrade pip setuptools virtualenv

# Create venv
python3 -m venv ./venv

# Activate venv
source ./venv/bin/activate

# Verify venv was activated
if [[ "$VIRTUAL_ENV" == "" ]]
then
    echo "Virtual environment not activated"
    exit 1
fi

# Install Pi requirements in venv (includes RFID reader module)
./venv/bin/python -m pip install -r requirements-raspberry-pi.txt

echo "Setup complete"
echo "To run the GUI, run the command: 'bash run.sh'"

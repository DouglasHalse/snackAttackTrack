#!/bin/bash -e

apt-get purge -y \
    build-essential \
    libfreetype-dev \
    libgl1-mesa-dev \
    libgles2-mesa-dev \
    libgstreamer1.0-dev \
    libjpeg-dev \
    libmtdev-dev \
    libpng-dev \
    libsdl2-dev \
    libsdl2-image-dev \
    libsdl2-mixer-dev \
    libsdl2-ttf-dev \
    pkg-config \
    python3-dev \
    zlib1g-dev
apt-get autoremove -y --purge
apt-get clean
rm -rf /var/lib/apt/lists/*
rm -rf /var/cache/apt/archives/*.deb /var/cache/apt/archives/partial/*
rm -rf /usr/share/doc/* /usr/share/man/* /usr/share/info/*
rm -rf /root/.cache /home/pi/.cache

# pip uninstall kivy_examples removes kivy/*.py (overlapping RECORD);
# delete the examples directly instead so Kivy stays importable.
rm -rf /home/pi/snackAttackTrack/venv/share/kivy-examples
rm -rf /home/pi/snackAttackTrack/venv/lib/python*/site-packages/kivy_examples-*.dist-info
rm -rf /home/pi/snackAttackTrack/venv/lib/python*/site-packages/Kivy_examples-*.dist-info
find /home /root /usr/lib /usr/local/lib -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true

#!/bin/bash -e

cd /home/pi/snackAttackTrack
python3 -m venv venv
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install --no-cache-dir -r requirements-raspberry-pi.txt
chown -R 1000:1000 /home/pi/snackAttackTrack

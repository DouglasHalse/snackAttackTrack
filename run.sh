#!/bin/bash

# Change to the script's directory (works from any path).
cd "$(dirname "$0")"

# Keep startup and crash output visible when launched by cron.
mkdir -p logs
exec >> logs/run.log 2>&1

# The guard restores an interrupted update and supervises a freshly updated
# app until it confirms a healthy startup.
if [[ -f ./update_guard.py ]]; then
    if [[ -x /usr/bin/python3 ]]; then
        exec /usr/bin/python3 ./update_guard.py --launch
    elif command -v python3 >/dev/null 2>&1; then
        exec python3 ./update_guard.py --launch
    fi
fi

if [[ ! -d ./venv ]]
then
    echo "Virtual environment not found"
    exit 1
fi

source ./venv/bin/activate

if [[ "$VIRTUAL_ENV" == "" ]]
then
    echo "Virtual environment not activated"
    exit 1
fi

# Display rotation, touch rotation and brightness come from device_settings.json.
python GuiApp/main.py -- --no-inspector --hide-cursor

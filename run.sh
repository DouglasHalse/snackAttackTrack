#!/bin/bash

# Change to the script's directory (works from any path).
cd "$(dirname "$0")"

# Keep startup and crash output visible when launched by cron.
mkdir -p logs
exec >> logs/run.log 2>&1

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

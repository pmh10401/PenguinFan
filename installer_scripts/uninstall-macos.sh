#!/usr/bin/env bash
set -euo pipefail

APP_NAME="FanController"
sudo rm -rf "/Applications/$APP_NAME.app"

if sudo launchctl list | grep -q com.m2max.fancontroller; then
  sudo launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.m2max.fancontroller.plist || true
fi
if [ -f "$HOME/Library/LaunchAgents/com.m2max.fancontroller.plist" ]; then
  rm -f "$HOME/Library/LaunchAgents/com.m2max.fancontroller.plist"
fi

echo "Removed $APP_NAME app bundle and user launch agent entry."

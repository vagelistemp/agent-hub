#!/bin/bash
# Sets up Agent Hub. Options: see ./install.sh --help
cd "$(dirname "$0")" || exit 1
[ "$(uname)" = Darwin ] || { echo "Agent Hub runs on macOS only for now."; exit 1; }
xcode-select -p >/dev/null 2>&1 || { echo "Apple's Command Line Tools are missing. Run:  xcode-select --install"; exit 1; }
exec /usr/bin/python3 -I manage.py install "$@"

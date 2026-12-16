#!/usr/bin/bash
set -eu
cd -- "$(dirname -- "$(readlink -f -- "$0")")"
exec /usr/bin/python3 -IB setup.py "$@"

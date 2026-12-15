#!/usr/bin/env bash
# Kept so the old command still works; start.sh does everything.
exec bash "$(dirname "$0")/start.sh" "$@"

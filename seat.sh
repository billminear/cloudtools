#!/bin/bash
# Runs cg from a fresh copy of this repo instead of the copy in ~/cloudtools.
# It ignores the git and Python settings of the shell it runs in, so an
# edited local copy or a changed setting cannot change what cg reports.
#
# Run it with the lab number or exam name cg takes:
#   /usr/bin/curl -qsSL https://raw.githubusercontent.com/billminear/cloudtools/main/seat.sh | /usr/bin/bash -s final
#
# The report still goes to ~/lab-reports/, as with cg.

REPO=https://github.com/billminear/cloudtools
COPY=/tmp/cloudtools-fresh

# Full paths, so an alias or a function of the same name is never used.
/usr/bin/rm -rf "$COPY"
/usr/bin/env -u GIT_CONFIG_PARAMETERS -u GIT_CONFIG_COUNT \
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  /usr/bin/git clone -q "$REPO" "$COPY" || exit 1

# CloudShell's Python 3.13, the one that has boto3. /usr/bin/python3 is a
# different Python without it (seen in CloudShell, 2026-12-16).
PYTHON=/usr/local/python3.13/bin/python3

# -E ignores PYTHON* settings. -s ignores packages installed for this user.
exec "$PYTHON" -E -s "$COPY/cloudgrader/cg.py" "$@"

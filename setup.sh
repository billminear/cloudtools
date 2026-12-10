#!/bin/bash
# Installs the cloudtools commands in CloudShell.
# Safe to run again: it adds nothing that is already there.

ALIAS_LINE="alias cg='python3 ~/cloudtools/cloudgrader/cg.py'"

if ! grep -qxF "$ALIAS_LINE" ~/.bashrc 2>/dev/null; then
  echo "$ALIAS_LINE" >> ~/.bashrc
fi

mkdir -p ~/lab-reports

echo "cloudtools is installed."

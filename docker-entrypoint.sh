#/bin/bash

if [ "$1" == "" ] ; then
  echo "SCRIPT FILE NAME MISSING!"
  exit 99
fi

echo "WORKING DIR: $(pwd)"

# alias python=".venv/bin/python"
# alias ll="ls -ahlF"
exec python "$@"

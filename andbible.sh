#!/bin/sh
# Launcher for the AndBible Flatpak: start the upstream jpackage image.
#
# The class path is passed in the environment instead of the launcher
# configuration; see relocate-classpath.sh for the reason.
IFS= read -r CLASSPATH < /app/andbible/lib/app/andbible.classpath || exit 1
export CLASSPATH
exec /app/andbible/bin/andbible "$@"

#!/bin/sh
# Move the application class path out of the jpackage launcher configuration.
#
# The launcher (bin/andbible) computes the JVM arguments in a child process
# and reads them back through a pipe with a single read().  The roughly 11 kB
# of data are mostly the class path.  When the kernel hands out small pipes
# (it falls back to 8 kB, or even 4 kB, once a user exceeds
# /proc/sys/fs/pipe-user-pages-soft, which happens on busy desktop sessions),
# that read() returns only part of the data and the launcher crashes with
# SIGSEGV before the JVM starts.
#
# Without app.classpath entries the launcher passes no -classpath argument
# and the JVM takes the class path from the CLASSPATH environment variable
# instead, which the wrapper script (andbible.sh) sets from the file written
# here.  The remaining data are well below 4 kB, so the write is atomic.
#
# Usage: relocate-classpath.sh APP_IMAGE_DIR INSTALLED_APP_IMAGE_DIR
set -eu

image=$1
installed=$2
cfg=$image/lib/app/andbible.cfg
out=$image/lib/app/andbible.classpath

grep '^app\.classpath=' "$cfg" | sed 's/^app\.classpath=//' > "$out.list"
test -s "$out.list" || { echo "no app.classpath entries in $cfg" >&2; exit 1; }

while IFS= read -r entry; do
    case $entry in
        '$APPDIR/'*) ;;
        *) echo "unexpected class path entry: $entry" >&2; exit 1 ;;
    esac
    jar=$image/lib/app/${entry#'$APPDIR/'}
    test -f "$jar" || { echo "class path entry does not exist: $jar" >&2; exit 1; }
done < "$out.list"

# The order of the entries matters, so keep it exactly as upstream has it.
sed "s|^\$APPDIR/|$installed/lib/app/|" "$out.list" | paste -sd: - > "$out"
rm "$out.list"
sed -i '/^app\.classpath=/d' "$cfg"

# Whatever is left has to fit into a single page with a wide margin.
test "$(wc -c < "$cfg")" -lt 2048 || { echo "$cfg is still too large" >&2; exit 1; }

#!/usr/bin/env bash
# Deploy a release tarball to /srv/app and switch the "current" link.
set -euo pipefail

RELEASE="${1:?usage: deploy.sh RELEASE}"
APP=/srv/app
LOG=/var/log/app-deploy.log

# Make sure there is room before unpacking (continued line below).
df -v "$APP" \
  | tail -n 1 >> "$LOG"

stage=$(mktemp -d)
tar -xzf "releases/$RELEASE.tar.gz" -C "$stage"

# Install the binary with a verbose trace of what happens.
sudo -E install --debug -m 0755 "$stage/app" "$APP/bin/app"

for f in "$stage"/conf/*.yml; do
    /usr/bin/install -m 0644 "$f" "$APP/conf/"
done

# Switch the symlink; keep the old one around.
ln -sfn "$APP/releases/$RELEASE" "$APP/current"
ln -d "$APP/releases/$RELEASE" "$APP/previous" || true

mv --no-copy "$stage/notes.txt" "$APP/notes.txt" 2>/dev/null || true

# Rotate the log in chunks, unbuffered, and record the file age.
split -u -l 10000 "$LOG" "$LOG.part."
echo "cache state: $(stat --cached=never -c %y "$LOG")"

ls -la --color=auto "$APP" | head -n5
timeout 30 sudo systemctl restart app

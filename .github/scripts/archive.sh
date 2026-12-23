#!/bin/bash
# Fetch the private archive, or save something in it. For .github/workflows/rebuild.yml only.
#   archive.sh get                    clone it to $ARCHIVE
#   archive.sh save "message" path..  commit the paths and push them, if they changed
# ARCHIVE_KEY is a deploy key for that one repository. It's in a file only while this script runs.
set -euo pipefail
: "${ARCHIVE:?}" "${ARCHIVE_KEY:?}"
keys=$(mktemp -d); trap 'rm -rf "$keys"' EXIT
(umask 077; printf '%s\n' "$ARCHIVE_KEY" > "$keys/key")
# GitHub's published host key, https://api.github.com/meta
echo "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" > "$keys/hosts"
export GIT_SSH_COMMAND="ssh -i $keys/key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$keys/hosts"

case "$1" in
  get)
    git clone -q --depth 1 git@github.com:prathviraj080/eu-sanctions-lag-archive.git "$ARCHIVE"
    git -C "$ARCHIVE" config user.name "github-actions[bot]"
    git -C "$ARCHIVE" config user.email "41898282+github-actions[bot]@users.noreply.github.com"
    ;;
  save)
    cd "$ARCHIVE"
    git add -A -- "${@:3}"
    git diff --cached --quiet || git commit -q -m "$2"
    git push -q || { git pull -q --rebase && git push -q; }
    ;;
  *) echo "unknown command"; exit 2 ;;
esac

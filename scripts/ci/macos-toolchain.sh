#!/bin/sh
# Scoped CI toolchain selection: the macOS 15 image defaults to old Xcode 16.4.
set -eu
case "${GITHUB_ACTIONS:-}:${RUNNER_OS:-}:${RUNNER_ENVIRONMENT:-}" in
  true:macOS:github-hosted) ;;
  *) echo "This toolchain selector is only for GitHub-hosted Mac CI" >&2; exit 1 ;;
esac
if [ -d /Applications/Xcode_26.3.app/Contents/Developer ]; then
  DEVELOPER_DIR=/Applications/Xcode_26.3.app/Contents/Developer
else
  DEVELOPER_DIR=$(xcode-select -p)
fi
export DEVELOPER_DIR
version=$(swift --version)
printf '%s\n' "$version"
numbers=$(printf '%s\n' "$version" | sed -n 's/.*Swift version \([0-9]*\)\.\([0-9]*\).*/\1 \2/p' | head -1)
[ -n "$numbers" ] || { echo "Cannot identify the Swift toolchain" >&2; exit 1; }
major=${numbers% *}
minor=${numbers#* }
if [ "$major" -lt 6 ] || { [ "$major" -eq 6 ] && [ "$minor" -lt 2 ]; }; then
  echo "Mac CI needs the newer preinstalled Swift 6.2+ test runtime" >&2
  exit 1
fi
printf 'DEVELOPER_DIR=%s\n' "$DEVELOPER_DIR" >> "$GITHUB_ENV"

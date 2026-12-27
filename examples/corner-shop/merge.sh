#!/bin/sh
# Merge a branch, but only if every database change on it passed its rehearsal.
set -e
branch=$1
changes=$(git diff --name-only --diff-filter=A "main...$branch" -- migrations)
git switch -q "$branch"
if [ -n "$changes" ]; then rehearsal check $changes; fi
git switch -q main
git merge -q --no-ff -m "Merge $branch" "$branch"
echo "Merged $branch"

#!/bin/sh
# Two tickets, two agents, from the ticket to merged and released code.
# Needs `rehearsal serve` running. Usage: examples/run-both.sh [folder]
set -e
here=$(cd "$(dirname "$0")" && pwd)
work=${1:-/tmp/corner-shop}
claude=${CLAUDE:-claude}
opencode=${OPENCODE:-opencode}

[ -e "$work" ] && { echo "$work is already there."; exit 1; }
cp -r "$here/corner-shop" "$work"
cd "$work"
git init -q -b main
git add -A
git commit -qm "The shop as it is"

finish() {
    git add -A
    git commit -qm "$2"
    git switch -q main
    sh merge.sh "$1"
    git show --name-only --format= "$1" -- migrations | while read -r file; do
        rehearsal release "$file"
    done
}

echo "== Claude Code: rename orders.total"
git switch -qc gross-total
"$claude" -p "Ticket: everyone keeps confusing orders.total with the net price. Rename it to gross_total, in the database and in orders.py." \
    --model sonnet --mcp-config .mcp.json --strict-mcp-config --setting-sources project \
    --allowedTools "mcp__rehearsal__brief,mcp__rehearsal__rehearse,Read,Edit,Write,Glob,Grep" < /dev/null
finish gross-total "Rename orders.total to gross_total"

echo
echo "If it left a note, read it on the review page and approve it. Then press Enter."
read -r _

echo "== OpenCode: rename customers.full_name"
git switch -qc display-name
"$opencode" run --standalone --auto -m opencode/big-pickle "Ticket: customers.full_name should be called display_name, because many people use a nickname. Change the database, and add a function to orders.py that returns a customer's display name." < /dev/null
finish display-name "Rename customers.full_name to display_name"

git log --graph --oneline | cat

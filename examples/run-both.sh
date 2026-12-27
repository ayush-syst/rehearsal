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

echo "== Claude Code: gift notes"
git switch -qc gift-note
"$claude" -p "Ticket: customers want to leave a gift note with an order. Store it, let place_order take it, and show it on the order page." \
    --model sonnet --mcp-config .mcp.json --strict-mcp-config --setting-sources project \
    --allowedTools "mcp__rehearsal__brief,mcp__rehearsal__rehearse,Read,Edit,Write,Glob,Grep" < /dev/null
finish gift-note "Gift notes on orders"

echo
echo "Now read the note on the review page and approve it. Press Enter when you have."
read -r _

echo "== OpenCode: delivery windows"
git switch -qc delivery-window
"$opencode" run --standalone --auto -m opencode/big-pickle "Ticket: the courier needs to know whether the customer picked morning, afternoon or evening. Store it, let place_order take it, and show it on the order page." < /dev/null
finish delivery-window "Delivery windows on orders"

git log --graph --oneline | cat

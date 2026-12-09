#!/usr/bin/env bash
# Harvest oral decks from every virtual-site venue/year. One sequential loop per host
# (so the per-host rate limit holds), hosts in parallel. Re-runnable: pages are cached,
# PDFs already ingested are skipped.
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"; mkdir -p logs
run() { local venue=$1; shift; for y in "$@"; do bin/otk harvest-virtual "$venue" "$y" > "logs/harvest-$venue-$y.log" 2>&1; done; }
run icml 2024 2025 2026 2023 &
run iclr 2024 2025 2026 2023 &
run neurips 2024 2025 2023 &
run cvpr 2024 2025 2026 2023 &
run iccv 2025 2023 &
run eccv 2024 &
wait

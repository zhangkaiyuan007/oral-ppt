#!/usr/bin/env bash
# SlidesLive pass over every talk that has a slideslive_id (slides for PDF-less talks, transcripts for all).
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"; mkdir -p logs
bin/otk harvest-slideslive "$@" >> logs/harvest-slideslive.log 2>&1

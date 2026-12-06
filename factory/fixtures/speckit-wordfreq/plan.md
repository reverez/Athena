# Implementation Plan: Word frequency report

## Summary

Add a pure `top_words(text, limit)` function to word_stats/core.py and a `top` subcommand to word_stats/cli.py,
with tests first.

## Technical Context

**Language/Version**: Python 3.11+
**Primary Dependencies**: standard library only
**Testing**: unittest
**Target Platform**: native Windows (also portable)
**Project Type**: cli
**Constraints**: offline; no network; no package installs

## Project Structure

- word_stats/core.py, word_stats/cli.py
- tests/test_top.py

## Acceptance Commands

- `python -B -m unittest discover -s tests -t . -v`
- `python -B scripts/check.py`

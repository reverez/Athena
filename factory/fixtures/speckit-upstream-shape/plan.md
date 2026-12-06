# Implementation Plan: Reading list import

**Branch**: `004-reading-list-import` | **Date**: 2026-12-06 | **Spec**: spec.md

## Summary

Add a csv-based importer module and an import command to the catalogue CLI.

## Technical Context

**Language/Version**: Python 3.12
**Primary Dependencies**: none (standard library csv)
**Storage**: JSON file
**Testing**: unittest
**Target Platform**: Windows 11
**Project Type**: cli
**Performance Goals**: 10k rows in < 5 s
**Constraints**: offline-capable
**Scale/Scope**: single user

## Constitution Check

Passes: standard library only, tests first.

## Project Structure

```text
catalogue/importer.py
catalogue/store.py
catalogue/cli.py
tests/test_importer.py
```

**Structure Decision**: single project.

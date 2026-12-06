---
description: "Task list for reading list import"
---

# Tasks: Reading list import

**Input**: Design documents from `/specs/004-reading-list-import/`

## Format: `[ID] [P?] [Story] Description`

- [ ] T900 [P] [US1] Example line inside the format section, must be ignored in src/example.py

## Phase 1: Setup (Shared Infrastructure)

- [x] T001 Create catalogue/ package skeleton
- [ ] T002 [P] Add sample CSV fixture in tests/data/sample.csv

---

## Phase 2: Foundational (Blocking Prerequisites)

- [ ] T003 Add a Book record and JSON load/save in catalogue/store.py

**Checkpoint**: Foundation ready

---

## Phase 3: User Story 1 - Import a CSV reading list (Priority: P1) 🎯 MVP

### Tests for User Story 1

- [ ] T004 [P] [US1] Importer tests for valid and invalid rows in tests/test_importer.py

### Implementation for User Story 1

- [ ] T005 [P] [US1] Parse and validate rows in catalogue/importer.py
- [ ] T006 [US1] Add the import command to catalogue/cli.py (depends on T005)

---

## Phase 4: User Story 2 - Skip duplicates (Priority: P2)

- [ ] T007 [US2] Case-insensitive duplicate check in catalogue/importer.py

---

## Phase 5: Polish & Cross-Cutting Concerns

- [ ] T008 [P] Document the import command in README.md

## Dependencies & Execution Order

- [ ] T999 Example in the dependencies section, must be ignored

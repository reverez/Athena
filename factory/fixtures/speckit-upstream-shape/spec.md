# Feature Specification: Reading list import

**Feature Branch**: `004-reading-list-import`
**Created**: 2026-12-06
**Status**: Draft

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Import a CSV reading list (Priority: P1)

A librarian imports a CSV of titles and authors into the local catalogue.

**Independent Test**: import the sample CSV into an empty catalogue and list it.

**Acceptance Scenarios**:

1. **Given** an empty catalogue, **When** a valid CSV with 3 rows is imported, **Then** the catalogue lists 3 books
2. **Given** a CSV row without an author, **When** it is imported, **Then** the row is rejected with its line number

### User Story 2 - Skip duplicates (Priority: P2)

Re-importing the same file must not create duplicates.

**Acceptance Scenarios**:

1. **Given** a catalogue with "Dune", **When** a CSV containing "Dune" is imported, **Then** the count is unchanged

### Edge Cases

- A file with only a header row imports nothing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST read UTF-8 CSV with the header `title,author`.
- **FR-002**: System MUST reject rows with an empty title or author, reporting the 1-based line number.
- **FR-003**: System MUST treat titles that differ only in case as duplicates.

### Key Entities

- **Book**: title, author.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Importing 10,000 rows completes in under 5 seconds on the lab laptop.

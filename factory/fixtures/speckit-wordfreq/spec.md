# Feature Specification: Word frequency report

## User Scenarios & Testing

### User Story 1 - Most frequent words (Priority: P1)

A writer wants to see which words they overuse in a draft.

**Acceptance Scenarios**:

1. **Given** a file containing "b a b", **When** the user runs `top FILE`, **Then** the output is `b 2` then `a 1`
2. **Given** standard input "x", **When** the user runs `top --json`, **Then** stdout is `[{"word": "x", "count": 1}]`

### Edge Cases

- Empty input prints nothing and exits 0.
- `--limit 0` is a usage error (exit 2).

## Requirements

### Functional Requirements

- **FR-001**: `top` MUST count words case-insensitively, where a word is a maximal run of letters, digits or apostrophes.
- **FR-002**: Output MUST be ordered by descending count, then alphabetically.
- **FR-003**: `--limit N` (default 10, N >= 1) MUST cap the number of lines.
- **FR-004**: An unreadable file MUST print `error: ...` to stderr and exit 1.

### Non-Functional Requirements

- **NFR-001**: Runs offline with the Python standard library only.

## Success Criteria

- **SC-001**: Every acceptance scenario and edge case above is covered by an independent unittest.

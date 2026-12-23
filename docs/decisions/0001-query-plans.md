# 0001: The model fills in a plan instead of writing SQL

- **Status:** accepted
- **Date:** 2026-12-23

## Context
Staff ask counting questions that search cannot answer. Different people may see
different rows.

## Decision
The model sends a small plan: dataset, measures, grouping, filters. Code checks every name
against a catalogue, adds the user's branch, and builds the SQL.

## Alternatives
| Option | Why not |
|---|---|
| Model writes SQL | Hard to prove that a query respects permissions |
| One tool per question | Many tools, and new questions need new code |

## Consequences
- Better: permissions are one line that is easy to test.
- Worse: questions outside the catalogue are refused, and it needs upkeep.
- Revisit if: many real questions cannot be expressed as a plan.

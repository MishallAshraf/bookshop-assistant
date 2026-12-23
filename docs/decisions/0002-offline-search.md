# 0002: Keep an offline vector search, though it does not help yet

- **Status:** accepted
- **Date:** 2026-12-23

## Context
The project should run with no account or download. Real embedding models need one or the
other.

## Decision
Use Latent Semantic Analysis computed with numpy, behind the `Ranker` interface, and
merge it with word search.

## Evidence
On 26 questions, merged search scored the same as word search alone, and its first correct
hit was slightly lower (MRR 0.76 against 0.78). See `python -m evals.run_search`.

## Consequences
- Better: works offline, and shows the full design.
- Worse: extra code that does not earn its place on results yet.
- Next: add a real embedding model as another `Ranker`. If merged search still does not
  win on reworded questions, remove the vector half.

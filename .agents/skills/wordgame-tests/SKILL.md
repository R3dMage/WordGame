---
name: wordgame-tests
description: Plan, write, revise, or review WordGame unit and integration tests using Python unittest. Apply during feature work and bug fixes that involve tests.
---

# WordGame tests

A reader should understand the setup, action, and expected result from the test alone.

## Decide what earns a test

- Identify the requirement or credible failure each test covers. Check what
  existing tests already demonstrate. Skip cases justified only by another
  possible input or a contrived implementation mistake.
- Use `tests/unit` for isolated behavior and `tests/integration` with temporary
  SQLite databases for persistence. Test WordGame's use of its dependencies.
  Avoid retesting their guarantees or repeating cases at every layer.
- Give each test one purpose. Several assertions can describe one result.
  When only the data varies, prefer `self.subTest(...)` with named inputs
  and fresh setup per case. Split cases when the action or the rule changes.

## Make the test easy to read

- Name the action and expected outcome in WordGame terms, such as
  `test_load_ready_game_returns_saved_play_state`. Explain unusual values
  and necessary extra steps locally. A reader should never need an issue number.
- Show Arrange, Act, and Assert in separate blocks. Use short labels where
  useful. With `assertRaises`, wrap only the call expected to fail.
- Use `setUp` for shared resources like an empty database. Show scenario
  choices like creating a ready game in the test itself.
- Let small helpers accept one or two named inputs the test can reuse as
  expected values. Keep the action visible. Derive expectations independently
  of the implementation.

## Review the result

Read each test from its name down. Would it fail for the stated reason?
Does each case justify its maintenance cost? In reviews, explain which
behavior a change protects. Flag conflicts between existing assertions and
agreed requirements before changing either.

For edits, follow the [local test and coverage instructions](../../../DEVELOPER-REFERENCE.md#test-and-coverage-reference).
Report failures and gaps against the 100% target. Never add production code
or weaken checks just to satisfy coverage.

See [two optional examples](references/examples.md) for helpers and grouped cases.

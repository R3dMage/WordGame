## Project management

The WordGame backlog is maintained in GitHub Projects.

- Board: https://github.com/users/R3dMage/projects/2
- Repository: R3dMage/WordGame

When Violet references a task such as E3.1, find its card on the board.
Use the linked WordGame issue as the source of truth for requirements
and acceptance criteria. Consult WORDGAME-DESIGN.md for broader context.

Discuss ideas in chat. For approved tasks, use the GitHub plugin to
create issues directly in `R3dMage/WordGame` with the task ID first in
the title and an acceptance checklist in the body. Do not create project
drafts. Check for an existing issue first and reuse it throughout the task.

- **Backlog** — Verify that the board automatically adds each new issue
  here. If it is missing, check the project workflows before retrying.
- **Ready** — Move the issue here when Violet selects it for upcoming work.
  Planning and read-only review can happen in Backlog or Ready.
- **In progress** — After Violet approves the scope, move the issue here
  when you start writing code, even if you write the tests first.
- **In review** — Move the issue here when the work is ready for review.
- **Done** — Once Violet accepts the work, close the issue and verify
  that the card is in Done.

Verify the issue link and status after each move.

For approved card moves in PowerShell, follow the argument order in
[the GitHub Projects rules](.codex/rules/github-projects.rules). Always
put the literal status option ID in single quotes, as in
`--single-select-option-id '61e4505c'` for Ready. This lets Codex match
the rule even when an ID starts with a digit and contains letters.

Follow the established collaborative planning and implementation
process before making changes.

## WordGame tests

Use the [wordgame-tests skill](.agents/skills/wordgame-tests/SKILL.md)
when planning, writing, changing, or reviewing WordGame unit or integration
tests. This includes tests written as part of feature work and bug fixes.
Keep reviews read-only unless Violet asks for edits.

### Test-driven development

Use test-driven development (TDD) for new behavior and bug fixes.

**During design**

- Propose each test by its actual method name. Explain in plain English
  what behavior it protects and why that matters to WordGame.
- Identify separately any tests that arise from implementation choices
  beyond the agreed requirements.
- Get Violet's approval of the proposed tests as part of the design
  discussion before writing tests or production code.

**During implementation**

1. **Red** — Write the approved tests first. Run them and verify that
   they fail for the intended reasons.
2. **Green** — Implement the agreed behavior and verify that the tests pass.
3. **Review** — Check the tests and production code for readability and
   maintainability. Refactor only if you identify a concrete improvement.
   Run the full suite and check coverage whether or not you refactor.

**Test scope**

- Each test must do exactly what its name describes. Keep unrelated
  assertions, additional scenarios, and speculative requirements out of it.
- If implementation reveals a need for another test, explain its proposed
  name and value to Violet and get her approval before writing it.
- Before presenting the work, check each test against its approved name
  and purpose.

## VPS releases

Pushing or merging to `main` leaves the VPS running its current version.
Only start a release when Violet explicitly requests one. Check for any
required database reset since the last deployment, then follow the
[manual release steps](DEVELOPER-REFERENCE.md#deployment) in GitHub
Actions under **Release** → **Run workflow** on `main`.

## Development database policy

All WordGame databases are disposable throughout development and beta
testing, including the database on the VPS.

- Maintain a single definition of the current database schema.
- Do not implement schema versioning, compatibility checks, migrations,
  backward compatibility, or historical schema fixtures.
- Create the schema on first startup. Reuse existing databases on ordinary
  restarts. Never automatically delete or replace a database on startup.
- When an agreed schema change requires a reset, local WordGame development
  databases may be discarded and recreated. Follow the
  [manual reset procedure](DEVELOPER-REFERENCE.md#resetting-a-development-database).
- Notify Violet before merging a schema change that requires a VPS reset.
  Coordinate the reset with her before the first release containing that
  change. Violet handles VPS database deletion manually.
- Revisit this policy before entering production with player data worth
  preserving.

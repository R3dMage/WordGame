## Project management

The WordGame backlog is maintained in GitHub Projects.

- Board: https://github.com/users/R3dMage/projects/2
- Repository: R3dMage/WordGame

When Violet references a task identifier such as E3.1,
look up the corresponding card on the board, including drafts.

Treat the card as the source of truth for the task's requirements
and acceptance criteria. Consult WORDGAME-DESIGN.md for broader
architectural context.

For approved card moves in PowerShell, follow the argument order in
[the GitHub Projects rules](.codex/rules/github-projects.rules). Always
put the literal status option ID in single quotes, as in
`--single-select-option-id '61e4505c'` for Ready. This lets Codex match
the rule even when an ID starts with a digit and contains letters.

Follow the established collaborative planning and implementation
process before making changes.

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
- Notify Violet of any required VPS reset before merging into `main`,
  which deploys automatically. Violet handles VPS database deletion manually.
- Revisit this policy before entering production with player data worth
  preserving.

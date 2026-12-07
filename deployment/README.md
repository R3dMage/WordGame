# Bind mount and deployment handoff

This branch prepares persistent storage independently of the game APIs. The
application still exposes only its existing health endpoint; it does not write
data yet. The release workflow automatically deploys `main`, so prepare the VPS
account and directory before merging this branch. These are requirements for
the server setup conversation, not changes already performed on the VPS.

This account-selection setup assumes the existing system Docker service uses
direct host IDs, without user-ID remapping. Confirm that in the VPS preparation;
if remapping is enabled, review storage access before deploying. This branch
does not change Docker daemon settings.

## Deployment account and directory ownership

GitHub Actions continues to connect as `debian`, using the existing `VPS_USER`
secret and SSH key. This branch keeps its existing Docker and administrative
access. The `wordgame` account is the application's runtime identity.

Prepare `/srv/wordgame` before merging. Its owner must be `debian`, with mode
`0755`, so deployment can upload `compose.yml` and `deploy.sh` and write `.env`.
The `data` subdirectory must be owned by `wordgame` and its primary group, with
mode `0700`. Set ownership on each directory separately: recursively assigning
`/srv/wordgame` to `debian` would also change the application's data ownership.

| Directory | Owner | Group | Mode |
| --- | --- | --- | --- |
| `/srv/wordgame` | `debian` | Existing group; deployment writes as the owner | `0755` |
| `/srv/wordgame/data` | `wordgame` | `wordgame` | `0700` |

The release workflow uploads and executes deployment files in `/srv/wordgame`.
It no longer uses the deployment account's `~/wordgame` directory. Keep the old
directory in place during the transition; this branch does not remove it.

## Service account and data directory

The deploy workflow places `compose.yml` in `/srv/wordgame`. Its bind mount maps
`/srv/wordgame/data` on the VPS to `/data` inside the application container.
The image reserves `/data/wordgame.sqlite3` through `WORDGAME_DATABASE` for
future database work; the current app does not consume this setting.

Create a dedicated service account named `wordgame` on the VPS, with its own
primary group. It needs no interactive login, sudo access, or Docker management
access. Make `/srv/wordgame/data` owned by that account and its primary group, with
owner read/write/traversal permissions. Mode `0700` is suitable for this private
directory. Use account names when setting ownership; do not choose or manually
coordinate numeric IDs.

The deployment script looks up `wordgame` using `id -u wordgame` and
`id -g wordgame` on every deployment. It writes the results, together with the
release version, into the deployment's `.env` file. Compose uses those generated
settings to run the application under that service account's identity. The
numbers are derived configuration, not values to hand-edit or copy to a new VPS.

The image still supplies `appuser` as its default for local development. Compose
overrides that default for VPS deployment; no matching account name or home
directory is needed inside the image. Gunicorn's optional management socket is
currently disabled in this extracted configuration. Whether to retain that
interface remains unresolved; see [OPEN-QUESTIONS.md](../OPEN-QUESTIONS.md).

The account and directory must be prepared before merging this branch, because
merges to `main` trigger automatic deployment. `deploy.sh` stops before pulling
or replacing the container if the account or directory is missing. The selected
account and its primary group must not be root. Running Compose directly also
requires the generated `.env` settings; normally use `deploy.sh` to refresh them.

The bind mount sets `create_host_path: false`, so deployment fails if its source
directory is missing. Mount the whole directory, not only the database file:
future SQLite storage may create journal files beside the database.

Keep the same directory across releases. Its ownership is controlled by the VPS
service account. The image prepares `/data` for local use without a mount, but a
bind mount uses the host directory's contents and permissions.

## Deployment verification

After preparing the account and directory, run `deploy.sh` with the intended
image version. Check `/api/health` and inspect the running container's configured
user and `/data` mount. Confirm that the selected account can write into the
host directory and that a test file survives replacing the container.

The health endpoint checks that the application responds. It does not prove
that the bind mount is writable or that files survive container replacement.
Game API and database persistence checks belong with the later storage work.

## Rebuilding the VPS

1. Recreate the server's Docker, Caddy, and deployment access using the server
   setup procedure maintained in the VPS conversation. Keep `VPS_USER` set to
   `debian` and restore that account's deployment SSH access.
2. Create the service account `wordgame` and its primary group on the new server.
   Allow Linux to assign their IDs normally; they need not match the old server.
3. Recreate `/srv/wordgame`, owned by `debian` with mode `0755`. Recreate its
   `data` subdirectory, owned by `wordgame` and its primary group with mode
   `0700`. Apply ownership to each directory separately.
4. If there is stored data to restore, restore its backup into that directory.
   Make the restored files owned by the new server's `wordgame` account and
   its primary group, using their names. A backup can retain old ownership, so check the restored
   files as well as the directory.
5. Restore the deployment files and registry access, then run `deploy.sh` with
   the intended image version. It resolves the new server's account IDs and
   regenerates `.env`; do not restore old numeric identity settings manually.
6. Verify the health endpoint, runtime user, mount, write permissions, and
   persistence of a test file after container replacement.

For first-time deployment, step 4 is unnecessary. The current health-only app
does not create a database. Keep the VPS account-creation commands in the server
setup procedure so this application handoff and that procedure stay consistent.

Before storing games that matter, arrange an off-server SQLite backup and test
restoring it. Use a SQLite-consistent backup method rather than assuming a live
file copy is sufficient during writes.

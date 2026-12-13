# tfs-git-migration

Export a Team Foundation Version Control (TFVC) tree and turn each changeset
into a Git commit. Check every file version, timestamp, message and mapped
identity against the export, including after cloning from a remote.

This early release targets small, linear histories. It reads the TFVC REST
API over HTTPS. It never writes to TFVC or publishes a repository.

## Quick start

Use Python 3.11+ and a recent Git with support for `git init -b`. There are
no third-party runtime dependencies. From the checkout, install in a virtual
environment with `python -m pip install .`. For a no-install run, change to
`src` and substitute `python -m tfs_git_migration` for the command below.

1. Copy [the example](examples/config.example.toml) outside this repository.
   Choose separate archive and target directories. Relative paths resolve
   from the configuration file. The Git target must be new.
2. Set the collection URL and project. The default root is the whole project.
   An optional `root` selects a folder such as `$/Samples/Utilities`.
   The default API version is 7.1. Use `api` to override it for a compatible server.
3. Run the following commands from a terminal. Use an absolute path in place of
   `config.toml` if it is in another directory.

```sh
tfs-git-migration inspect --config config.toml
tfs-git-migration export --config config.toml
tfs-git-migration migrate --dry-run --config config.toml
tfs-git-migration migrate --config config.toml
tfs-git-migration verify --config config.toml
```

The first two commands prompt privately for a short-lived, organization-scoped
Azure DevOps PAT with Code Read access. Export includes inspection, so you can
skip the separate inspect command. For automation the client also accepts
TFVC_BEARER, TFVC_PAT or TFVC_PAT_FILE, in that order. Keep credentials out
of shell history, configuration, version control and synchronized storage.
Use only a trusted HTTPS endpoint. Redirects are refused.

Review the inventory and configure each author and check-in identity before
migration. Keys match an identity ID, unique name or display name in that order.
Prefer IDs to avoid ambiguity. Unknown identities stop conversion. Pin
`expected_changesets` to an independently reviewed list to detect omissions.
TFVC numbers can have gaps.

## What to review before publishing

- Inspect `reports/preflight.json`. The dry run writes a report but creates
  no Git repository. Its heuristic scan can miss credentials. Review historical
  content, large binaries and workflows before pushing to a private remote.
- Compare the inventory with the source UI. Missing permissions may hide items.
  The tool stops on detected branches, labels, cross-root changes and incomplete
  responses. See [coverage and recovery](docs/coverage.md).
- After publishing separately, make a fresh clone and run
  `tfs-git-migration verify --config config.toml --repo /path/to/clone`.
  A successful check covers the imported prefix of main. Later commits are
  counted separately.

Keep the archive private. It contains historical source, deleted files,
original identities, comments and work item references. Never commit it.

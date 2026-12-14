# Migrate TFVC history

[Back to the quick start](../README.md#quick-start)

Team Foundation Version Control (TFVC) stores check-ins as numbered
changesets. This workflow archives a project or path using read-only HTTPS
requests, then creates one Git commit per changeset.

## Configure the source

Copy [the TFVC configuration](../examples/config.example.toml) as
`migration-job/config.toml` and edit it.

| Setting | How to use it |
| --- | --- |
| `collection` | Trusted HTTPS collection URL, such as `https://dev.azure.com/example` |
| `project` | Exact Azure DevOps project name |
| `root` | Optional TFVC path. The default is `$/<project>`. |
| `expected_changesets` | Optional list of all changeset IDs you expect. IDs may have gaps. |
| `api` | Optional REST API version. The default is `7.1`. |
| `archive`, `target` | Paths relative to the config file. Choose separate directories and a target that does not exist. |

Use the common project root to keep changesets that span several folders
together. If you export a subfolder, the utility stops when a changeset also
touches files outside the selected path. Review the [coverage limits](coverage.md#limits)
for branches, labels, renamed roots and large binary collections.

## Authenticate

In Azure DevOps, create a short-lived personal access token (PAT) scoped to the
source organization with **Code Read** access. Run the export in an interactive
terminal and paste the token at the hidden prompt. Keep it out of TOML files,
command arguments, repository URLs and shell history.

For automation, the utility checks `TFVC_BEARER`, `TFVC_PAT` and
`TFVC_PAT_FILE` in that order. On POSIX systems, a token file must be readable
only by its owner. Use a trusted HTTPS collection URL. The utility does not save the token to
the archive or config file.

## Export and map contributors

```sh
tfs-git-migration export --config migration-job/config.toml
```

Wait for `Export complete`. The utility saves the source inventory and
snapshots, rechecks the changeset list and writes `archive/complete.json`.
A changeset can have zero files. If you want to review source metadata first,
run `inspect` with the same config. For TFVC, it writes
`archive/inventory.json`.

Compare the exported IDs with the path history in Azure DevOps. Add one
`[authors."<source identity>"]` table per original author or check-in identity.
You can use a source ID, unique name, or display name from
`archive/inventory.json`. Use IDs if display names overlap. An unmapped
identity stops conversion.

```toml
[authors."Example Developer"]
name = "Example Developer"
email = "dev@example.org"
```

## Preview, migrate and verify

```sh
tfs-git-migration migrate --dry-run --config migration-job/config.toml
```

Review `archive/reports/preflight.json`. Inspect each flagged file in its
historical snapshot before publishing. If there are branches or labels,
plan a separate conversion before proceeding.

```sh
tfs-git-migration migrate --config migration-job/config.toml
tfs-git-migration verify --config migration-job/config.toml
```

The checkout uses `main`. Each imported commit contains the original comment
and a `TFVC-Changeset` trailer. The archive retains the source timestamps at
their original precision and records empty folders. Git commit dates use whole
seconds in UTC.

| Output | Where to find it inside the archive |
| --- | --- |
| Original metadata and file history | `inventory.json`, `snapshots/`, and `objects/` |
| Changeset-to-commit map | `reports/changesets.json` |
| Verification summary | `reports/verification.json` |

See [how to publish and test a restore](recovery.md) before retiring the source.

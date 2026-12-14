# Migrate or archive a Git repository

[Back to the quick start](../README.md#quick-start)

This workflow saves the source Git refs and their complete reachable history
in a checksummed bundle. You can recreate the original repository from that
bundle offline. The local checkout can keep the original history or map
contributor identities for the destination.

## Requirements

Use a complete SHA-1 Git repository with branches and tags that point to
commits. Shallow repositories, extra ref namespaces, signed objects that need
rewriting, Git LFS, submodules, and oversized files require separate handling.
A Git bundle captures reachable Git objects and refs. Azure DevOps settings,
pull requests, and work items live outside it.

## Configure the source

Copy [the Git configuration](../examples/git.example.toml) as
`migration-job/config.toml` and edit it.

| Setting | How to use it |
| --- | --- |
| `repository` | HTTPS or SSH clone URL without embedded credentials |
| `archive`, `target` | Separate paths relative to the config file. Use a new target directory. |
| `expected_head` | Optional full expected commit ID of the source default branch |
| `expected_commits` | Optional total reachable commit count across all refs |
| `default_branch` | Optional name for the destination default branch. Omit it to keep the source branch name. |
| `authors` | Optional identity mapping. Leave the example table commented out to preserve the original commit IDs. |

Changing the default branch name keeps the commit IDs. Mapping identities
changes commit IDs and preserves file trees, messages, timestamps, UTC offsets
and parent order. Each original author, committer and annotated tagger needs a
mapping when an `authors` table is present. The original email takes precedence
over the original name.

## Authenticate

For a Git HTTPS URL, use the source host's read credentials. Azure Repos can
use a **Code Read** PAT at Git's hidden password prompt. For SSH, configure
the source host and key in your SSH client. The utility disables Git
credential helpers for its temporary mirrors.

An existing complete local mirror is also supported. Add
`--source /path/to/source.git` to `inspect` or `export` and verify the mirror's
origin and refs independently. The [offline demo](demo.md) uses this option.

## Archive and verify

```sh
tfs-git-migration inspect --config migration-job/config.toml
tfs-git-migration export --config migration-job/config.toml
tfs-git-migration migrate --dry-run --config migration-job/config.toml
```

Compare the inspected refs and commit count with the source. Export restores
the bundle and compares refs before saving `archive/original.bundle` and
`archive/original.json`. Use a new archive directory for another export.

Review `archive/preflight.json` and investigate the flagged history before
sharing the checkout or bundle. The bundle is unencrypted and contains the
original historical data.

```sh
tfs-git-migration migrate --config migration-job/config.toml
tfs-git-migration verify --config migration-job/config.toml
```

The checkout starts without a remote. Verification recomputes the expected
commit IDs from the source bundle, checks `archive/mapping.json`, and compares
the reachable commits and refs. Verify a fresh clone with the intended default
branch after publishing. See the [recovery guide](recovery.md).

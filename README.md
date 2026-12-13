# tfs-git-migration

Archive a source repository, prepare a local Git checkout and verify it before
publishing. The same four commands work with both source types. The TOML
configuration selects the backend. The utility never pushes.

| Source | Configuration | Recovery data |
| --- | --- | --- |
| [Native Git](#native-git) | [repository URL](examples/git.example.toml) | Original bundle, ref inventory and old-to-new commit map |
| [TFVC](#team-foundation-version-control) | [collection and project](examples/config.example.toml) | Per-changeset snapshots, file objects and commit map |

Use Python 3.11+ and a recent Git. From a checkout, install with
`python3 -m pip install .` in a virtual environment. For a no-install run
from the checkout root, set `export PYTHONPATH="$PWD/src"` and replace
`tfs-git-migration` with `python3 -m tfs_git_migration` below.

## Temporary files and cleanup

You do not need to create or clean up a separate working folder for a normal
migration. Keep the configured `archive` for recovery and the `target` checkout
for your migrated code. Any mirror you supply with `--source` and any clones
you create manually remain under your control.

- **Git mirrors.** The utility uses temporary copies in the system temporary
  directory to verify backups and rewrite history without changing the source.
  It removes these copies on completion and when an exception ends the operation.
- **Reports, manifests and TFVC file objects.** The utility writes a temporary
  file beside the destination and closes it before replacing the destination.
  If writing or replacing fails, the previous file stays intact and the utility
  removes its temporary file. If removal also fails, the command reports the
  original error and the path that needs attention.

A forced process termination or power loss can prevent cleanup. Check that the
command has stopped before removing any leftover file. Keep completed TFVC
snapshots for retries. If a native Git export stopped while copying
`original.bundle`, use a new archive directory for the retry.

## Native Git

Copy the [Git example](examples/git.example.toml) to a private project folder
and edit the copy. Relative paths resolve from that file. A layout such as
`tfs/Samples/config.toml` with `archive = "./archive"` and
`target = "../../samples"` creates the new checkout alongside `tfs`.

### Preserve the original history

```sh
config="../tfs/Samples/config.toml"
tfs-git-migration inspect --config "$config"
tfs-git-migration export --config "$config"
```

Each network command makes a temporary mirror of the configured HTTPS or SSH
URL. For Azure Repos HTTPS, enter a username and a Code Read PAT at Git's
password prompt. Git credential helpers are disabled for the mirror. Keep
passwords and tokens out of URLs and config files. For offline input, append
`--source /absolute/path/to/source.git` to the inspect and export commands.
Use a complete bare mirror and verify its origin independently.

Inspect lists refs, default branch and reachable commit count. Optionally pin
`expected_head` to the full original tip and `expected_commits` to the total
across all refs. Export restores the bundle and compares refs before saving
`archive/original.bundle` and `archive/original.json`. An existing backup is
never replaced. To check the original repository independently, run these
commands from the project folder in a clean recovery workspace.

```sh
git clone --mirror archive/original.bundle original.git
git -C original.git fsck --full --strict
git -C original.git log --all --format='%an <%ae> | %cn <%ce>' | sort -u
```

### Map identities and verify

Without an authors table the original object IDs stay intact. To remap, add a
table per contributor keyed by the original email or exact name. Email takes
precedence. Include every author, committer and annotated tagger. Unmapped
identities stop conversion. Set `default_branch` to rename only the default
branch in the target. Branch renaming alone preserves commit IDs.

```sh
tfs-git-migration migrate --dry-run --config "$config"
# Review archive/preflight.json before continuing.
tfs-git-migration migrate --config "$config"
tfs-git-migration verify --config "$config"
```

Review the original and target before uploading either. The heuristic scan
can miss credentials, including content in binaries. Findings identify
commits and paths without printing matching values. Possible secrets need
manual review. The original bundle contains private historical data. Keep it
separate from the destination. A Git bundle is not encrypted.

Migration rewrites identities and references to rewritten parents while
retaining file tree IDs, messages, dates, timezone offsets and merge order.
It creates a new checkout without an Azure remote. Verification recomputes
the expected IDs from the original bundle, checks `archive/mapping.json`
and compares the reachable commits and branch and tag tips. After publishing
reviewed branches and tags separately, verify a fresh clone with
`tfs-git-migration verify --config "$config" --repo /path/to/clone` before
adding any follow-up commits. The target must have the expected default branch.

Native conversion handles full SHA-1 repositories with ordinary branches
and tags pointing at commits. Signed objects need review before rewriting.
External LFS objects, submodules, oversized files, extra ref namespaces and
shallow histories require separate handling. A bundle captures reachable
Git objects, excluding server settings, work items and pull request metadata.

## Team Foundation Version Control

Each changeset becomes one commit on `main`, including folder-only check-ins.
The TFVC client uses read-only HTTPS requests. Use this for small, linear histories. For a monorepo, export the common
project root once. A changeset that touched multiple folders then stays
together. Read [coverage and recovery](docs/coverage.md) before migrating
branches, labels, renamed roots or large binary collections.

### 1. Prepare a checkout

Use Python 3.11 or newer and Git with `git init -b` support. The examples
below use a POSIX shell and start at the root of this checkout.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
tfs-git-migration --help
mkdir -p ../tfvc-export
cp -n examples/config.example.toml ../tfvc-export/config.toml
config="../tfvc-export/config.toml"
```

To skip installation, set `export PYTHONPATH="$PWD/src"` at the repository
root and replace `tfs-git-migration` with `python3 -m tfs_git_migration`
in each command. No third-party runtime libraries are needed.

### 2. Choose the source and Git identities

Edit the copied TOML file. Replace the example organization, project and
contributor. Paths resolve from the config file's directory. Keep the archive
separate from the target and choose a target directory that does not yet exist.

```toml
collection = "https://dev.azure.com/example"
project = "Samples"
archive = "./archive"
target = "./samples-git"
# root = "$/Samples/Utilities"
# expected_changesets = [2, 7, 8]

[authors."Example Developer"]
name = "example-dev"
email = "dev@example.org"
```

The root defaults to `$/Samples` in this example. To select a subfolder,
uncomment `root`. The REST API version defaults to 7.1. To override it, set
`api` above the first author table.

### 3. Export with read-only access

```sh
tfs-git-migration export --config "$config"
```

Enter a short-lived, organization-scoped Azure DevOps **Code → Read** PAT at
the hidden prompt. Use a trusted HTTPS collection URL. The utility does not
store the token. For automation it accepts `TFVC_BEARER`, `TFVC_PAT` or
`TFVC_PAT_FILE` in that order. Keep secrets out of shell history, TOML, logs
and synced folders. The exported files and original identity data are private.

For metadata alone, run `tfs-git-migration inspect --config "$config"` first.
Export already includes this step. A project with changesets 2, 7 and 8
might report the following progress.

```text
[1/3] C2: files=0, folders=0
[2/3] C7: files=4, folders=1
[3/3] C8: files=4, folders=2
Export complete
```

Wait for **Export complete**. The final step rechecks the source changeset
list and writes `archive/complete.json`. A zero-file first snapshot is valid.
After an interrupted download, rerun export with the same configuration.

Compare `archive/inventory.json` with the path history in Azure DevOps.
IDs may have gaps. To guard against omissions, set `expected_changesets`
to the independently reviewed list. Add a separate author table for each
author and check-in identity. The lookup order is ID, unique name, then
display name. Prefer IDs when names overlap. Unmapped identities stop conversion.

### 4. Review, migrate and verify offline

```sh
tfs-git-migration migrate --dry-run --config "$config"
```

Review `archive/reports/preflight.json` before continuing. Investigate each
flagged file at the indicated changeset. The heuristic scan can miss secrets,
and findings do not block conversion. Branches or labels require a separate
migration plan. Dry runs write the report without creating the Git target.

```sh
tfs-git-migration migrate --config "$config"
tfs-git-migration verify --config "$config"
```

Migration automatically verifies the new repository. Use the second command
to repeat the check at any time. Each commit retains the comment and a
`TFVC-Changeset` trailer. Git stores both dates in UTC to whole seconds.
The local inventory preserves the original timestamp and the manifests
retain empty directory names.

### 5. Check a fresh clone and a backup

After review, create an empty private repository and confirm its visibility.
The examples use the paths from the sample config. Replace `OWNER/REPO`
with your own destination before running them.

```sh
repo="../tfvc-export/samples-git"
remote="git@github.com:OWNER/REPO.git"
git -C "$repo" remote add origin "$remote"
git -C "$repo" push -u origin main
git clone --branch main "$remote" ../tfvc-export/fresh-clone
tfs-git-migration verify --config "$config" --repo ../tfvc-export/fresh-clone
```

The verification report is written to `archive/reports/verification.json`.
The changeset-to-commit mapping is in `archive/reports/changesets.json`.

| Field | How to read it |
| --- | --- |
| `verified_changesets` | Should match the reviewed source count. |
| `file_versions_checked` | Sum of the file counts across snapshots. Unchanged files count once per snapshot. |
| `last_imported_commit` | Last original changeset in Git, before any follow-up commits. |
| `additional_commits` | Later commits outside the imported history. Review these separately. |

To test offline recovery, create a standalone bundle and restore it into a
new directory. Keep the private archive, configuration and reports separately.
A Git bundle contains only Git objects and references.

```sh
bundle="$PWD/../tfvc-export/samples.bundle"
git -C "$repo" bundle create "$bundle" HEAD refs/heads/main
git -C "$repo" bundle verify "$bundle"
git clone -b main "$bundle" ../tfvc-export/restored
tfs-git-migration verify --config "$config" --repo ../tfvc-export/restored
```

## How it works

| Module | Responsibility |
| --- | --- |
| [cli.py](src/tfs_git_migration/cli.py) | Dispatch the four commands and report errors. |
| [config.py](src/tfs_git_migration/config.py) | Validate paths and resolve Git identities. |
| [git_archive.py](src/tfs_git_migration/git_archive.py) | Export and restore native Git bundles. |
| [git_history.py](src/tfs_git_migration/git_history.py) | Rebuild and verify the native commit graph. |
| [git_review.py](src/tfs_git_migration/git_review.py) | Review historical Git objects before publishing. |
| [tfvc.py](src/tfs_git_migration/tfvc.py) | Read metadata, follow paginated changes and fetch file bytes. |
| [archive.py](src/tfs_git_migration/archive.py) | Store file contents by SHA-256 and check snapshot manifests. |
| [migration.py](src/tfs_git_migration/migration.py) | Construct Git trees and verify commits, parents and file bytes. |

See [Contributing](CONTRIBUTING.md) for tests and fixture guidelines.

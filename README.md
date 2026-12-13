# tfs-git-migration

Convert one Team Foundation Version Control (TFVC) tree into a local Git
repository. Each changeset becomes one commit on `main`, including check-ins
that only created folders. The tool uses HTTPS GET requests to read TFVC.
Publishing to a remote is a separate step.

Use this for small, linear histories. For a monorepo, export the common
project root once. A changeset that touched multiple folders then stays
together. Read [coverage and recovery](docs/coverage.md) before migrating
branches, labels, renamed roots or large binary collections.

## 1. Prepare a checkout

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

## 2. Choose the source and Git identities

Edit the copied TOML file. Replace the example organization, project and
contributor. Paths resolve from the config file's directory. Keep the archive
outside Git and choose a target directory that does not yet exist.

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

## 3. Export with read-only access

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

## 4. Review, migrate and verify offline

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

## 5. Check a fresh clone and a backup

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
| [tfvc.py](src/tfs_git_migration/tfvc.py) | Read metadata, follow paginated changes and fetch file bytes. |
| [archive.py](src/tfs_git_migration/archive.py) | Store file contents by SHA-256 and check snapshot manifests. |
| [migration.py](src/tfs_git_migration/migration.py) | Construct Git trees and verify commits, parents and file bytes. |

See [Contributing](CONTRIBUTING.md) for tests and fixture guidelines.

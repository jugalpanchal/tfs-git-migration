# Publish, verify and recover

[Back to the quick start](../README.md#quick-start)

## Publish and verify a fresh clone

Keep the original archive and configuration in a trusted private location.
Review the historical content and preflight findings before sharing anything.
The utility creates a local checkout. These commands publish it.

Create an empty destination repository. Replace `OWNER/REPO` with its path.
These examples use `main` and a POSIX shell. If you kept a different default
branch, substitute its name in the push command.

```sh
repo="migration-job/samples-git"
remote="git@github.com:OWNER/REPO.git"
git -C "$repo" remote add origin "$remote"
git -C "$repo" push -u origin main
git clone "$remote" migration-job/fresh-clone
tfs-git-migration verify --config migration-job/config.toml --repo migration-job/fresh-clone
```

For a native Git migration, publish all reviewed branches and tags that the
archive expects, and set the destination's default branch before verification.
Verify the Git copy before adding follow-up commits. For TFVC,
`additional_commits` reports any commits after the imported history.

## Recover offline

### TFVC

Keep the configuration and the complete archive together. Copy them into a
recovery directory and set `target` to a new path. Run `migrate` and `verify`
using the copied config. No source credentials are needed. The file and
folder manifests remain in the TFVC archive.

You can also bundle the converted Git checkout for quick recovery. This
example assumes the TFVC `main` branch from the quick start.

```sh
bundle="$PWD/migration-job/samples-git.bundle"
git -C migration-job/samples-git bundle create "$bundle" HEAD refs/heads/main
git -C migration-job/samples-git bundle verify "$bundle"
git clone "$bundle" migration-job/restored-git
tfs-git-migration verify --config migration-job/config.toml --repo migration-job/restored-git
```

In the TFVC verification report, `verified_changesets` is the source changeset
count, `file_versions_checked` is the number of file instances across the
snapshots, and `last_imported_commit` is the last imported commit ID.

### Git

Restore the original repository directly from the bundle. Use a new
destination directory.

```sh
git clone --mirror migration-job/archive/original.bundle migration-job/original.git
git -C migration-job/original.git fsck --full --strict
git -C migration-job/original.git for-each-ref
```

To rebuild a checkout with mapped identities, copy the archive and config
into a recovery directory, set `target` to a new path, and run `migrate`.
The mapping makes it possible to compare the rebuilt commit IDs with the
previous destination.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| HTTP 401 or 403 | Check the source URL, token expiration, organization scope, and Code Read access. SSH is available for Git sources. |
| Unmapped contributor | Copy the exact source identity into an `authors` table and retry offline. |
| TFVC export interrupted | Rerun `export` with the same config to reuse completed file downloads. If the source history or inventory changed, keep the existing archive and use a new archive path. |
| Git export or migration interrupted | Use a new archive path for another export. Use a new target path for another migration. |
| Verification mismatch | Check the source list, destination branch and the saved commit map. Preserve the archive while investigating the mismatch. |

The utility normally removes temporary Git mirrors after success or an
exception. Reports, manifests and TFVC file objects are written to temporary
files next to their destinations and cleaned up on a handled failure. If
cleanup fails, the tool reports the path. A forced termination or power loss
can leave temporary files behind. Check that the process has stopped before
removing them.

Retain an independent copy of the archive and confirm it can be restored
before deleting a source repository.

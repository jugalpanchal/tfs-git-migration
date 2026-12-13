# Coverage and recovery

## Export

The exporter lists changesets for one path, fetches their details and changed
items, and requests the recursive tree at every changeset. It fetches raw
file content, reuses previously downloaded revisions, checks size and the
server MD5 when supplied, and stores bytes by SHA-256. MD5 is used only to
compare legacy server metadata. The API may omit one or both source checks.

The local archive contains the following files.

- inventory.json records the source, changesets, changes, available work item
  links, branches and labels.
- snapshots/ contains a JSON manifest per changeset, including folder paths.
- objects/ stores the file bytes by SHA-256.
- complete.json checks the inventory and manifest hashes. This detects
  accidental corruption. Keep an independent trusted copy for recovery.
- reports/ records preflight findings, changeset-to-commit IDs and verification.

After an interrupted download, run export again with the same config.
Completed snapshot revisions can be reused. If the source, metadata or history
has changed, choose a new archive path. Preserve the previous export for
comparison. After an interrupted Git conversion, select a fresh target path
and run migrate again. No network access is needed for that step.

## Git representation

Each changeset becomes one commit on main in changeset order, including
check-ins with no file changes. Git stores dates at whole-second precision.
Timestamps are normalized to UTC. Original timestamps remain in the inventory.
Every message includes the original comment plus a TFVC-Changeset trailer.
Renames and deletions are represented by the complete file tree at each step.
Git infers renames. Empty directory names remain in the manifests. Git does
not check them out. File blobs are stored as ordinary files with mode 100644.

Verification runs strict git fsck and compares every historical Git tree,
parent, commit message, timestamp and identity with the sealed export and
the mapping. It checks Git objects independently of worktree filters.

## Limits

This is a source history migration, not a complete Azure DevOps project backup.
It does not convert branch topology, labels, shelvesets, permissions, pipelines
or work item databases. The tool does not enumerate organization-wide shelvesets.
Review pending work separately. Stop and plan a separate conversion if branch
or merge relationships, labels or historical root renames need reconstruction.
Files must fit in memory. The sample workflow assumes a trusted local machine,
an HTTPS collection supporting the TFVC REST API and read access to the entire
selected path. Run on a test export before relying on any new server version.

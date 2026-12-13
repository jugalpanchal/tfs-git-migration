# Changelog

## 0.2.0

- Select native Git with a repository URL or use an existing local mirror.
- Preserve source refs in a checksummed Git bundle and restore it before conversion.
- Map author, committer and tagger identities with a verifiable commit map.
- Review historical blobs for possible credentials and external dependencies.

## 0.1.1

- Follow TFVC continuation tokens when a changeset spans multiple pages.
- Reject repeated cursors, overlapping results and inconsistent page counts.

## 0.1.0

- Add read-only TFVC inventory and resumable snapshot export.
- Reconstruct linear Git history with explicit contributor mappings.
- Verify the imported commit chain and every historical file tree offline.

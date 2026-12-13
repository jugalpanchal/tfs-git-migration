# Changelog

## 0.1.1

- Follow TFVC continuation tokens when a changeset spans multiple pages.
- Reject repeated cursors, overlapping results and inconsistent page counts.

## 0.1.0

- Add read-only TFVC inventory and resumable snapshot export.
- Reconstruct linear Git history with explicit contributor mappings.
- Verify the imported commit chain and every historical file tree offline.

# Contributing

Use synthetic fixtures. Never include real exports, credentials, personal
configuration or private repository URLs. Keep all TFVC access read-only.

To install from a checkout, run `python -m pip install .` in a virtual
environment. Run the standard-library suite with Python 3.11+ and Git.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

For PowerShell, set `$env:PYTHONPATH = "src"` before running the same Python command.
Cover changes to export, identity mapping and verification with failure cases
as well as a round trip through a fresh Git clone.

## Release

Push a tag matching the version in `pyproject.toml`, such as `v0.2.0`.
The [release workflow](.github/workflows/release.yml) checks the source
archive and wheel, then installs the wheel from TestPyPI before publishing
the same files to PyPI. Configure Trusted Publishing for `release.yml` on
both indexes with the matching environment (`testpypi` or `pypi`).

## Code map

| Module | Responsibility |
| --- | --- |
| [cli.py](src/tfs_git_migration/cli.py) | Parse commands and report errors |
| [config.py](src/tfs_git_migration/config.py) | Validate paths and map identities |
| [tfvc.py](src/tfs_git_migration/tfvc.py) | Read TFVC metadata, changesets, and file bytes |
| [archive.py](src/tfs_git_migration/archive.py) | Store TFVC snapshots and validate archive checksums |
| [migration.py](src/tfs_git_migration/migration.py) | Build and verify Git commits from TFVC snapshots |
| [git_archive.py](src/tfs_git_migration/git_archive.py) | Export and restore Git bundles |
| [git_history.py](src/tfs_git_migration/git_history.py) | Build and verify the destination Git history |
| [git_review.py](src/tfs_git_migration/git_review.py) | Flag possible credentials and external dependencies |

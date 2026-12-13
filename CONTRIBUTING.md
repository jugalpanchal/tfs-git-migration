# Contributing

Use synthetic fixtures. Never include real exports, credentials, personal
configuration or private repository URLs. Keep all TFVC access read-only.

From the checkout run the standard-library suite with Python 3.11+ and Git.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

For PowerShell, set `$env:PYTHONPATH = "src"` before running the same Python command.
Cover changes to export, identity mapping and verification with failure cases
as well as a round trip through a fresh Git clone.

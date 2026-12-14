# TFS Git Migration

**Move Azure DevOps source history to Git, with a backup you can restore and verify.**

Use this Python command-line tool to migrate an older Team Foundation Version
Control (TFVC) repository or back up an existing Git repository. It reads your
source and creates two local outputs. The **archive** holds the recovery data,
and the **Git checkout** is what you can publish to GitHub or another Git host.
You control when and where to push it.

## Choose your source

| Source | What you get | Guide |
| --- | --- | --- |
| **TFVC** | One Git commit per changeset, with archived file versions, original timestamps, and empty-folder paths | [Migrate TFVC](docs/tfvc.md) |
| **Git** | A bundle with the original history and a verified checkout, with optional identity mapping | [Migrate Git](docs/git.md) |

[Try an offline demo](docs/demo.md) using a sample repository and no Azure DevOps credentials.

## Quick start

### 1. Install

You'll need **Python 3.11 or newer** and **Git 2.29 or newer**. Clone this
repository and open a terminal in its root.

```sh
git clone https://github.com/jugalpanchal/tfs-git-migration.git
cd tfs-git-migration
```

**macOS or Linux**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
tfs-git-migration --help
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\tfs-git-migration.exe --help
```

In the commands below, Windows users can run
`./.venv/Scripts/tfs-git-migration.exe` in place of `tfs-git-migration`.

### 2. Configure one migration

Create a local folder named `migration-job` and copy **one** sample into it as
`config.toml`.

- **TFVC.** Copy [the TFVC sample](examples/config.example.toml). Set
  `collection` and `project`, then map the source contributors to Git
  identities. Use an Azure DevOps personal access token (PAT) with **Code Read**
  for your organization. The tool prompts for it in the terminal.
- **Git.** Copy [the Git sample](examples/git.example.toml). Set `repository`
  to the HTTPS or SSH clone URL. The default keeps the original Git identities
  and commit IDs. Add an `authors` table if you want to map identities.

Paths in the config are relative to `config.toml`. Both samples place the
archive in `migration-job/archive` and create the Git checkout in
`migration-job/samples-git`. Use a new directory for the checkout. Enter
credentials only at the prompt or through the documented authentication
options. [TFVC authentication](docs/tfvc.md#authenticate) ·
[Git authentication](docs/git.md#authenticate)

### 3. Export and review

```sh
tfs-git-migration export --config migration-job/config.toml
tfs-git-migration migrate --dry-run --config migration-job/config.toml
```

Compare the exported changeset list or Git refs with the source. Review the
preflight findings before creating or sharing the checkout.

- **TFVC.** Read `migration-job/archive/reports/preflight.json`.
- **Git.** Read `migration-job/archive/preflight.json`.

The scan flags possible secrets and other items for review. It can miss
sensitive data, including data in binaries. Keep the archive private.

### 4. Create and verify the checkout

```sh
tfs-git-migration migrate --config migration-job/config.toml
tfs-git-migration verify --config migration-job/config.toml
```

These commands work offline once the export is available. Review the
verification result, then push the generated checkout to the destination you
choose. Clone the destination into a new folder and run `verify --repo` against
that copy. [Publishing and recovery guide](docs/recovery.md)

## Command reference

| Command | Use it to |
| --- | --- |
| `inspect` | Check the TFVC changeset list and metadata, or the Git refs and commit count |
| `export` | Save the recovery archive from the source |
| `migrate --dry-run` | Preview the conversion and write a preflight report |
| `migrate` | Build and verify the local Git checkout |
| `verify` | Compare a checkout with the archive. Use `--repo` to check a different checkout. |

For a usage summary, run `tfs-git-migration --help` or add `--help` after a
command.

## Scope

This tool handles checked-in source history. Azure DevOps work item databases,
pull requests, pipelines, and permissions are outside the backup. TFVC
conversion is designed for linear histories, and some Git repository features
require separate handling. See [TFVC coverage](docs/coverage.md) and
[Git requirements](docs/git.md#requirements).

[Recovery and troubleshooting](docs/recovery.md) ·
[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT License](LICENSE)

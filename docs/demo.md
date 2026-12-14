# Try it offline

[Back to the quick start](../README.md#quick-start)

This exercise creates a sample Git repository with two commits, saves it as a
bundle, and restores a verified checkout. It runs entirely on your computer
after you [install the utility](../README.md#1-install).

## macOS or Linux

Run the following in a POSIX shell with `tfs-git-migration` available. The files
go into a new temporary directory. The config uses an example URL, and
`--source` supplies the actual local source for each export command.

```sh
demo_dir="$(mktemp -d)"
git init -q -b main "$demo_dir/source"
printf '%s\n' "First version" > "$demo_dir/source/sample.txt"
git -C "$demo_dir/source" add sample.txt
git -C "$demo_dir/source" -c user.name="Example Developer" -c user.email=dev@example.org -c commit.gpgSign=false commit -qm "Add sample"
printf '%s\n' "Second version" >> "$demo_dir/source/sample.txt"
git -C "$demo_dir/source" add sample.txt
git -C "$demo_dir/source" -c user.name="Example Developer" -c user.email=dev@example.org -c commit.gpgSign=false commit -qm "Update sample"
git clone -q --mirror "$demo_dir/source" "$demo_dir/source.git"

cat > "$demo_dir/config.toml" <<'TOML'
repository = "https://example.org/sample.git"
archive = "./archive"
target = "./migrated"
expected_commits = 2
TOML

tfs-git-migration inspect --config "$demo_dir/config.toml" --source "$demo_dir/source.git"
tfs-git-migration export --config "$demo_dir/config.toml" --source "$demo_dir/source.git"
tfs-git-migration migrate --dry-run --config "$demo_dir/config.toml"
tfs-git-migration migrate --config "$demo_dir/config.toml"
tfs-git-migration verify --config "$demo_dir/config.toml"
printf '%s\n' "$demo_dir"
```

## Windows PowerShell

From the utility checkout, run the following after installing it in `.venv`.

```powershell
$demoDir = Join-Path ([System.IO.Path]::GetTempPath()) ("migration-demo-" + [guid]::NewGuid())
$source = Join-Path $demoDir "source"
$mirror = Join-Path $demoDir "source.git"
$config = Join-Path $demoDir "config.toml"
$cli = ".\.venv\Scripts\tfs-git-migration.exe"

New-Item -ItemType Directory -Path $demoDir | Out-Null
git init -q -b main $source
"First version" | Set-Content (Join-Path $source "sample.txt")
git -C $source add sample.txt
git -C $source -c user.name="Example Developer" -c user.email=dev@example.org -c commit.gpgSign=false commit -qm "Add sample"
"Second version" | Add-Content (Join-Path $source "sample.txt")
git -C $source add sample.txt
git -C $source -c user.name="Example Developer" -c user.email=dev@example.org -c commit.gpgSign=false commit -qm "Update sample"
git clone -q --mirror $source $mirror

@'
repository = "https://example.org/sample.git"
archive = "./archive"
target = "./migrated"
expected_commits = 2
'@ | Set-Content -Encoding ascii $config

& $cli inspect --config $config --source $mirror
& $cli export --config $config --source $mirror
& $cli migrate --dry-run --config $config
& $cli migrate --config $config
& $cli verify --config $config
$demoDir
```

## What you should see

Verification returns `verified_commits: 2`, `verified_refs: 1` and a
`head` commit ID. Open the printed demo directory to find the preserved
bundle in `archive/original.bundle` and the checkout in `migrated`.
When you're done, you can remove the demo directory.

Next, follow the [Git guide](git.md) or the [TFVC guide](tfvc.md) for a real
source repository.

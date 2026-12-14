"""Check the public files that will be uploaded to the package indexes."""

import subprocess
import tarfile
import tomllib
import zipfile
from pathlib import Path


def check_files(label, names, required, optional):
    actual = set(names)
    missing = required - actual
    unexpected = actual - required - optional
    if missing or unexpected or len(names) != len(actual):
        raise SystemExit(
            f"{label}: missing={sorted(missing)}, unexpected={sorted(unexpected)}, "
            f"duplicate paths={len(names) != len(actual)}"
        )


def main():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    archive_name = f"tfs_git_migration-{version}"
    public_files = {"LICENSE", "MANIFEST.in", "README.md", "pyproject.toml"}
    modules = set(subprocess.check_output(
        ["git", "ls-files", "src/tfs_git_migration/*.py"], text=True
    ).splitlines())

    sdist = f"{archive_name}.tar.gz"
    wheel = f"{archive_name}-py3-none-any.whl"
    check_files("dist", [path.name for path in Path("dist").iterdir()], {sdist, wheel}, set())

    with tarfile.open(Path("dist", sdist), "r:gz") as archive:
        names = []
        for member in archive.getmembers():
            if member.isdir():
                continue
            path = member.name.removeprefix(f"{archive_name}/")
            if not member.isfile() or path == member.name:
                raise SystemExit(f"Unexpected source archive member: {member.name}")
            names.append(path)

        generated = {"PKG-INFO", "setup.cfg", "src/tfs_git_migration.egg-info/SOURCES.txt"}
        check_files(sdist, names, public_files | modules, generated)
        for name in sorted(public_files | modules):
            member = archive.extractfile(f"{archive_name}/{name}")
            if member is None or member.read() != Path(name).read_bytes():
                raise SystemExit(f"{sdist}: file differs from source: {name}")

    with zipfile.ZipFile(Path("dist", wheel)) as archive:
        metadata = f"{archive_name}.dist-info"
        generated = {"METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt"}
        license_path = f"{metadata}/licenses/LICENSE"
        packaged = {name.removeprefix("src/"): name for name in sorted(modules)}
        packaged[license_path] = "LICENSE"
        check_files(wheel, archive.namelist(), set(packaged), {
            f"{metadata}/{name}" for name in generated
        })
        for name, source in packaged.items():
            if archive.read(name) != Path(source).read_bytes():
                raise SystemExit(f"{wheel}: file differs from source: {name}")

    print(f"Checked public contents of {sdist} and {wheel}.")


if __name__ == "__main__":
    main()

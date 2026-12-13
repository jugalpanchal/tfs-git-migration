"""Snapshot a native Git repository without configuring a writable upstream."""
from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory

from .archive import read, save
from .migration import git


def checksum(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def refs(repo):
    output = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    return dict(row.split(" ", 1) for row in output.decode().splitlines())


def inventory(repo, cfg):
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("A shallow repository cannot provide the complete history")
    if git(repo, "rev-parse", "--show-object-format").strip() != b"sha1":
        raise ValueError("Native migration currently requires SHA-1 repositories")
    tips = refs(repo)
    if any(r.startswith("refs/replace/") for r in tips):
        raise ValueError("Review replacement refs before migration")
    head = git(repo, "symbolic-ref", "HEAD").decode().strip()
    if head not in tips:
        raise ValueError("Missing default branch or empty source")
    git(repo, "fsck", "--strict", "--full")
    count = int(git(repo, "rev-list", "--count", "--all"))
    if cfg.expected_commits is not None and cfg.expected_commits != count:
        raise ValueError(f"Expected {cfg.expected_commits} commits, found {count}")
    if cfg.expected_head and cfg.expected_head != tips[head]:
        raise ValueError("Source HEAD does not match expected_head")
    return {"repository": cfg.repository, "head": head, "refs": tips, "commits": count}


@contextmanager
def mirror(source):
    # Isolate the read-only source, including when given a local mirror.
    with TemporaryDirectory() as tmp:
        repo = Path(tmp) / "source.git"
        git(tmp, "-c", "credential.helper=", "-c", "http.followRedirects=false",
            "clone", "-q", "--mirror", "--no-local", "--", str(source), str(repo))
        yield repo


def inspect(cfg, source=None):
    with mirror(source or cfg.repository) as repo:
        return inventory(repo, cfg)


def export(cfg, source=None):
    manifest = cfg.archive / "original.json"
    if cfg.bundle.exists() or manifest.exists():
        raise FileExistsError("Original archive exists. Use a new archive path for another export")
    with mirror(source or cfg.repository) as repo:
        original = inventory(repo, cfg)
        bundle = repo.parent / "original.bundle"
        git(repo, "bundle", "create", str(bundle), "--all")
        git(repo, "bundle", "verify", str(bundle))
        with mirror(bundle) as restored:
            if inventory(restored, cfg) != original:
                raise ValueError("Bundle restore differs from source")
        original["sha256"] = checksum(bundle)
        cfg.archive.mkdir(parents=True, exist_ok=True)
        with bundle.open("rb") as src, cfg.bundle.open("xb") as dst:
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
        if checksum(cfg.bundle) != original["sha256"]:
            raise ValueError("Bundle copy failed verification")
        save(manifest, original)
        return original


@contextmanager
def restore(cfg):
    expected = read(cfg.archive / "original.json")
    if checksum(cfg.bundle) != expected.pop("sha256"):
        raise ValueError("Original bundle checksum mismatch")
    with mirror(cfg.bundle) as repo:
        actual = inventory(repo, cfg)
        if actual != expected:
            raise ValueError("Source refs or metadata differ from the archived inventory")
        yield repo, actual

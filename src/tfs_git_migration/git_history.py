"""Rebuild only identity and parent headers, never the checked-out source."""
from hashlib import sha1
import re

from .archive import read, save
from .git_archive import refs, restore
from .git_review import review
from .migration import git


def mapped_header(line, authors):
    if not authors:
        return line
    match = re.fullmatch(rb"(author|committer|tagger) (.*) <([^>]*)> (-?\d+ [+-]\d{4})", line)
    if not match:
        raise ValueError("Malformed Git identity")
    role, old_name, old_email, date = match.groups()
    key = old_email.decode()
    identity = authors.get(key) or authors.get(old_name.decode())
    if identity is None:
        raise ValueError("Unmapped Git identity. Review the original authors and committers")
    name, email = identity["name"], identity["email"]
    if (not name.strip() or name != name.strip() or not re.fullmatch(r"[^@\s]+@[^@\s]+", email)
            or any(c in name + email for c in "<>\r\n\0")):
        raise ValueError("Invalid mapped Git identity")
    return role + b" " + f"{name} <{email}> ".encode() + date


def remap(raw, mapping, authors, kind):
    if not authors:
        return raw
    header, sep, message = raw.partition(b"\n\n")
    if not sep:
        raise ValueError("Malformed Git object")
    if kind == "tag" and b"-----BEGIN " in message:
        raise ValueError("Signed tags need separate review before identity changes")
    lines = []
    for line in header.split(b"\n"):
        key, _, value = line.partition(b" ")
        if key in (b"gpgsig", b"gpgsig-sha256", b"mergetag"):
            raise ValueError("Signed history needs separate review before identity changes")
        if key in (b"author", b"committer", b"tagger"):
            line = mapped_header(line, authors)
        if key in (b"parent", b"object"):
            original = value.decode()
            if original not in mapping:
                raise ValueError("A parent or tag target is outside the commit graph")
            line = key + b" " + mapping[original].encode()
        lines.append(line)
    return b"\n".join(lines) + sep + message


def object_id(kind, data):
    header = f"{kind} {len(data)}\0".encode()
    return sha1(header + data, usedforsecurity=False).hexdigest()


def plan(repo, cfg, original, *, write=False):
    """Process parents first. Hash the expected bytes even for read-only checks."""
    mapping = {}

    def transform(oid, kind):
        raw = git(repo, "cat-file", kind, oid)
        updated = remap(raw, mapping, cfg.authors, kind)
        new = object_id(kind, updated)
        if write and oid != new:
            stored = git(repo, "hash-object", "-t", kind, "-w", "--stdin", data=updated)
            if stored.decode().strip() != new:
                raise ValueError("Rewritten object ID mismatch")
        return new

    head = original["head"]
    new_head = "refs/heads/" + cfg.default_branch if cfg.default_branch else head
    if new_head != head and new_head in original["refs"]:
        raise ValueError("Default branch rename would overwrite another branch")
    git(repo, "check-ref-format", "--branch", new_head.removeprefix("refs/heads/"))
    commits = git(repo, "rev-list", "--reverse", "--topo-order", "--all").decode().splitlines()
    for oid in commits:
        mapping[oid] = transform(oid, "commit")
    if len(set(mapping.values())) != len(commits):
        raise ValueError("Identity mapping would collapse distinct commits")
    targets = {}
    for ref, oid in original["refs"].items():
        if not ref.startswith(("refs/heads/", "refs/tags/")):
            raise ValueError("Extra refs are preserved in the bundle and need migration review")
        if oid in mapping:
            new = mapping[oid]
        elif git(repo, "cat-file", "-t", oid).strip() == b"tag":
            new = transform(oid, "tag")
        else:
            raise ValueError("Unsupported non-commit ref")
        targets[new_head if ref == head else ref] = new
    return {"head": new_head, "refs": targets, "commits": mapping}


def check(repo, expected):
    git(repo, "fsck", "--full", "--strict")
    actual = refs(repo)
    # A fresh clone tracks all branches remotely and checks out only one.
    # Check both copies when a branch has a local and a remote ref.
    seen = set()
    for ref, oid in actual.items():
        key = ref
        if ref == "refs/remotes/origin/HEAD":
            key = expected["head"]
        elif ref.startswith("refs/remotes/origin/"):
            key = "refs/heads/" + ref.removeprefix("refs/remotes/origin/")
        if expected["refs"].get(key) != oid:
            raise ValueError(f"Unexpected ref or different tip {ref}")
        if ref != "refs/remotes/origin/HEAD":
            seen.add(key)
    missing = expected["refs"].keys() - seen
    if missing:
        raise ValueError(f"Different or missing ref {min(missing)}")
    if git(repo, "symbolic-ref", "HEAD").decode().strip() != expected["head"]:
        raise ValueError("Default branch mismatch")
    reachable = set(git(repo, "rev-list", "--all").decode().splitlines())
    if reachable != set(expected["commits"].values()):
        raise ValueError("Unexpected reachable history")
    return {"verified_commits": len(reachable), "verified_refs": len(expected["refs"]),
            "head": expected["refs"][expected["head"]]}


def migrate(cfg, dry_run=False):
    with restore(cfg) as (repo, original):
        report = review(cfg, repo)
        if not dry_run and report["external_or_large"]:
            raise ValueError("Review submodules, LFS or oversized blobs in preflight.json")
        expected = plan(repo, cfg, original, write=not dry_run)
        if dry_run:
            return {**report, "commits": len(expected["commits"]), "refs": expected["refs"],
                    "default_branch": expected["head"]}
        # Change refs only in the disposable bare restoration, then transfer
        # reachable objects into an independent checkout with no Azure remote.
        for ref in original["refs"]:
            if ref not in expected["refs"]:
                git(repo, "update-ref", "-d", ref)
        for ref, oid in expected["refs"].items():
            git(repo, "update-ref", ref, oid)
        git(repo, "symbolic-ref", "HEAD", expected["head"])
        cfg.target.mkdir(parents=True, exist_ok=False)
        git(repo, "clone", "-q", "--no-local", "--no-checkout", "--", str(repo), str(cfg.target))
        for ref, oid in expected["refs"].items():
            if ref.startswith("refs/heads/"):
                git(cfg.target, "update-ref", ref, oid)
        git(cfg.target, "remote", "remove", "origin")
        git(cfg.target, "read-tree", "HEAD")
        git(cfg.target, "checkout-index", "--all")
        result = check(cfg.target, expected)
        save(cfg.archive / "mapping.json", expected)
        return result


def verify(cfg, repo):
    with restore(cfg) as (source, original):
        expected = plan(source, cfg, original)
        if read(cfg.archive / "mapping.json") != expected:
            raise ValueError("Saved commit mapping mismatch")
        return check(repo, expected)

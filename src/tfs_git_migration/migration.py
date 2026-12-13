"""Build exact file trees with Git plumbing, bypassing worktree filters."""
from datetime import datetime
from hashlib import sha256
import os
import re
import subprocess

from .archive import content, load_history, read, save


def git(repo, *args, data=None, env=None):
    process_env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("GIT_", "TFVC_"))}
    process_env.update(env or {})
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=repo, env=process_env, input=data, stdout=subprocess.PIPE,
                          check=True).stdout


def metadata(cfg, change):
    author = cfg.identity(change["author"])
    committer = cfg.identity(change.get("checkedInBy") or change["author"])
    date = datetime.fromisoformat(change["createdDate"])
    if date.tzinfo is None:
        raise ValueError("TFVC timestamp needs an offset")
    timestamp = str(int(date.timestamp()))
    env = {}
    for role, (name, email) in (("AUTHOR", author), ("COMMITTER", committer)):
        env.update({f"GIT_{role}_NAME": name, f"GIT_{role}_EMAIL": email,
                    f"GIT_{role}_DATE": timestamp + " +0000"})
    message = change.get("comment") or ""
    message += ("\n\n" if message else "") + f"TFVC-Changeset: {change['changesetId']}\n"
    return env, message.encode()


def report(cfg, inv, history):
    findings = []
    seen = set()
    pattern = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}|"
                         rb"(?:password|accountkey|client_secret|api[_-]?key)\s*[:=]\s*[^;\s]{6,}", re.I)
    for change, snap in history:
        _, message = metadata(cfg, change)
        if pattern.search(message):
            findings.append([snap["id"], "commit message"])
        for path, digest in snap["files"].items():
            if path.lower().endswith((".pfx", ".key", ".p12", ".env")) or path.startswith(".github/workflows/"):
                findings.append([snap["id"], path, "review file"])
            if digest in seen:
                continue
            data = content(cfg, digest)
            seen.add(digest)
            if len(data) >= 100 * 1024 * 1024 or pattern.search(data):
                findings.append([snap["id"], path, "large file or possible secret"])
    result = {"changesets": len(history), "distinct_blobs": len(seen), "review": findings,
              "branches": len(inv["branches"]), "labels": len(inv["labels"])}
    save(cfg.archive / "reports" / "preflight.json", result)
    return result


def migrate(cfg, dry_run=False):
    inv, history = load_history(cfg)
    review = report(cfg, inv, history)
    if dry_run:
        return review
    if review["branches"] or review["labels"]:
        raise ValueError("Review branch or label history before linear conversion")
    repo = cfg.target
    repo.mkdir(parents=True, exist_ok=False)
    git(repo, "init", "-q", "-b", "main")
    parent = None
    blobs = {}
    mapping = {}
    for change, snap in history:
        git(repo, "read-tree", "--empty")
        index = bytearray()
        for name, digest in sorted(snap["files"].items()):
            if digest not in blobs:
                blobs[digest] = git(repo, "hash-object", "-w", "--stdin",
                                    data=content(cfg, digest)).strip()
            index.extend(b"100644 " + blobs[digest] + b"\t" + name.encode() + b"\0")
        git(repo, "update-index", "-z", "--index-info", data=index)
        # Explicitly store the empty tree for folder-only initial check-ins.
        tree = (git(repo, "write-tree") if index else git(repo, "mktree", data=b"")).decode().strip()
        env, message = metadata(cfg, change)
        parents = ["-p", parent] if parent else []
        parent = git(repo, "commit-tree", tree, *parents, data=message, env=env).decode().strip()
        mapping[str(snap["id"])] = parent
    git(repo, "update-ref", "refs/heads/main", parent, "")
    git(repo, "checkout-index", "--all")
    save(cfg.archive / "reports" / "changesets.json", mapping)
    return verify(cfg, repo)


def verify(cfg, repo):
    """Compare full Git snapshots, metadata and parent links against the sealed export."""
    _, history = load_history(cfg)
    git(repo, "fsck", "--full", "--strict")
    commits = git(repo, "rev-list", "--reverse", "refs/heads/main").decode().splitlines()
    if len(commits) < len(history):
        raise ValueError("Missing commits")
    blob_hashes = {}
    previous = ""
    mapping = {}
    checked = 0
    for commit, (change, snap) in zip(commits, history):
        env, message = metadata(cfg, change)
        raw = git(repo, "cat-file", "commit", commit)
        head, body = raw.split(b"\n\n", 1)
        lines = head.decode().splitlines()
        parents = [line[7:] for line in lines if line.startswith("parent ")]
        if parents != ([previous] if previous else []) or body != message:
            raise ValueError(f"Parent or message mismatch at {commit}")
        for role in ("author", "committer"):
            key = "GIT_" + role.upper()
            expected = f"{role} {env[key + '_NAME']} <{env[key + '_EMAIL']}> {env[key + '_DATE']}"
            if expected not in lines:
                raise ValueError(f"{role} or date mismatch at {commit}")
        tree = {}
        for row in git(repo, "ls-tree", "-rz", commit).split(b"\0"):
            if not row:
                continue
            header, name = row.split(b"\t", 1)
            mode, kind, oid = header.decode().split()
            if (mode, kind) != ("100644", "blob"):
                raise ValueError("Unexpected file mode")
            if oid not in blob_hashes:
                digest = sha256(git(repo, "cat-file", "blob", oid)).hexdigest()
                content(cfg, digest)
                blob_hashes[oid] = digest
            tree[name.decode()] = blob_hashes[oid]
        if tree != snap["files"]:
            raise ValueError(f"File mismatch at {commit}")
        checked += len(tree)
        previous = mapping[str(snap["id"])] = commit
    if mapping != read(cfg.archive / "reports" / "changesets.json"):
        raise ValueError("Changeset mapping mismatch")
    result = {"verified_changesets": len(history), "file_versions_checked": checked,
              "last_imported_commit": previous, "additional_commits": len(commits) - len(history)}
    save(cfg.archive / "reports" / "verification.json", result)
    return result

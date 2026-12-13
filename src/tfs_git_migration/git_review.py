"""Offline review of native Git history. Never include matched content in reports."""
import re

from .archive import save
from .migration import git


SECRET = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}|"
    rb"[a-z0-9]{75}AZDO[a-z0-9]{5}|AKIA[A-Z0-9]{16}|"
    rb"(?:password|pwd|accountkey|client_secret|api[_-]?key|access_token|sharedaccesssignature)"
    rb"""["']?\s*[:=]\s*["']?[^"'\s;<]{1,}""", re.I
)


def sensitive(data):
    return bool(SECRET.search(data) or (b"\0" in data and SECRET.search(data.replace(b"\0", b""))))


def review(cfg, repo):
    seen = set()
    flagged_paths = set()
    findings = []
    incomplete = []
    tags = git(repo, "for-each-ref", "--format=%(objecttype) %(objectname)", "refs/tags")
    for row in sorted(set(tags.decode().splitlines())):
        kind, oid = row.split()
        if kind == "tag" and sensitive(git(repo, "cat-file", "tag", oid)):
            findings.append([oid, "tag metadata"])
    for commit in git(repo, "rev-list", "--all").decode().splitlines():
        if sensitive(git(repo, "cat-file", "commit", commit)):
            findings.append([commit, "commit metadata"])
        for row in git(repo, "ls-tree", "-rlz", commit).split(b"\0"):
            if not row:
                continue
            header, raw = row.split(b"\t", 1)
            mode, kind, oid, size = header.decode().split()
            path = raw.decode(errors="replace")
            if path not in flagged_paths and (
                path.lower().endswith((".key", ".pfx", ".p12", ".pem", ".env", ".jks"))
                or path.startswith(".github/workflows/")
            ):
                flagged_paths.add(path)
                findings.append([commit, path, "review file"])
            if oid in seen:
                continue
            seen.add(oid)
            if kind != "blob":
                incomplete.append([commit, path, "submodule"])
            elif int(size) >= 100 * 1024 * 1024:
                incomplete.append([commit, path, "large file, unscanned"])
            else:
                data = git(repo, "cat-file", "blob", oid)
                if data.startswith(b"version https://git-lfs.github.com/spec/v1"):
                    incomplete.append([commit, path, "LFS pointer"])
                if sensitive(data):
                    findings.append([commit, path, "possible credential"])
    report = {"objects_reviewed": len(seen), "review": findings, "external_or_large": incomplete}
    save(cfg.archive / "preflight.json", report)
    return report

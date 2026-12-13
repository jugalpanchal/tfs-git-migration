"""Settings are separate from the archive and contain no authentication data."""
from dataclasses import dataclass
from pathlib import Path
import tomllib
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Config:
    collection: str
    project: str
    root: str
    archive: Path
    target: Path
    authors: dict
    expected: tuple = ()
    api: str = "7.1"

    @classmethod
    def load(cls, filename):
        path = Path(filename).resolve()
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        archive, target = output_paths(path, data)
        if "repository" in data:
            if "collection" in data or "project" in data:
                raise ValueError("Choose a Git repository or a TFVC collection and project")
            url = data["repository"]
            parts = urlsplit(url)
            if (parts.scheme not in ("https", "ssh") or not parts.hostname
                    or parts.password is not None or (parts.scheme == "https" and parts.username is not None)
                    or parts.query or parts.fragment or any(c.isspace() for c in url)):
                raise ValueError("Use an HTTPS or SSH Git URL without embedded secrets")
            authors = data.get("authors", {})
            if "authors" in data and (not isinstance(authors, dict) or not authors):
                raise ValueError("Provide Git identity mappings or omit the authors table")
            for key, identity in authors.items():
                if not key.strip() or not isinstance(identity, dict) or not all(
                    isinstance(identity.get(field), str) and identity[field].strip()
                    for field in ("name", "email")
                ):
                    raise ValueError("Each Git identity needs a source, name and email")
            return GitConfig(url, archive, target, authors,
                             data.get("expected_head"), data.get("expected_commits"),
                             data.get("default_branch"))
        url = data["collection"].rstrip("/")
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.query or parts.fragment):
            raise ValueError("Use the HTTPS collection URL without embedded credentials")
        project = data["project"]
        root = data.get("root", "$/" + project).rstrip("/")
        if not project or "/" in project or project in (".", "..") or not (
            root == "$/" + project or root.startswith("$/" + project + "/")
        ):
            raise ValueError("Root must be inside the selected project")
        return cls(url, project, root, archive, target, data.get("authors", {}),
                   tuple(data.get("expected_changesets", [])), data.get("api", "7.1"))

    @property
    def source(self):
        return [self.collection, self.project, self.root]

    def identity(self, person):
        for field in ("id", "uniqueName", "displayName"):
            if person.get(field) in self.authors:
                mapping = self.authors[person[field]]
                name, email = mapping["name"], mapping["email"]
                if not name.strip() or "@" not in email or any(c in name + email for c in "<>\r\n\0"):
                    raise ValueError("Invalid Git identity")
                return name, email
        raise ValueError("Unmapped contributor. Review the local inventory and configure authors.")


def output_paths(path, data):
    archive, target = [(path.parent / Path(data[k]).expanduser()).resolve()
                       for k in ("archive", "target")]
    if target.is_relative_to(archive) or archive.is_relative_to(target):
        raise ValueError("Archive and repository must be separate")
    return archive, target


@dataclass(frozen=True)
class GitConfig:
    repository: str
    archive: Path
    target: Path
    authors: dict
    expected_head: str | None = None
    expected_commits: int | None = None
    default_branch: str | None = None

    @property
    def bundle(self):
        return self.archive / "original.bundle"

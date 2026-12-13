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
        archive, target = [(path.parent / Path(data[k]).expanduser()).resolve()
                           for k in ("archive", "target")]
        if target.is_relative_to(archive) or archive.is_relative_to(target):
            raise ValueError("Archive and repository must be separate")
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

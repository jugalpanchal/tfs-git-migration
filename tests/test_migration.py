import base64
from contextlib import redirect_stdout
from dataclasses import replace
from hashlib import md5
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, Mock
from urllib.parse import parse_qs, urlsplit

from tfs_git_migration import archive
from tfs_git_migration.config import Config
from tfs_git_migration.migration import git, migrate, verify
from tfs_git_migration.tfvc import Client, NoRedirect


class Fake:
    def __init__(self, cfg):
        self.cfg = cfg
        self.downloads = 0
        self.files = {
            2: {},
            4: {"C#/Test.cs": b"// initial\r\n", "lib/a.dll": bytes(range(256))},
            9: {"C#/Test.cs": b"// initial\r\n", "lib/a.dll": bytes(range(256))},
            16: {"C#/New name.cs": b"// initial\r\n"},
            21: {"C#/New name.cs": b"// updated\n"},
        }

    def history(self):
        return list(self.files)

    def inventory(self):
        changes = [{"changesetId": n, "createdDate": "2014-01-01T12:34:56.999-06:00",
                    "comment": f"Café {n}\n\nDetail", "author": {"displayName": "Example Developer"}}
                   for n in self.files]
        return {"source": self.cfg.source, "ids": self.history(), "changesets": changes,
                "labels": [], "branches": []}

    def items(self, number):
        root = self.cfg.root
        folders = [root, root + "/C#"]
        if number >= 9:
            folders.append(root + "/Empty")
        result = [{"path": path, "isFolder": True} for path in folders]
        for name, data in self.files[number].items():
            result.append({"path": root + "/" + name, "size": len(data),
                           "hashValue": base64.b64encode(md5(data).digest()).decode()})
        return result

    def download(self, path, number):
        self.downloads += 1
        return self.files[number][path[len(self.cfg.root) + 1:]]


class MigrationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        example = Path(__file__).resolve().parents[1] / "examples/config.example.toml"
        path = self.root / "config.toml"
        path.write_bytes(example.read_bytes())
        self.cfg = Config.load(path)
        self.source = Fake(self.cfg)

    def export(self):
        archive.export(self.cfg, self.source)

    def test_all_commits_and_clone(self):
        self.export()
        self.assertFalse(self.cfg.target.exists())
        self.assertEqual(migrate(self.cfg, dry_run=True)["distinct_blobs"], 3)
        self.assertFalse(self.cfg.target.exists())
        result = migrate(self.cfg)
        self.assertEqual(result["verified_changesets"], 5)
        self.assertEqual(result["file_versions_checked"], 6)
        repo = self.cfg.target
        self.assertEqual(git(repo, "status", "--porcelain"), b"")
        self.assertEqual(git(repo, "show", "main~2:lib/a.dll"), bytes(range(256)))
        self.assertEqual(git(repo, "show", "main~1:C#/New name.cs"), b"// initial\r\n")
        self.assertEqual(git(repo, "log", "-1", "--format=%an %ae %at %ct"),
                         b"example-dev dev@example.org 1388601296 1388601296\n")
        self.assertEqual(git(repo, "log", "-1", "--format=%B").decode().strip(),
                         "Café 21\n\nDetail\n\nTFVC-Changeset: 21")
        self.assertIn("Empty", archive.read(self.cfg.archive / "snapshots/9.json")["folders"])
        clone = self.root / "clone"
        subprocess.run(["git", "clone", "-q", "--no-local", str(repo), str(clone)], check=True)
        self.assertEqual(result, verify(self.cfg, clone))
        with self.assertRaises(FileExistsError):
            migrate(self.cfg)

    def test_progress_counts_snapshots_across_changeset_gaps(self):
        with redirect_stdout(StringIO()) as output:
            self.export()
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[0], "[1/5] C2: files=0, folders=1")
        self.assertEqual(lines[-1], "[5/5] C21: files=1, folders=2")
        self.assertEqual(len(lines), 5)

    def test_resume(self):
        self.export()
        self.assertEqual(self.source.downloads, 4)
        self.export()
        self.assertEqual(self.source.downloads, 4)

    def test_no_remote_hash(self):
        items = self.source.items
        def no_hash(number):
            rows = items(number)
            for row in rows:
                row.pop("hashValue", None)
                row["version"] = number
            return rows
        self.source.items = no_hash
        self.export()
        self.assertEqual(self.source.downloads, 6)
        self.export()
        self.assertEqual(self.source.downloads, 6)

    def test_branch_guard(self):
        inventory = self.source.inventory()
        inventory["branches"] = [{"path": "$/Samples/feature"}]
        self.source.inventory = Mock(return_value=inventory)
        self.export()
        with self.assertRaisesRegex(ValueError, "branch or label"):
            migrate(self.cfg)
        self.assertFalse(self.cfg.target.exists())

    def test_incomplete_snapshot(self):
        inventory = self.source.inventory()
        inventory["changesets"][1]["changes"] = [{"item": {"path": "$/Samples/missing"}}]
        self.source.inventory = Mock(return_value=inventory)
        with self.assertRaisesRegex(ValueError, "missing changed paths"):
            self.export()

    def test_corrupt_archive(self):
        self.export()
        migrate(self.cfg)
        next(self.cfg.archive.glob("objects/*/*")).write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify(self.cfg, self.cfg.target)

    def test_corrupt_manifest(self):
        self.export()
        (self.cfg.archive / "snapshots/4.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Corrupt snapshot"):
            migrate(self.cfg)

    def test_wrong_binary(self):
        self.source.download = Mock(return_value=b"bad")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.export()
        self.assertFalse((self.cfg.archive / "complete.json").exists())

    def test_identity_required(self):
        self.export()
        with self.assertRaisesRegex(ValueError, "Unmapped"):
            migrate(replace(self.cfg, authors={}))
        self.assertFalse(self.cfg.target.exists())

    def test_paths(self):
        for path in ("$/Elsewhere/file", "$/Samples/../x", "$/Samples/.Git/config", "$/Samples/x\\y"):
            with self.assertRaises(ValueError):
                archive.relative(self.cfg.root, path)

    def test_missing_history(self):
        self.export()
        with self.assertRaisesRegex(ValueError, "expected changesets"):
            migrate(replace(self.cfg, expected=(2, 4, 21)))

    def test_http_only_get(self):
        client = Client(self.cfg, "Bearer test")
        client.opener = MagicMock()
        response = client.opener.open.return_value.__enter__.return_value
        response.status = 200
        response.headers.get.return_value = None
        response.headers.get_content_type.return_value = "application/octet-stream"
        response.read.return_value = b"data"
        self.assertEqual(client.download("$/Samples/C#/a +.cs", 4), b"data")
        request = client.opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertNotIn("Bearer", request.full_url)
        query = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(query["path"], ["$/Samples/C#/a +.cs"])
        self.assertEqual(query["versionDescriptor.version"], ["4"])
        self.assertIsNone(NoRedirect().redirect_request(None))

    def test_paged_history(self):
        client = Client(self.cfg, "Bearer test")
        client._request = Mock(side_effect=[
            ({"value": [{"changesetId": n} for n in range(101, 1, -1)]}, None),
            ({"value": [{"changesetId": 1}]}, None),
        ])
        self.assertEqual(client.history(), list(range(1, 102)))
        self.assertEqual(client._request.call_args.args[1]["$skip"], 100)

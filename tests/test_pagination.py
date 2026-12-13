"""Exercise the TFVC HTTP boundary without real Azure DevOps credentials."""
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from tfs_git_migration import archive
from tfs_git_migration.config import Config
from tfs_git_migration.migration import migrate
from tfs_git_migration.tfvc import Client


def response(rows, token=None, count=None):
    body = {"count": len(rows) if count is None else count, "value": rows}
    return json_response(body, token)


def json_response(body, token=None):
    stream = BytesIO(json.dumps(body).encode())
    stream.status = 200
    stream.headers = Message()
    stream.headers["Content-Type"] = "application/json; charset=utf-8"
    if token is not None:
        stream.headers["x-ms-continuationtoken"] = token
    return stream


class PaginationTest(unittest.TestCase):
    def setUp(self):
        config = SimpleNamespace(collection="https://dev.azure.com/example",
                                 project="Samples", api="7.1")
        self.client = Client(config, "Bearer test")
        self.client.opener = Mock()
        self.resource = "changesets/25/changes"

    def changes(self, *pages):
        self.client.opener.open.side_effect = pages
        return list(self.client.pages(self.resource, {}, scoped=False))

    def test_chained_pages(self):
        rows = [{"item": {"path": f"$/Samples/{n}.cs"}} for n in range(201)]
        # Cursors are opaque. A short page can still have a successor.
        actual = self.changes(response(rows[:100], "a+/b=&?"),
                              response(rows[100:101], "0"), response(rows[101:]))
        self.assertEqual(actual, rows)
        calls = self.client.opener.open.call_args_list
        self.assertEqual(len(calls), 3)
        for call, token in zip(calls, (None, "a+/b=&?", "0"), strict=True):
            request = call.args[0]
            self.assertEqual(request.get_method(), "GET")
            url = urlsplit(request.full_url)
            self.assertEqual(url.path, "/example/_apis/tfvc/changesets/25/changes")
            query = parse_qs(url.query)
            self.assertEqual(query["api-version"], ["7.1"])
            self.assertEqual(query["$top"], ["100"])
            if token is None:
                self.assertNotIn("continuationToken", query)
            else:
                self.assertNotIn("$skip", query)
                self.assertEqual(query["continuationToken"], [token])

    def test_export_and_verify_paginated_changeset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            example = Path(__file__).resolve().parents[1] / "examples/config.example.toml"
            path.write_bytes(example.read_bytes())
            config = Config.load(path)
            client = Client(config, "Bearer test")
            files = [{"path": f"{config.root}/item-{n}.cs", "version": 25} for n in range(103)]
            rows = [{"item": file, "changeType": "add"} for file in files]
            change = {"changesetId": 25, "author": {"displayName": "Example Developer"},
                      "createdDate": "2015-02-26T16:05:00Z", "comment": "Large change"}
            client.opener = Mock()
            client.opener.open.side_effect = [
                response([change]), response([]), response([]), json_response(change),
                response(rows[:100], "next"), response(rows[100:]),
                response([{"path": config.root, "isFolder": True}, *files]),
                response([change]),
            ]
            client.download = Mock(side_effect=lambda path, version: path.encode())
            archive.export(config, client)
            inventory, _ = archive.load_history(config)
            self.assertEqual(inventory["changesets"][0]["changes"], rows)
            self.assertEqual(migrate(config)["file_versions_checked"], len(files))

    def test_cycle(self):
        with self.assertRaisesRegex(ValueError, "repeated continuation"):
            self.changes(response([1], "one"), response([2], "two"), response([3], "one"))

    def test_overlap(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.changes(response([1, 2], "next"), response([2, 3]))

    def test_missing_page(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            self.changes(response([1], "next"), response([]))

    def test_truncated_page(self):
        with self.assertRaisesRegex(ValueError, "count"):
            self.changes(response([1], "next"), response([2], count=2))

    def test_unsupported_continuation(self):
        self.client.opener.open.return_value = response([1], "next")
        with self.assertRaisesRegex(ValueError, "Partial items"):
            self.client.get("items", {})

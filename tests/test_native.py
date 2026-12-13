from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from tfs_git_migration import git_archive
from tfs_git_migration.config import Config, GitConfig
from tfs_git_migration.migration import git


class NativeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input"
        git(self.root, "init", "-q", "-b", "master", str(self.src))
        self.env = {}
        for role in ("AUTHOR", "COMMITTER"):
            self.env.update({f"GIT_{role}_NAME": "Example",
                             f"GIT_{role}_EMAIL": "old@example.org",
                             f"GIT_{role}_DATE": "1324000000 -0530"})
        (self.src / "binary").write_bytes(bytes(range(256)))
        git(self.src, "add", "binary")
        self.commit("First")
        self.config = self.root / "config.toml"
        self.config.write_text('''repository = "https://example.org/_git/demo"
archive = "archive"
target = "out"
default_branch = "main"
[authors."old@example.org"]
name = "mapped"
email = "new@example.org"
''', encoding="utf-8")
        self.cfg = Config.load(self.config)

    def commit(self, msg):
        git(self.src, "-c", "commit.gpgSign=false", "commit", "-qm", msg, "--allow-empty",
            env=self.env)

    def test_bundle_roundtrip(self):
        self.assertIsInstance(self.cfg, GitConfig)
        git(self.src, "branch", "other")
        git(self.src, "tag", "v1")
        before = git_archive.refs(self.src)
        result = git_archive.export(self.cfg, self.src)
        self.assertEqual(result["refs"], before)
        with git_archive.restore(self.cfg) as (copy, _):
            self.assertEqual(git_archive.refs(copy), before)
        self.assertEqual(git_archive.refs(self.src), before)
        with self.assertRaises(FileExistsError):
            git_archive.export(self.cfg, self.src)
        self.cfg.bundle.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum"):
            with git_archive.restore(self.cfg):
                self.fail("Corruption was not detected")

    def test_source_guards(self):
        for cfg in (replace(self.cfg, expected_commits=2), replace(self.cfg, expected_head="a"*40)):
            with self.assertRaises(ValueError):
                git_archive.export(cfg, self.src)
            self.assertFalse(cfg.bundle.exists())

    def test_invalid_source(self):
        raw = self.config.read_text()
        for value in ("https://token@example.org/demo", "ssh://git:token@example.org/x", "http://example.org"):
            self.config.write_text(raw.replace(self.cfg.repository, value))
            with self.assertRaises(ValueError):
                Config.load(self.config)

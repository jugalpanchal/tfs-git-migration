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

    def test_identity_mapping_must_be_deliberate(self):
        base = self.config.read_text().split("[authors.")[0]
        for invalid in ("authors = false", "[authors]", '[authors.old]\nname = "Incomplete"'):
            self.config.write_text(base + invalid)
            with self.assertRaises(ValueError):
                Config.load(self.config)
        self.config.write_text(base)
        self.assertEqual(Config.load(self.config).authors, {})

    def test_merge_tags_dates_and_fresh_clone(self):
        from tfs_git_migration import git_history
        git(self.src, "checkout", "-qb", "feature")
        self.commit("Feature")
        git(self.src, "checkout", "-q", "master")
        self.commit("Main")
        git(self.src, "merge", "--no-ff", "-m", "Merge", "feature", env=self.env)
        git(self.src, "tag", "latest")
        git(self.src, "tag", "-a", "v1", "-m", "Version 1", env=self.env)
        source = git_archive.export(self.cfg, self.src)
        target = self.cfg.target
        self.assertEqual(git_history.migrate(self.cfg, True)["commits"], 4)
        self.assertFalse(target.exists())
        result = git_history.migrate(self.cfg)
        self.assertEqual(result["verified_commits"], 4)
        self.assertEqual(git(target, "remote"), b"")
        self.assertEqual(git(target, "branch", "--show-current"), b"main\n")
        self.assertEqual(git(target, "log", "--format=%T %at %ct %s"),
                         git(self.src, "log", "--format=%T %at %ct %s"))
        self.assertEqual(git(target, "log", "--all", "--format=%an %ae %cn %ce"),
                         b"mapped new@example.org mapped new@example.org\n"*4)
        self.assertIn(b"1324000000 -0530", git(target, "cat-file", "commit", "HEAD"))
        self.assertIn(b"tagger mapped <new@example.org>", git(target, "cat-file", "tag", "v1"))
        self.assertEqual(git_archive.refs(self.src), source["refs"])
        clone = self.root / "clone"
        git(self.root, "clone", "-q", "--no-local", str(target), str(clone))
        self.assertEqual(git_history.verify(self.cfg, clone), result)
        git(clone, "tag", "unplanned")
        with self.assertRaisesRegex(ValueError, "Unexpected ref"):
            git_history.verify(self.cfg, clone)
        git(clone, "tag", "-d", "unplanned")
        git(clone, "update-ref", "refs/remotes/origin/main", "HEAD^")
        with self.assertRaisesRegex(ValueError, "different tip"):
            git_history.verify(self.cfg, clone)
        git(clone, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(clone, "tag", "-d", "v1")
        with self.assertRaisesRegex(ValueError, "missing ref"):
            git_history.verify(self.cfg, clone)

    def test_unmapped_and_unchanged(self):
        from tfs_git_migration import git_history
        original = git_archive.export(self.cfg, self.src)
        with self.assertRaisesRegex(ValueError, "Unmapped"):
            git_history.migrate(replace(self.cfg, authors={"another": {}}))
        cfg = replace(self.cfg, authors={}, default_branch=None)
        git_history.migrate(cfg)
        self.assertEqual(git_archive.refs(cfg.target), original["refs"])
        with self.assertRaises(FileExistsError):
            git_history.migrate(cfg)
        (cfg.archive / "mapping.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "mapping mismatch"):
            git_history.verify(cfg, cfg.target)

    def test_deleted_secret_and_external_content(self):
        from tfs_git_migration import git_history
        (self.src / "connection.config").write_bytes("Pwd=example-only;".encode("utf-16"))
        git(self.src, "add", "connection.config")
        self.commit("config")
        git(self.src, "rm", "-q", "connection.config")
        (self.src / "pointer").write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
        git(self.src, "add", "pointer")
        self.commit("remove config")
        git(self.src, "tag", "-a", "archived", "-m", "pwd=example-only", env=self.env)
        git_archive.export(self.cfg, self.src)
        result = git_history.migrate(self.cfg, True)
        self.assertEqual({entry[1] for entry in result["review"]},
                         {"connection.config", "tag metadata"})
        self.assertNotIn("example-only", (self.cfg.archive / "preflight.json").read_text())
        with self.assertRaisesRegex(ValueError, "LFS"):
            git_history.migrate(self.cfg)
        self.assertFalse(self.cfg.target.exists())

    def test_offline_cli(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import json
        from unittest.mock import patch
        from tfs_git_migration.cli import main

        def run(command, *flags):
            args = ["app", command, "--config", str(self.config), *flags]
            with patch("sys.argv", args), redirect_stdout(StringIO()) as output:
                self.assertEqual(main(), 0)
            return json.loads(output.getvalue())

        with patch("tfs_git_migration.cli.credentials", side_effect=AssertionError):
            info = run("inspect", "--source", str(self.src))
            self.assertEqual(info["commits"], 1)
            self.assertFalse(self.cfg.archive.exists())
            run("export", "--source", str(self.src))
            self.assertEqual(run("migrate", "--dry-run")["review"], [])
            self.assertFalse(self.cfg.target.exists())
            result = run("migrate")
            self.assertEqual(result, run("verify", "--repo", str(self.cfg.target)))

    def test_temporary_mirrors_are_removed_even_on_failure(self):
        before = git_archive.refs(self.src)
        with git_archive.mirror(self.src) as repo:
            self.assertTrue(repo.is_dir())
        self.assertFalse(repo.parent.exists())

        with self.assertRaisesRegex(RuntimeError, "interrupted review"):
            with git_archive.mirror(self.src) as repo:
                raise RuntimeError("interrupted review")
        self.assertFalse(repo.parent.exists())
        self.assertEqual(git_archive.refs(self.src), before)

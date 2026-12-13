from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tfs_git_migration import archive, cli


class ArchiveWriteTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.report = self.root / "report.json"
        self.other = self.root / "tmp-unrelated"
        self.other.write_bytes(b"keep")

    def test_failed_replace_preserves_report_and_allows_retry(self):
        self.report.write_bytes(b"previous")
        failure = PermissionError("replace failed")
        with patch.object(archive.os, "replace", side_effect=failure):
            with self.assertRaises(PermissionError) as raised:
                archive.save(self.report, {"new": True})
        self.assertIs(raised.exception, failure)
        self.assertEqual(self.report.read_bytes(), b"previous")
        self.assertEqual(self.other.read_bytes(), b"keep")
        self.assertEqual(set(self.root.iterdir()), {self.report, self.other})

        archive.save(self.report, {"new": True})
        self.assertEqual(archive.read(self.report), {"new": True})
        self.assertEqual(set(self.root.iterdir()), {self.report, self.other})

    def test_partial_write_leaves_no_new_file(self):
        temporary = tempfile.NamedTemporaryFile(dir=self.root, delete=False)
        write = temporary.write

        def fail_after_first_byte(data):
            write(data[:1])
            raise OSError("disk full")

        with patch.object(temporary, "write", side_effect=fail_after_first_byte):
            with patch.object(archive.tempfile, "NamedTemporaryFile", return_value=temporary):
                with self.assertRaisesRegex(OSError, "disk full"):
                    archive.write(self.report, b"new")
        self.assertTrue(temporary.closed)
        self.assertEqual(list(self.root.iterdir()), [self.other])

    def test_cleanup_error_does_not_hide_replace_error(self):
        failure = OSError("replace failed")
        with patch.object(archive.os, "replace", side_effect=failure):
            with patch.object(archive.os, "unlink", side_effect=PermissionError("delete denied")):
                with self.assertRaises(OSError) as raised:
                    archive.write(self.report, b"new")
        self.assertIs(raised.exception, failure)
        self.assertIn("delete denied", raised.exception.__notes__[0])

    def test_cli_reports_both_failures_and_the_leftover_path(self):
        def save_report(*args):
            archive.save(self.report, {"example": True})

        with (
            patch("sys.argv", ["app", "verify", "--config", "config.toml"]),
            patch.object(cli.Config, "load"),
            patch.object(cli, "verify", side_effect=save_report),
            patch.object(archive.os, "replace", side_effect=OSError("replace failed")),
            patch.object(archive.os, "unlink", side_effect=PermissionError("delete denied")),
            redirect_stderr(StringIO()) as errors,
        ):
            self.assertEqual(cli.main(), 1)
        leftover, = set(self.root.iterdir()) - {self.other}
        self.assertIn("Stopped: replace failed", errors.getvalue())
        self.assertIn(str(leftover), errors.getvalue())
        self.assertIn("delete denied", errors.getvalue())

    def test_interrupted_replace_cleans_up_and_propagates(self):
        with patch.object(archive.os, "replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                archive.write(self.report, b"interrupted")
        self.assertEqual(list(self.root.iterdir()), [self.other])

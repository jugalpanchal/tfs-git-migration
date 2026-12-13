import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import git_archive, git_history
from .archive import export, inspect
from .config import Config, GitConfig
from .migration import migrate, verify
from .tfvc import Client, credentials


def main():
    parser = argparse.ArgumentParser(description="Export TFVC or Git and verify a local Git migration")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "export", "migrate", "verify"):
        command = commands.add_parser(name)
        command.add_argument("--config", required=True, type=Path)
        if name in ("inspect", "export"):
            command.add_argument("--source", type=Path,
                                 help="Use an existing local Git mirror instead of the network")
        if name == "migrate":
            command.add_argument("--dry-run", action="store_true")
        if name == "verify":
            command.add_argument("--repo", type=Path)
    args = parser.parse_args()
    try:
        cfg = Config.load(args.config)
        if isinstance(cfg, GitConfig):
            if args.command in ("inspect", "export"):
                source = args.source.resolve(strict=True) if args.source else None
                action = git_archive.inspect if args.command == "inspect" else git_archive.export
                result = action(cfg, source)
            elif args.command == "migrate":
                result = git_history.migrate(cfg, args.dry_run)
            else:
                result = git_history.verify(cfg, args.repo or cfg.target)
            print(json.dumps(result, indent=2))
        elif args.command in ("inspect", "export"):
            if args.source:
                raise ValueError("--source requires a native Git configuration")
            client = Client(cfg, credentials())
            if args.command == "inspect":
                data = inspect(cfg, client)
                print("Changesets:", data["ids"])
                print("Branches:", len(data["branches"]), "Labels:", len(data["labels"]))
            else:
                export(cfg, client)
                print("Export complete")
        elif args.command == "migrate":
            print(json.dumps(migrate(cfg, args.dry_run), indent=2))
        else:
            print(json.dumps(verify(cfg, args.repo or cfg.target), indent=2))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, EOFError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):
            print(note, file=sys.stderr)
        return 1
    return 0

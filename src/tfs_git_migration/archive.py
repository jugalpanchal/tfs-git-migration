"""Content-addressed local export. TFVC paths are data, never local filenames."""
import base64
from hashlib import md5, sha256
import json
import os
import re
import tempfile
import unicodedata


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Close before replacing so the same-directory rename works on Windows too.
    temporary = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temporary:
            temporary.write(data)
        os.replace(temporary.name, path)
    except BaseException as error:
        # Clean up even on Ctrl+C, without masking the original failure.
        try:
            os.unlink(temporary.name)
        except FileNotFoundError:
            pass
        except OSError as cleanup_error:
            error.add_note(f"Could not remove temporary file {temporary.name}: {cleanup_error}")
        raise


def save(path, obj):
    write(path, (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode())


def read(path):
    return json.loads(path.read_bytes())


def relative(root, path):
    if not path.startswith(root + "/"):
        raise ValueError("Path outside selected root")
    name = path[len(root) + 1:]
    for part in name.split("/"):
        if (part.casefold().rstrip(" .") in ("", ".git", "git~1")
                or any(c in part for c in "\\:\0\r\n")):
            raise ValueError("Unsafe Git path")
    return name


def object_file(cfg, digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid SHA-256")
    return cfg.archive / "objects" / digest[:2] / digest[2:]


def content(cfg, digest):
    data = object_file(cfg, digest).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Archive checksum mismatch")
    return data


def inspect(cfg, client):
    path = cfg.archive / "inventory.json"
    inventory = client.inventory()
    if path.exists():
        prior = read(path)
        if prior["source"] != cfg.source or prior["ids"] != inventory["ids"]:
            raise ValueError("Archive belongs to another source or revision. Use a new archive")
    if path.exists() and (cfg.archive / "complete.json").exists():
        if prior != inventory:
            raise ValueError("Source metadata changed. Preserve the completed archive and use a new location")
        return prior
    save(path, inventory)
    return inventory


def version_key(item):
    # The recursive listing can omit hashValue. A path and TFVC version
    # identify an immutable file revision within this export.
    if item.get("version"):
        return (item["path"], item["version"], item.get("hashValue"))
    if item.get("hashValue"):
        return (item["path"], item["hashValue"])
    return None


def export(cfg, client):
    inventory = inspect(cfg, client)
    cache = {}
    snapshots = []
    changesets = inventory["changesets"]
    for index, change in enumerate(changesets, start=1):
        number = change["changesetId"]
        changed = {row["item"]["path"]: row["item"] for row in change.get("changes", [])
                   if row.get("item") and "delete" not in row.get("changeType", "").lower()}
        path = cfg.archive / "snapshots" / f"{number}.json"
        items = client.items(number)
        if not any(i["path"] == cfg.root and i.get("isFolder") for i in items):
            raise ValueError(f"Missing root in changeset {number}")
        files, folders, names = {}, [], set()
        if path.exists():
            old = read(path)
            if old["source"] != cfg.source or old["id"] != number:
                raise ValueError("Snapshot belongs to another source or revision")
            for entry in old["items"]:
                if entry.get("sha256") and version_key(entry):
                    cache[version_key(entry)] = entry["sha256"]
        for item in items:
            if item["path"] == cfg.root:
                continue
            name = relative(cfg.root, item["path"])
            key = unicodedata.normalize("NFC", name).casefold()
            if key in names:
                raise ValueError(f"Path collision in changeset {number}")
            names.add(key)
            if item.get("isFolder"):
                folders.append(name)
                continue
            detail = changed.get(item["path"], {})
            if detail.get("version") == item.get("version"):
                for key in ("hashValue", "size"):
                    if key in detail:
                        item.setdefault(key, detail[key])
            remote_hash = item.get("hashValue")
            revision = version_key(item)
            if revision and revision in cache:
                data = content(cfg, cache[revision])
            else:
                data = client.download(item["path"], number)
            if remote_hash:
                checksum = md5(data, usedforsecurity=False).digest()
                if base64.b64decode(remote_hash, validate=True) != checksum:
                    raise ValueError(f"Source hash mismatch at changeset {number}")
            if item.get("size") is not None and item["size"] != len(data):
                raise ValueError(f"Source size mismatch at changeset {number}")
            digest = sha256(data).hexdigest()
            dest = object_file(cfg, digest)
            if dest.exists():
                content(cfg, digest)
            else:
                write(dest, data)
            if revision:
                cache[revision] = digest
            item["sha256"] = files[name] = digest
        missing = set(changed) - {item["path"] for item in items}
        if missing:
            raise ValueError(f"Snapshot missing changed paths at C{number}")
        snapshot = {"source": cfg.source, "id": number, "files": files,
                    "folders": sorted(folders), "items": items}
        if path.exists() and read(path)["files"] != files:
            raise ValueError(f"Snapshot changed at changeset {number}")
        if path.exists() and (cfg.archive / "complete.json").exists():
            if read(path) != snapshot:
                raise ValueError("Completed snapshot metadata changed. Use a new archive")
        else:
            save(path, snapshot)
        snapshots.append(sha256(path.read_bytes()).hexdigest())
        print(f"[{index}/{len(changesets)}] C{number}: files={len(files)}, folders={len(folders)}",
              flush=True)
    if inventory["ids"] != client.history():
        raise ValueError("Source history changed during export")
    save(cfg.archive / "complete.json", {"inventory": sha256((cfg.archive / "inventory.json").read_bytes()).hexdigest(),
                                         "snapshots": snapshots})


def load_history(cfg):
    seal = read(cfg.archive / "complete.json")
    path = cfg.archive / "inventory.json"
    if sha256(path.read_bytes()).hexdigest() != seal["inventory"]:
        raise ValueError("Inventory changed since export")
    inv = read(path)
    ids = inv["ids"]
    if inv["source"] != cfg.source or not ids or ids != sorted(set(ids)):
        raise ValueError("Invalid archive source or ordering")
    if cfg.expected and tuple(ids) != cfg.expected:
        raise ValueError("History does not match expected changesets")
    history = []
    for number, change, checksum in zip(ids, inv["changesets"], seal["snapshots"], strict=True):
        path = cfg.archive / "snapshots" / f"{number}.json"
        if sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Corrupt snapshot at C{number}")
        snap = read(path)
        if change["changesetId"] != number or snap["id"] != number or snap["source"] != cfg.source:
            raise ValueError("Snapshot metadata mismatch")
        for name in snap["files"]:
            relative(cfg.root, cfg.root + "/" + name)
        history.append((change, snap))
    return inv, history

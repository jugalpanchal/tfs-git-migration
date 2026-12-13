"""HTTPS GET requests only. Credentials never go in URLs, files or logs."""
import base64
import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def credentials():
    bearer = os.environ.pop("TFVC_BEARER", "")
    if bearer:
        return "Bearer " + bearer
    token = os.environ.pop("TFVC_PAT", "")
    token_path = os.environ.pop("TFVC_PAT_FILE", "")
    if not token and token_path:
        path = Path(token_path)
        if not path.is_file() or path.is_symlink() or (os.name == "posix" and path.stat().st_mode & 0o077):
            raise ValueError("Use a private token file readable only by its owner")
        token = path.read_text(encoding="utf-8").strip()
    if not token:
        if not sys.stdin.isatty():
            raise ValueError("Use an interactive terminal or set TFVC_PAT or TFVC_BEARER")
        token = getpass.getpass("Azure DevOps Code Read PAT (hidden): ").strip()
    if not token:
        raise ValueError("Missing token")
    return "Basic " + base64.b64encode((":" + token).encode()).decode()


class Client:
    def __init__(self, config, auth):
        self.config = config
        self.opener = build_opener(NoRedirect())
        self._auth = auth

    def get(self, resource, params, *, binary=False, scoped=True):
        data, token = self._request(resource, params, binary=binary, scoped=scoped)
        if token:
            raise ValueError(f"Partial {resource} result. Refusing incomplete export")
        return data

    def _request(self, resource, params, *, binary=False, scoped=True):
        cfg = self.config
        project = "/" + quote(cfg.project, safe="") if scoped else ""
        query = urlencode({**params, "api-version": cfg.api})
        url = f"{cfg.collection}{project}/_apis/tfvc/{resource}?{query}"
        request = Request(url, headers={
            "Accept": "application/octet-stream" if binary else "application/json",
            "Authorization": self._auth, "X-TFS-FedAuthRedirect": "Suppress",
        }, method="GET")
        for attempt in range(4):
            try:
                with self.opener.open(request, timeout=90) as response:
                    if response.status != 200:
                        raise ValueError("Incomplete response from TFVC")
                    token = response.headers.get("X-MS-ContinuationToken")
                    kind = response.headers.get_content_type()
                    if binary:
                        if kind != "application/octet-stream" and not response.headers.get("Content-Disposition"):
                            raise ValueError("Expected a file download from TFVC")
                        return response.read(), token
                    if kind != "application/json":
                        raise ValueError("Expected JSON from TFVC. Check the URL and token")
                    return json.load(response), token
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise ValueError(f"TFVC {resource} returned HTTP {exc.code}. Check URL, access and scope") from None
                time.sleep(2 ** attempt)

    def pages(self, resource, params, *, scoped=True):
        limit = 100
        offset = 0
        token = None
        seen_tokens = set()
        seen_rows = set()
        while True:
            # An offset alongside a cursor can skip changes on subsequent pages.
            position = {"continuationToken": token} if token else {"$skip": offset}
            result, next_token = self._request(
                resource, {**params, "$top": limit, **position}, scoped=scoped
            )
            rows = result["value"]
            if not isinstance(rows, list) or result.get("count", len(rows)) != len(rows):
                raise ValueError(f"TFVC {resource} page count mismatch")
            if not rows and (token or next_token):
                raise ValueError(f"TFVC {resource} returned an empty continuation page")
            if next_token:
                if next_token in seen_tokens:
                    raise ValueError(f"TFVC {resource} repeated continuation token")
                seen_tokens.add(next_token)
            for row in rows:
                digest = sha256(json.dumps(row, sort_keys=True).encode()).digest()
                if digest in seen_rows:
                    raise ValueError(f"TFVC {resource} returned duplicate rows")
                seen_rows.add(digest)
                yield row
            offset += len(rows)
            # Once the server switches to cursors, a missing header ends the
            # chain, even when the final page happens to be exactly full.
            if not next_token and (token or len(rows) < limit):
                return
            token = next_token

    def history(self):
        params = {"searchCriteria.itemPath": self.config.root, "maxCommentLength": 65536}
        rows = list(self.pages("changesets", params))
        ids = sorted(row["changesetId"] for row in rows)
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Missing or duplicate changesets")
        if self.config.expected and tuple(ids) != self.config.expected:
            raise ValueError(f"Unexpected changeset list {ids}. Compare with source history")
        return ids

    def inventory(self):
        ids = self.history()
        result = {"source": self.config.source, "ids": ids, "changesets": [],
                  "branches": self.get("branches", {"includeDeleted": "true"})["value"],
                  "labels": list(self.pages("labels", {"requestData.labelScope": self.config.root}))}
        for number in ids:
            data = self.get(f"changesets/{number}", {"includeDetails": "true",
                            "includeWorkItems": "true", "maxCommentLength": 65536})
            if data["changesetId"] != number or data.get("commentTruncated"):
                raise ValueError(f"Incomplete changeset {number}")
            data["changes"] = list(self.pages(f"changesets/{number}/changes", {}, scoped=False))
            for change in data["changes"]:
                path = change["item"]["path"]
                if path != self.config.root and not path.startswith(self.config.root + "/"):
                    raise ValueError(f"Changeset {number} crosses the selected root. Review scope")
            result["changesets"].append(data)
        return result

    def items(self, number):
        return self.get("items", {"scopePath": self.config.root, "recursionLevel": "Full",
                                  "versionDescriptor.versionType": "changeset",
                                  "versionDescriptor.version": number})["value"]

    def download(self, path, number):
        return self.get("items", {"path": path, "download": "true",
                                  "versionDescriptor.versionType": "changeset",
                                  "versionDescriptor.version": number}, binary=True)

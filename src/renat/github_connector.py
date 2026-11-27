"""GET-only GitHub client for the Sprites GitHub connector gateway (spec §8).

Inside an authorised discovery Sprite the gateway injects credentials; this code never sees a
token. Mode "public-api" (unauthenticated api.github.com) exists for local development only
and is always labelled as NOT connector evidence.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

GATEWAY_DEFAULT = "https://api.sprites.dev/v1/gateway/github"
PUBLIC_API = "https://api.github.com"
NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")

# Read-only route templates RENAT may call. Anything else is rejected before a request.
ALLOWED_ROUTES = [
    re.compile(r"^/user/repos$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)/commits/(?P<ref>[A-Za-z0-9._/-]{1,200})$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)/contents/(?P<p>[A-Za-z0-9._/-]{0,300})$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)/readme$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)/languages$"),
    re.compile(r"^/repos/(?P<o>[^/]+)/(?P<r>[^/]+)/git/trees/(?P<sha>[0-9a-f]{40})$"),
]
ALLOWED_QUERY = {"per_page", "page", "ref", "recursive", "type", "sort", "affiliation", "visibility"}


class ConnectorRejected(ValueError):
    """Request refused at the application boundary (never sent)."""


class ConnectorError(RuntimeError):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


@dataclass
class GitHubConnector:
    allowlist: set = field(default_factory=set)   # lower-case "owner/repo"
    mode: str = "gateway"                         # gateway | public-api
    base: str = GATEWAY_DEFAULT
    timeout: int = 20
    max_pages: int = 3
    log: list = field(default_factory=list)       # sanitized request records (status, category, time)

    @property
    def is_connector(self) -> bool:
        return self.mode == "gateway"

    def validate(self, method: str, path: str, query: dict | None = None) -> str:
        if method != "GET":
            raise ConnectorRejected(f"method {method} not permitted (GET only)")
        if not path.startswith("/") or "//" in path or "\\" in path:
            raise ConnectorRejected(f"malformed path: {path!r}")
        if "%" in path or "?" in path or "#" in path:
            raise ConnectorRejected("encoded characters, query or fragment not allowed in path")
        if any(seg in (".", "..") for seg in path.split("/")):
            raise ConnectorRejected("path traversal not allowed")
        route = None
        for pat in ALLOWED_ROUTES:
            m = pat.match(path)
            if m:
                route = m
                break
        if route is None:
            raise ConnectorRejected(f"route not in read-only allowlist: {path}")
        gd = route.groupdict()
        if "o" in gd:
            full = f"{gd['o']}/{gd['r']}".lower()
            if full not in self.allowlist:
                raise ConnectorRejected(f"repository not approved: {full}")
        for k, v in (query or {}).items():
            if k not in ALLOWED_QUERY or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", str(v)):
                raise ConnectorRejected(f"query parameter not allowed: {k}")
        return path

    def get(self, path: str, query: dict | None = None, category: str = "metadata"):
        self.validate("GET", path, query)
        base = self.base if self.mode == "gateway" else PUBLIC_API
        url = base.rstrip("/") + path + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, method="GET", headers={
            "Accept": "application/vnd.github+json", "User-Agent": "renat/0.1"})

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None  # never follow redirects to arbitrary hosts
        opener = urllib.request.build_opener(NoRedirect)
        t0 = time.time()
        rec = {"category": category, "route": _route_label(path), "mode": self.mode,
               "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                body = resp.read(5 * 1024 * 1024)
                rec.update(status=resp.status, ms=int((time.time() - t0) * 1000))
                self.log.append(rec)
                link = resp.headers.get("Link", "")
                return json.loads(body), link
        except urllib.error.HTTPError as e:
            rec.update(status=e.code, ms=int((time.time() - t0) * 1000))
            remaining = e.headers.get("X-RateLimit-Remaining") if e.headers else None
            if remaining == "0":
                rec["rate_limited"] = True
            self.log.append(rec)
            raise ConnectorError(f"GitHub GET {rec['route']} -> HTTP {e.code}", e.code) from None
        except (urllib.error.URLError, TimeoutError) as e:
            rec.update(status=None, error=type(e).__name__)
            self.log.append(rec)
            raise ConnectorError(f"GitHub GET {rec['route']} failed: {e}") from None

    def repo(self, full_name: str) -> dict:
        if not NAME_RE.match(full_name):
            raise ConnectorRejected(f"invalid repository name {full_name!r}")
        data, _ = self.get(f"/repos/{full_name}", category="repo-metadata")
        if data.get("full_name", "").lower() != full_name.lower():
            # Redirect/rename: requires reapproval (spec §8).
            raise ConnectorRejected(f"repository identity changed ({data.get('full_name')}); reapproval needed")
        return data

    def commit(self, full_name: str, ref: str) -> dict:
        data, _ = self.get(f"/repos/{full_name}/commits/{ref}", category="commit")
        return data

    def list_user_repos(self) -> list:
        """Paginated, bounded listing; anything not allowlisted is discarded immediately."""
        kept, page = [], 1
        while page <= self.max_pages:
            data, link = self.get("/user/repos", {"per_page": 100, "page": page, "sort": "pushed"},
                                  category="repo-list")
            for r in data:
                if r.get("full_name", "").lower() in self.allowlist:
                    kept.append(r)
            if 'rel="next"' not in link:
                break
            page += 1
        return kept


    def tree(self, full_name: str, sha: str) -> list:
        """Recursive git tree at an exact commit: [(path, mode, type, blob_sha)] for independent source comparison."""
        commit, _ = self.get(f"/repos/{full_name}/commits/{sha}", category="commit")
        tree_sha = ((commit.get("commit") or {}).get("tree") or {}).get("sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", tree_sha):
            raise ConnectorError("commit response has no tree sha")
        data, _ = self.get(f"/repos/{full_name}/git/trees/{tree_sha}", {"recursive": "1"}, category="tree")
        if data.get("truncated"):
            raise ConnectorError("tree listing truncated; repository too large for P0")
        return [(t["path"], t["mode"], t["type"], t["sha"]) for t in data.get("tree", [])]


GATEWAY_LIST = "https://api.sprites.dev/v1/gateway/list"
CONN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def resolve_gateway_base(base: str | None, connection_id: str | None = None, timeout: int = 20) -> tuple[str, dict]:
    """Return (gateway_base_url, info). The gateway URL needs the connection id
    (https://api.sprites.dev/v1/gateway/github/<connection_id>); if it is not given, it is discovered from
    the Sprite-identity-authenticated gateway list endpoint. No token is involved; only ids are returned."""
    base = (base or GATEWAY_DEFAULT).rstrip("/")
    if base != GATEWAY_DEFAULT:
        cid = base[len(GATEWAY_DEFAULT) + 1:] if base.startswith(GATEWAY_DEFAULT + "/") else ""
        if not CONN_ID_RE.fullmatch(cid):
            raise ConnectorRejected("gateway base must be https://api.sprites.dev/v1/gateway/github/<connection_id>")
        return base, {"connection_id": cid, "source": "configured"}
    req = urllib.request.Request(GATEWAY_LIST, method="GET", headers={"User-Agent": "renat/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(1024 * 1024))
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ConnectorError(f"gateway list unavailable from this Sprite: {type(e).__name__}") from None
    conns = [c for c in data.get("connections", []) if c.get("provider") == "github"]
    if connection_id:
        conns = [c for c in conns if c.get("id") == connection_id]
    if not conns:
        raise ConnectorError("no GitHub connector is granted to this Sprite (check the connector access policy)", 404)
    if len(conns) > 1:
        raise ConnectorRejected("several GitHub connectors are granted; set RENAT_GITHUB_CONNECTION to one id")
    c = conns[0]
    cid = c.get("id", "")
    gb = (c.get("gateway_base_url") or "").rstrip("/")
    if not CONN_ID_RE.fullmatch(cid) or gb != f"{GATEWAY_DEFAULT}/{cid}":
        raise ConnectorRejected("unexpected gateway base URL from gateway list; refusing")
    return gb, {"connection_id": cid, "source": "gateway-list", "account": c.get("provider_account_name"),
                "scopes": c.get("scopes"), "access_policy": c.get("access_policy")}


def _route_label(path: str) -> str:
    parts = path.split("/")
    if len(parts) > 3 and parts[1] == "repos":
        parts[2], parts[3] = "{owner}", "{repo}"
    return "/".join(parts[:6])

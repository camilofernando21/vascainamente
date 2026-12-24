"""Avisos ao dono do site por issue do GitHub, que chega por e-mail e no aplicativo do GitHub.

Só biblioteca padrão. Precisa de GITHUB_TOKEN (com permissão de issues) e GITHUB_REPOSITORY, que o GitHub Actions dá.
"""

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.github.com"


def available() -> bool:
    return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))


def call(method: str, path: str, data: dict | None = None, raw: bool = False):
    url = f"{API}/repos/{os.environ['GITHUB_REPOSITORY']}{path}"
    req = urllib.request.Request(url, method=method, data=json.dumps(data).encode("utf-8") if data is not None else None)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    # unredirected: os logs redirecionam para outro servidor, que não pode receber o token
    req.add_unredirected_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    return body.decode("utf-8", "replace") if raw else (json.loads(body) if body else None)


def owner() -> str:
    return os.environ["GITHUB_REPOSITORY"].split("/")[0]


def recent(label: str, days: int = 7) -> list:
    """As abertas e as fechadas há pouco."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _list({"state": "all", "labels": label, "since": since, "per_page": 100})


def open_issues(label: str) -> list:
    return _list({"state": "open", "labels": label, "per_page": 100})


def _list(params: dict) -> list:
    """Só as abertas pelo próprio robô: o repositório é público e qualquer pessoa pode abrir uma."""
    query = urllib.parse.urlencode(params)
    return [i for i in call("GET", f"/issues?{query}") if i["user"]["login"] == "github-actions[bot]" and "pull_request" not in i]


def create(title: str, body: str, label: str) -> dict:
    # a menção e a designação garantem o e-mail mesmo para quem não acompanha o repositório
    return call("POST", "/issues", {"title": title, "body": f"@{owner()}\n\n{body}", "labels": [label], "assignees": [owner()]})


def comment(number: int, body: str) -> None:
    call("POST", f"/issues/{number}/comments", {"body": body})


def close(number: int, reason: str = "completed") -> None:
    call("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": reason})

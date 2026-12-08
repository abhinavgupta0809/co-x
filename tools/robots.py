"""A small robots.txt check that understands * wildcards and $ (the stdlib one doesn't)."""

import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

USER_AGENT = "Mozilla/5.0 (compatible; news-capture/1.0)"


def _pattern(path: str) -> re.Pattern:
    end = path.endswith("$")
    body = re.escape(path.rstrip("$")).replace(r"\*", ".*")
    return re.compile("^" + body + ("$" if end else ""))


def allowed(url: str, robots_text: str) -> bool:
    """True unless the `User-agent: *` group disallows the URL (longest rule wins, Allow wins ties)."""
    parts = urlsplit(url)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    in_star, rules = False, []
    for raw in robots_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            in_star = value == "*"
        elif in_star and key in ("allow", "disallow") and value:
            rules.append((key, value))
    best = None
    for key, value in rules:
        if _pattern(value).match(target):
            if best is None or len(value) > len(best[1]) or (len(value) == len(best[1]) and key == "allow"):
                best = (key, value)
    return best is None or best[0] == "allow"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: robots.txt was checked for the URL we asked for, not for wherever it points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} refused", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch(url: str, timeout: int = 30) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _OPENER.open(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def check(url: str) -> bool:
    parts = urlsplit(url)
    return allowed(url, fetch(f"{parts.scheme}://{parts.netloc}/robots.txt"))

"""Developer and social profiles: one handle (or URL for website/blog) per network.

normalize(network, raw) accepts what people paste (a handle, @handle or a profile URL) and
returns the canonical handle, or raises ValueError. link(network, handle) builds the profile
URL from the handle ourselves, so a stored value can never smuggle in another site or scheme.
Nothing here touches the network.
"""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit

HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")
CTRL_RE = re.compile(r"[\x00-\x20\x7f]")
MAX_LEN = 500


# The contacts app's tables and word lists (networks, labels, import columns): data, not code.
VOCAB = json.loads(Path(__file__).with_name("vocab.json").read_text())


class Net:
    def __init__(self, label, template=None, hosts=(), pattern=r"[A-Za-z0-9_.-]{1,64}", path=0, query=None,
                 kind="handle", group="dev"):
        self.label, self.template, self.hosts, self.kind, self.group = label, template, tuple(hosts), kind, group
        self.pattern = re.compile(pattern)
        self.path, self.query = path, query  # where the handle sits in a profile URL


# Order is display order.
NETWORKS = {key: Net(**spec) for key, spec in VOCAB["networks"].items()}
ALIASES = VOCAB["network_aliases"]


def network_key(label):
    """'GitHub' / 'github' / 'X' -> 'github' / 'twitter'; '' if it isn't a known network."""
    k = (label or "").strip().lower()
    if k in NETWORKS:
        return k
    if k in ALIASES:
        return ALIASES[k]
    for key, net in NETWORKS.items():
        if net.label.lower() == k:
            return key
    return ""


def clean_url(raw):
    """An http(s) URL with a real host and no credentials; adds https:// to bare domains."""
    raw = (raw or "").strip()
    if not raw or len(raw) > MAX_LEN or CTRL_RE.search(raw):
        raise ValueError("Enter a valid web address")
    if "://" not in raw:
        if ":" in raw.split("/", 1)[0] and not re.match(r"^[a-z0-9.-]+:\d+(/|$)", raw, re.I):
            raise ValueError("Only http and https links are allowed")
        raw = "https://" + raw
    try:
        u = urlsplit(raw)
        port = u.port
    except ValueError:
        raise ValueError("Enter a valid web address") from None
    if u.scheme.lower() not in ("http", "https"):
        raise ValueError("Only http and https links are allowed")
    if u.username is not None or u.password is not None:
        raise ValueError("Links can't contain a username or password")
    host = (u.hostname or "").rstrip(".")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError("Enter a valid web address") from None
    if not (HOST_RE.match(host) or host == "localhost" or re.match(r"^\d{1,3}(\.\d{1,3}){3}$", host)):
        raise ValueError("Enter a valid web address")
    netloc = host + (f":{port}" if port else "")
    return urlunsplit((u.scheme.lower(), netloc, u.path or "", u.query, u.fragment))


def _host_ok(net, host):
    for h in net.hosts:
        if host == h or host.endswith("." + h) or (h.endswith(".google") and host.startswith(h + ".")) \
                or (h == "scholar.google" and host.startswith("scholar.google.")):
            return True
    return False


def _from_url(key, net, raw):
    url = clean_url(raw)
    u = urlsplit(url)
    host = u.hostname or ""
    segs = [s for s in u.path.split("/") if s]
    if key == "mastodon":
        if len(segs) == 1 and segs[0].startswith("@"):
            return f"{segs[0][1:]}@{host}"
        raise ValueError("Use a Mastodon address like user@instance.social or https://instance.social/@user")
    if not _host_ok(net, host):
        raise ValueError(f"That isn't a {net.label} link")
    if key == "matrix":
        return u.fragment.lstrip("/")
    if net.query:
        return (parse_qs(u.query).get(net.query) or [""])[0]
    p = net.path
    if p == "linkedin":
        return "/".join(segs[:2]) if len(segs) >= 2 else ""
    if p == "stackoverflow":
        return "/".join(segs[1:3]) if len(segs) >= 2 and segs[0] == "users" else ""
    if p == "leetcode":
        return segs[1] if len(segs) >= 2 and segs[0] == "u" else (segs[0] if segs else "")
    if p in ("at", "tilde"):
        return segs[0][1:] if segs and segs[0][:1] in "@~" else ""
    if p == "sourcehut":
        return segs[0] if segs else ""
    if isinstance(p, int):
        return segs[p] if len(segs) > p else ""
    return segs[0] if segs else ""


def _looks_like_url(raw, net):
    low = raw.lower()
    if "://" in low or (not net.hosts and "/" in low):
        return True
    first = low.split("/", 1)[0]
    if first.startswith("www."):
        return True
    return "/" in low and any(first == h or first.endswith("." + h) or first.startswith(h + ".") for h in net.hosts)


def normalize(key, raw):
    net = NETWORKS.get(key)
    if net is None:
        raise ValueError(f"Unknown profile type: {key}")
    raw = (raw or "").strip()
    if not raw or len(raw) > MAX_LEN:
        raise ValueError(f"Enter a {net.label} handle or link")
    if net.kind == "url":
        return clean_url(raw)
    if _looks_like_url(raw, net):
        h = _from_url(key, net, raw)
    else:
        h = raw
        if key == "mastodon":
            h = h.lstrip("@")
            if "@" in h:
                user, _, inst = h.rpartition("@")
                h = f"{user}@{inst.lower()}"
        elif key == "matrix":
            h = ("@" + h.lstrip("@")).lower() if ":" in h else h
        elif key == "linkedin":
            h = h.strip("/")
            if "/" not in h:
                h = "in/" + h
        elif key == "sourcehut":
            h = "~" + h.lstrip("~")
        elif key == "bluesky":
            h = h.lstrip("@").lower()
            if "." not in h and not h.startswith("did:"):
                h += ".bsky.social"
        elif key == "signal" and h.startswith("+"):
            h = "+" + re.sub(r"[\s().-]", "", h[1:])
        elif key not in ("discord",):
            h = h.lstrip("@~")
    if key == "linkedin":
        h = h.rstrip("/")
    if not net.pattern.fullmatch(h):
        raise ValueError(f"That doesn't look like a {net.label} handle")
    if key == "orcid" and not _orcid_ok(h):
        raise ValueError("That ORCID iD's check digit is wrong")
    return h


def _orcid_ok(h):
    digits = h.replace("-", "")
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    return digits[-1] == ("X" if check == 10 else str(check))


def link(key, handle):
    """Canonical profile URL for a normalised handle (None if the network has no public profile URL)."""
    net = NETWORKS.get(key)
    if net is None or not handle:
        return None
    if net.kind == "url":
        return handle
    if key == "mastodon":
        user, _, inst = handle.rpartition("@")
        return f"https://{inst}/@{quote(user)}"
    if key == "discord":
        return f"https://discord.com/users/{handle}" if handle.isdigit() else None
    if key == "signal":
        return f"https://signal.me/#p/{handle}" if handle.startswith("+") else None
    return net.template.format(h=quote(handle, safe="/@:~+=."))


def links(profiles):
    out = []
    for key, net in NETWORKS.items():
        h = (profiles or {}).get(key)
        if h:
            out.append({"network": key, "label": net.label, "handle": h, "url": link(key, h)})
    return out


def classify_url(url, label=""):
    """Imported URL -> (network, handle), trying the label first; ("", clean_url) if it's just a link."""
    hint = network_key(label)
    if hint:
        try:
            return hint, normalize(hint, url)
        except ValueError:
            pass
    clean = clean_url(url)
    host = urlsplit(clean).hostname or ""
    for key, net in NETWORKS.items():
        if net.hosts and _host_ok(net, host):
            try:
                return key, normalize(key, clean)
            except ValueError:
                break
    else:
        try:
            return "mastodon", normalize("mastodon", clean)
        except ValueError:
            pass
    return "", clean

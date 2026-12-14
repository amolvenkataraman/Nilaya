"""Who is the same person? Match keys and name agreement for the import (and the duplicate finder's keys).

A shared email, phone or GitHub/LinkedIn/GitLab handle links two people only when their names agree: the same last
name and the same first name or its initial, where both have that part (someone without a name agrees with anyone).
An email or handle with agreeing names is a sure match. A phone, or any key with disagreeing names, makes only a
possible duplicate, which the import preview shows unticked. A key that the file, or the address book, gives to
people whose names disagree (a household's landline, a family email) is shared: it links only people with the very
same name. The same name with any key is a sure match. Key kinds, which kinds are sure and the reasons shown are in
vocab.json.
"""

import unicodedata

from . import records as R
from .profiles import VOCAB

NETWORKS, SURE, REASONS = VOCAB["match_networks"], frozenset(VOCAB["match_sure_kinds"]), VOCAB["duplicate_reasons"]
DIFFERENT_NAME = VOCAB["match_different_name"]
MATCH_NAME_FIELDS = ("first_name", "last_name", "display_name", "nickname")


def keys(emails, phones, profs):
    out = {"e:" + e["value"].lower() for e in emails}
    out |= {"p:" + k for k in (R.phone_key(p["value"]) for p in phones) if k}
    out |= {f"{n}:{profs[n].lower()}" for n in NETWORKS if profs.get(n)}
    return out


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if c.isalnum())


def name_of(x):
    """(first word of the first name, last name), case, accents and punctuation folded, of an import record or a
    Contact. Without either it falls back on the display name, then the nickname ('Mom' is a first name)."""
    first, last, display, nick = ((x.get(f) if isinstance(x, dict) else getattr(x, f)) or "" for f in MATCH_NAME_FIELDS)
    if not (first.strip() or last.strip()):
        words = (display.strip() or nick).split()
        first, last = (words[0], words[-1] if len(words) > 1 else "") if words else ("", "")
    return _norm((first.split() or [""])[0]), _norm(last)


def agree(a, b):
    (f1, l1), (f2, l2) = a, b
    return (not (l1 and l2) or l1 == l2) and \
        (not (f1 and f2) or f1 == f2 or (min(len(f1), len(f2)) == 1 and f1[0] == f2[0]))


def shared(holders):
    """Keys held by people whose names disagree, from (keys, name) pairs."""
    names, out = {}, set()
    for ks, nm in holders:
        for k in ks - out:
            seen = names.setdefault(k, [])
            if not all(agree(nm, o) for o in seen):
                out.add(k)
                del names[k]
            elif nm not in seen:
                seen.append(nm)
    return out


def links(ks, nm, shared_keys):
    """The keys that can link someone with keys `ks` and name `nm`: a shared key only together with the name."""
    named = "|".join(nm) if any(nm) else ""
    return {f"{k}#{named}" if k in shared_keys else k for k in ks if named or k not in shared_keys}


def best(ks, nm, holders, names):
    """The best match for someone with link keys `ks` and name `nm` among `holders` (key -> indexes into `names`):
    (index, sure, reason) or None. Sure beats possible, then emails and handles beat phones, then the lower index."""
    options = []
    for k in ks:
        for h in holders.get(k, ()):
            sure = (any(nm) and nm == names[h]) or (k.split(":", 1)[0] in SURE and agree(nm, names[h]))
            options.append((not sure, k.startswith("p:"), h, k))
    if not options:
        return None
    possible, _, h, k = min(options)
    reason = REASONS[k.split(":", 1)[0]]
    return h, not possible, reason if agree(nm, names[h]) else f"{reason}, {DIFFERENT_NAME}"

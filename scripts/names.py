"""
Varsha: compare place names. Telugu names are written in many ways in Latin letters, and every file uses its own.

Text only, so that checks such as scripts/prove_data.py need no map libraries.
"""

from __future__ import annotations

import difflib
import re


def norm(s) -> str:
    return re.sub(r"[^a-z]", "", str(s).lower())


def key(s) -> str:
    """Rough phonetic key: Telugu names are romanised in many ways."""
    s = norm(re.sub(r"\(.*?\)", "", str(s)))
    for a, b in (("ee", "i"), ("oo", "u"), ("sh", "s"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("gh", "g"),
                 ("kh", "k"), ("ph", "p"), ("ch", "c"), ("w", "v"), ("y", "i"), ("z", "j")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


_TE = dict(zip("అఆఇఈఉఊఋఎఏఐఒఓఔకఖగఘఙచఛజఝఞటఠడఢణతథదధనపఫబభమయరఱలళవశషసహంః",
               ["a", "a", "i", "i", "u", "u", "ru", "e", "e", "ai", "o", "o", "au", "k", "kh", "g", "gh", "n", "ch", "chh", "j",
                "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "r", "l",
                "l", "v", "sh", "sh", "s", "h", "m", "h"]))
_TE_SIGN = dict(zip("ాిీుూృెేైొోౌ", ["a", "i", "i", "u", "u", "ru", "e", "e", "ai", "o", "o", "au"]))


def romanise(te: str) -> str:
    """Rough Latin spelling of a Telugu name, only used to check it belongs to the English one."""
    out = []
    for i, ch in enumerate(te):
        if ch in _TE_SIGN:
            out.append(_TE_SIGN[ch])
        elif ch in _TE:
            nxt = te[i + 1] if i + 1 < len(te) else ""
            consonant = "క" <= ch <= "హ"
            out.append(_TE[ch] + ("a" if consonant and nxt not in _TE_SIGN and nxt != "్" else ""))
    return "".join(out)

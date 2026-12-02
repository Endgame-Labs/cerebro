"""A Salesforce id in the 18-character form, which every connector that issues one as a key gives it in.

A 15-character id tells two records apart by letter case alone, and a key matches in any case, so a key holds the
18-character form, whose last three characters spell the case of the first fifteen.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["id18"]

_ID = re.compile(r"^[A-Za-z0-9]{15}([A-Za-z0-9]{3})?$")
_SUFFIX = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"


def id18(text: Any) -> str:
    """The 18-character form of a Salesforce id, or "" for anything that is not one."""
    text = str(text or "").strip()
    if not _ID.match(text):
        return ""
    if len(text) == 18:
        return text
    suffix = ""
    for chunk in range(3):
        bits = sum(1 << i for i in range(5) if text[chunk * 5 + i].isupper())
        suffix += _SUFFIX[bits]
    return text + suffix

"""What the log says about an exception: its kind and where it happened, never its text."""
from __future__ import annotations

import os
import traceback


def where(e: BaseException) -> str:
    """"ValueError at app.py:12 > http.py:51", for a chained one ", after …" with the one before it. File names without
    their folder."""
    said, seen = [], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        said.append("%s at %s" % (type(e).__name__, " > ".join(
            "%s:%s" % (os.path.basename(f.f_code.co_filename), line)
            for f, line in traceback.walk_tb(e.__traceback__)) or "?"))
        e = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
    return ", after ".join(said)

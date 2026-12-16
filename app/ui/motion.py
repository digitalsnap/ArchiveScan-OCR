"""Movement, used sparingly: the loupe glides to another record, and nothing else moves.

Nothing moves for actions repeated from the keyboard, and nothing moves at all when Windows'
"Show animations" setting is off (Ease of Access, and many slow office PCs).
"""

from __future__ import annotations

import ctypes
import sys

GLIDE_MS = 260
_SPI_GETCLIENTAREAANIMATION = 0x1042


def allowed() -> bool:
    """True when Windows is set to show animations."""
    if sys.platform != "win32":
        return True
    on = ctypes.c_int(1)
    ok = ctypes.windll.user32.SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0,
                                                    ctypes.byref(on), 0)
    return bool(on.value) if ok else True

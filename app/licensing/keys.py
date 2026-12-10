"""Public keys whose licences this program accepts, by key number.

Only public keys belong here: they can check a signature but cannot make one. The private
key stays on the owner's PC, outside this repository (``tools/licence_tool.py keygen``).

To replace a key that may have leaked: make a new one with the next number, add it here,
release, and remove the old number in a later release once its licences have been renewed.
"""

from __future__ import annotations

# key number -> public key, 64 hex digits. Empty until the owner runs
# ``python tools/licence_tool.py keygen``; until then every copy runs on its trial.
TRUSTED_KEYS: dict[int, str] = {}


def trusted_keys() -> dict[int, bytes]:
    """The trusted public keys as bytes."""
    return {number: bytes.fromhex(key) for number, key in TRUSTED_KEYS.items()}

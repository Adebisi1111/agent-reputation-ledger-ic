"""Generate a 1.x-loadable copy of the contract for local tests.

The chain (Studio Next 61997) runs the 2.x runner and needs
`gl.contract.Contract` plus `genlayer.storage`. The runner gltest has locally is
1.x and accepts the star-import form with `gl.Contract`. Keep the chain source
canonical and rewrite the three 2.x-only constructs for the local copy, rather
than committing a second source that can drift.
"""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "contracts" / "agent_reputation_ledger_v2.py"
LOCAL = SRC.parent / "_local_pin_ledger.py"
LOCAL_PIN = "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6"

CHAIN_IMPORTS = (
    "import genlayer as gl\n"
    "from genlayer import u256\n"
    "from genlayer.storage import TreeMap\n"
    "from genlayer.storage import allow as allow_storage"
)


def build_local_copy() -> Path:
    src = re.sub(r"py-genlayer:[a-z0-9]+", LOCAL_PIN, SRC.read_text(), count=1)
    src = src.replace("gl.contract.Contract", "gl.Contract")
    src = src.replace(CHAIN_IMPORTS, "from genlayer import *")
    LOCAL.write_text(src)
    return LOCAL

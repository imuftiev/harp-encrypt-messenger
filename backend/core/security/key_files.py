"""Atomic creation of private key files without replacing existing keys."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_key_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            path.hardlink_to(temp_path)
        finally:
            temp_path.unlink(missing_ok=True)

"""Fixture root for odesk tests.

The saved EOD data (~700 small CSVs) ships as one archive, tests/fixtures/odesk/data.tar.gz,
and is unpacked once per archive version into the system temp dir.
"""
import hashlib
import shutil
import tarfile
import tempfile
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "fixtures" / "odesk"
_TAR = _SRC / "data.tar.gz"


def _root() -> Path:
    digest = hashlib.sha256(_TAR.read_bytes()).hexdigest()[:12]
    root = Path(tempfile.gettempdir()) / f"odesk-fixtures-{digest}"
    if not (root / "data" / ".complete").exists():
        tmp = Path(tempfile.mkdtemp(prefix="odesk-fixtures-"))
        with tarfile.open(_TAR) as tar:
            tar.extractall(tmp, filter="data")
        (tmp / "data" / ".complete").touch()
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp / "data"), str(root / "data"))
        shutil.rmtree(tmp, ignore_errors=True)
    behaviours = root / "behaviours"
    if behaviours.exists() or behaviours.is_symlink():
        if behaviours.resolve() != (_SRC / "behaviours").resolve():
            behaviours.unlink()
    if not behaviours.exists():
        behaviours.symlink_to(_SRC / "behaviours", target_is_directory=True)
    return root


FIXTURES = _root()

"""Pack JPEG + MOV into an AirDrop-able .pvt with makelive, then publish atomically."""
from __future__ import annotations

import ctypes
import errno
import os
import shutil
import tempfile
from pathlib import Path

from .errors import LivePhotoError
from .tools import run


def pack_pvt(cover: Path, movie: Path, asset_id: str) -> Path:
    """Write the asset id into the JPEG and build <name>.pvt (JPEG + MOV + metadata.plist)."""
    try:
        from makelive import save_live_photo_pair_as_pvt
        _, pkg = save_live_photo_pair_as_pvt(cover, movie, asset_id=asset_id)
    except Exception as e:
        raise LivePhotoError(f"makelive packaging failed: {e}") from e
    pkg = Path(pkg)
    inner_cover, inner_movie, plist = pkg / cover.name, pkg / movie.name, pkg / "metadata.plist"
    if not all(p.is_file() for p in (inner_cover, inner_movie, plist)):
        raise LivePhotoError("makelive produced an incomplete .pvt package")
    # AirDrop/Photos needs package, JPEG and MOV to share one basename, otherwise iOS
    # may save it to Files as a generic document.
    if not (pkg.stem == inner_cover.stem == inner_movie.stem):
        raise LivePhotoError("The .pvt, photo and video basenames must match")
    # makelive indents its XML declaration, which some plist readers reject.
    run(["/usr/bin/plutil", "-convert", "xml1", str(plist)], "metadata.plist validation")
    return pkg


def publish(package: Path, output: Path) -> None:
    """Copy next to the destination and rename with RENAME_EXCL (never overwrites)."""
    with tempfile.TemporaryDirectory(prefix=".live-photo-", dir=output.parent) as tmp:
        staging = Path(tmp) / output.name
        shutil.copytree(package, staging)
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        rename.restype = ctypes.c_int
        RENAME_EXCL = 0x00000004  # macOS <sys/stdio.h>
        if rename(os.fsencode(staging), os.fsencode(output), RENAME_EXCL) != 0:
            err = ctypes.get_errno()
            if err == errno.EEXIST:
                raise LivePhotoError("The output path already exists")
            raise OSError(err, os.strerror(err), str(output))

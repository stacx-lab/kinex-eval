"""Image-local asset checks and export of public robot facts and native metadata."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

from roboenv.tasks.catalog import discover


def export_metadata(root, output, preparation_path, *, backend):
    preparation = json.loads(preparation_path.read_text())
    receipt_path = None
    if backend == "libero":
        # The doctor response omits this flag; validate the native receipt/files.
        receipt_path = root / ".cache/roboenv/libero-assets.json"
        if not receipt_path.is_file():
            raise RuntimeError("LIBERO asset preparation did not complete")
        receipt = json.loads(receipt_path.read_text())
        files = receipt.get("files", {})
        if (receipt.get("schema") != "roboenv/libero-assets/1"
                or receipt.get("tasks") != 130 or len(files) != 260):
            raise RuntimeError("LIBERO asset preparation receipt is incomplete")
        for name, expected in files.items():
            path = root / name
            if (not path.resolve().is_relative_to(root.resolve()) or not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
                raise RuntimeError(f"LIBERO asset preparation checksum mismatch: {name}")
        preparation["environment_assets_verified"] = True
    else:
        key = "downloaded_assets_verified" if backend == "robocasa" else "selected_assets_verified"
        if preparation.get(key) is not True:
            raise RuntimeError(f"{backend} asset preparation did not complete")
    output.mkdir()
    discover(root, output / "source", backends=(backend,))
    shutil.copytree(root / "catalog/robots" / backend, output / "catalog/robots" / backend)
    (output / "preparation.json").write_text(json.dumps(preparation, indent=2) + "\n")
    if receipt_path:
        shutil.copy2(receipt_path, output / "asset-receipt.json")


if __name__ == "__main__":
    export_metadata(Path("/opt/roboenv/runtime"), Path("/opt/rlebench-export"),
                    Path("/opt/roboenv/preparation.json"), backend=sys.argv[1])

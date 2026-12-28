"""Validate and package a native Folio extension."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .models import Problem
from .packages import LIMIT, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        with args.manifest.open("rb") as file:
            manifest = review(file.read(LIMIT + 1))
        with ZipFile(args.output, "x", compression=ZIP_DEFLATED) as package:
            package.writestr("manifest.json", manifest.model_dump_json())
    except (OSError, Problem) as exc:
        parser.error(str(exc))
    print(f"Packaged {manifest.id} v{manifest.version} for the {manifest.renderer} renderer.")


if __name__ == "__main__":
    main()

"""Validate release inputs before packaging the backend."""

from pathlib import Path
import sys


def validate_dataset_sync(root: Path) -> None:
    canonical = root / "datasets" / "bis_demo.json"
    packaged = root / "backend" / "app" / "data" / "bis_demo.json"
    if canonical.read_bytes() != packaged.read_bytes():
        raise ValueError("Packaged bis_demo.json differs from the canonical datasets/bis_demo.json.")


if __name__ == "__main__":
    try:
        validate_dataset_sync(Path(__file__).resolve().parents[2])
    except (OSError, ValueError) as exc:
        print(f"Release validation failed: {exc}", file=sys.stderr)
        sys.exit(1)
    print("Release validation passed: dataset copies match.")

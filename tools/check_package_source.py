"""Verify every packaged runtime source/asset equals this checkout's noneditable build."""

from pathlib import Path

import steamcompass


def main() -> None:
    source = Path(__file__).resolve().parents[1] / "src/steamcompass"
    installed = Path(steamcompass.__file__).resolve().parent
    if source == installed:
        raise SystemExit("Noneditable installation required for package equality verification")
    count = 0
    for path in source.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(source)
        packaged = installed / relative
        if not packaged.is_file() or packaged.read_bytes() != path.read_bytes():
            raise SystemExit("Package differs from checkout: " + str(relative))
        count += 1
    print(f"Noneditable package equality passed: {count} source/assets")


if __name__ == "__main__":
    main()

"""Verify every packaged runtime source/asset equals this checkout's noneditable build."""

from importlib.util import find_spec
from pathlib import Path


def runtime_files(root: Path) -> set[Path]:
    files = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts:
            continue
        if path.is_symlink():
            raise SystemExit(f"Unexpected link in runtime package: {relative}")
        if path.is_file():
            files.add(relative)
        elif not path.is_dir():
            raise SystemExit(f"Unexpected file type in runtime package: {relative}")
    return files


def verify_package(source: Path, installed: Path) -> int:
    if source == installed:
        raise SystemExit("Noneditable installation required for package equality verification")
    source_files = runtime_files(source)
    if not source_files:
        raise SystemExit("Source package has no runtime files")
    installed_files = runtime_files(installed)
    if extra := installed_files - source_files:
        raise SystemExit(f"Unexpected installed runtime file: {min(extra)}")
    if missing := source_files - installed_files:
        raise SystemExit(f"Missing installed runtime file: {min(missing)}")
    for relative in sorted(source_files):
        if (installed / relative).read_bytes() != (source / relative).read_bytes():
            raise SystemExit(f"Package differs from checkout: {relative}")
    return len(source_files)


def main() -> None:
    source = Path(__file__).resolve().parents[1] / "src/steamcompass"
    spec = find_spec("steamcompass")
    if spec is None or spec.origin is None:
        raise SystemExit("Installed SteamCompass package could not be located")
    installed = Path(spec.origin).resolve().parent
    count = verify_package(source, installed)
    print(f"Noneditable package equality passed: {count} source/assets")


if __name__ == "__main__":
    main()

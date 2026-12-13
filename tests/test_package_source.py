"""Check that an installed release package has the exact authored file set."""

import pytest

from tools.check_package_source import verify_package


@pytest.fixture
def packages(tmp_path):
    source = tmp_path / "source"
    installed = tmp_path / "installed"
    for root in (source, installed):
        root.mkdir()
        (root / "__init__.py").touch()
        (root / "template.html").write_text("Expected template")
    return source, installed


def test_package_identity_ignores_generated_bytecode(packages):
    source, installed = packages
    cache = installed / "__pycache__"
    cache.mkdir()
    (cache / "generated.pyc").touch()
    assert verify_package(source, installed) == 2


def test_package_identity_rejects_extra_importable_module(packages):
    source, installed = packages
    (installed / "stale.py").touch()
    with pytest.raises(SystemExit, match=r"Unexpected installed runtime file: stale\.py"):
        verify_package(source, installed)


def test_package_identity_rejects_linked_subpackage(packages):
    source, installed = packages
    (installed / "linked").symlink_to(source, target_is_directory=True)
    with pytest.raises(SystemExit, match="Unexpected link in runtime package: linked"):
        verify_package(source, installed)


def test_package_identity_rejects_missing_or_modified_asset(packages):
    source, installed = packages
    asset = installed / "template.html"
    asset.write_text("Stale template")
    with pytest.raises(SystemExit, match="Package differs from checkout: template.html"):
        verify_package(source, installed)
    asset.unlink()
    with pytest.raises(SystemExit, match="Missing installed runtime file: template.html"):
        verify_package(source, installed)

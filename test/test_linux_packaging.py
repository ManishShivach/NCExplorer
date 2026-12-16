# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""The parts of the Linux build that can be checked without Linux.

What a Linux machine has to prove — that the bundled CDO starts, that the window
opens — is checked by ``scripts/check_linux_appimage.sh`` in CI. These cover the
agreements between files that would otherwise only break there.
"""

import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build  # noqa: E402
import main  # noqa: E402
from ncexplorer_toolkit.core.nc_integration import bundle_environment  # noqa: E402

LDD = """\
\tlinux-vdso.so.1 (0x00007ffd0e5f2000)
\tlibMagPlus.so.3 => /opt/cdo/lib/libMagPlus.so.3 (0x00007f1c5a000000)
\tlibproj.so.25 => /opt/cdo/lib/./libproj.so.25 (0x00007f1c59800000)
\tlibstdc++.so.6 => /opt/cdo/lib/libstdc++.so.6 (0x00007f1c59600000)
\tlibm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x00007f1c59500000)
\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f1c59200000)
\tlibresolv.so.2 => /lib/x86_64-linux-gnu/libresolv.so.2 (0x00007f1c59100000)
\t/lib64/ld-linux-x86-64.so.2 (0x00007f1c5b000000)
"""


def test_ldd_output_gives_the_names_the_loader_will_ask_for():
    found, missing = build._parse_ldd(LDD)
    assert missing == []
    assert found == {
        "libMagPlus.so.3": Path("/opt/cdo/lib/libMagPlus.so.3"),
        "libproj.so.25": Path("/opt/cdo/lib/libproj.so.25"),
        "libstdc++.so.6": Path("/opt/cdo/lib/libstdc++.so.6"),
    }


def test_a_library_ldd_cannot_find_is_reported():
    _, missing = build._parse_ldd(LDD + "\tlibaec.so.0 => not found\n")
    assert missing == ["libaec.so.0"]


@pytest.mark.parametrize("name", [
    "libcurl.so.4", "libcrypto.so.3", "libcairo.so.2", "libmagic.so.1",
    "libdlext.so", "libutf8proc.so.3",
])
def test_names_that_resemble_glibc_are_still_bundled(name):
    found, _ = build._parse_ldd(f"\t{name} => /opt/cdo/lib/{name} (0x0)\n")
    assert name in found


@pytest.fixture
def prefix(tmp_path):
    """A provisioned CDO as ``provision_cdo_linux.sh`` lays it out."""
    root = tmp_path / "prefix"
    for relative in (
        "bin/cdo", "lib/libMagPlus.so.3", "lib/libeccodes.so",
        "lib/libproj.so.25.9.8.1", "share/eccodes/definitions/boot.def",
        "share/eccodes/samples/GRIB2.tmpl", "share/proj/proj.db",
        "share/magics/styles.json", "share/magics/10m/coast.shp",
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    (root / "lib/libproj.so.25").symlink_to("libproj.so.25.9.8.1")
    return root


def stage(monkeypatch, prefix, app_dir, *, after=None):
    """Run ``bundle_cdo_linux`` with ``ldd`` and ``patchelf`` stood in for."""
    libraries = {name: prefix / "lib" / name for name in
                 ("libMagPlus.so.3", "libeccodes.so", "libproj.so.25")}

    def closure(binary):
        if Path(binary).parent.name != "cdo_bundle":
            return libraries
        return after or {name: Path(binary).parent / name for name in libraries}

    commands = []
    monkeypatch.setattr(build.sys, "platform", "linux")
    monkeypatch.setattr(build, "_find_system_cdo", lambda: prefix / "bin/cdo")
    monkeypatch.setattr(build, "_elf_closure", closure)
    monkeypatch.setattr(build.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(build.subprocess, "run",
                        lambda cmd, **kwargs: commands.append(cmd))
    app_dir.mkdir()
    assert build.bundle_cdo_linux(app_dir)
    return commands


def test_the_app_finds_every_data_file_the_build_stages(monkeypatch, prefix, tmp_path):
    """build.py writes the layout and nc_integration.py reads it."""
    app = tmp_path / "NCExplorer"
    commands = stage(monkeypatch, prefix, app)
    bundle = app / "cdo_bundle"

    assert bundle_environment(str(bundle / "cdo")) == {
        "MAGPLUS_HOME": str(bundle / "magics"),
        "ECCODES_DEFINITION_PATH": str(bundle / "eccodes/definitions"),
        "ECCODES_SAMPLES_PATH": str(bundle / "eccodes/samples"),
        "PROJ_DATA": str(bundle / "proj"),
        "FONTCONFIG_FILE": str(bundle / "fonts/fonts.conf"),
    }
    assert not (bundle / "magics/share/magics/10m").exists()
    # The name asked for, holding the file itself and not a dangling symlink.
    assert (bundle / "libproj.so.25").is_file()
    assert not (bundle / "libproj.so.25").is_symlink()
    assert {Path(cmd[-1]).name for cmd in commands} == {
        "cdo", "libMagPlus.so.3", "libeccodes.so", "libproj.so.25"}
    assert all("--force-rpath" in cmd for cmd in commands)


def test_a_library_left_outside_the_bundle_stops_the_build(monkeypatch, prefix, tmp_path):
    with pytest.raises(RuntimeError, match="libproj.so.25"):
        stage(monkeypatch, prefix, tmp_path / "NCExplorer",
              after={"libproj.so.25": prefix / "lib/libproj.so.25"})


def test_an_unbundled_cdo_is_left_alone(monkeypatch, tmp_path):
    """``"cdo"`` on PATH has ``.`` as its parent, so the folder must not matter."""
    (tmp_path / "proj").mkdir()
    monkeypatch.chdir(tmp_path)
    assert bundle_environment("cdo") == {}
    assert bundle_environment("/usr/bin/cdo") == {}
    assert bundle_environment(None) == {}


@pytest.mark.parametrize("original", [None, "/opt/netcdf/lib"])
def test_children_get_the_users_library_path(monkeypatch, original):
    monkeypatch.setattr(main.sys, "platform", "linux")
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/app/_internal")
    if original is None:
        monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    else:
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", original)

    main._restore_library_path()

    assert os.environ.get("LD_LIBRARY_PATH") == original
    assert "LD_LIBRARY_PATH_ORIG" not in os.environ


def test_running_from_source_keeps_the_library_path(monkeypatch):
    monkeypatch.setattr(main.sys, "platform", "linux")
    monkeypatch.delattr(main.sys, "frozen", raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/netcdf/lib")
    main._restore_library_path()
    assert os.environ["LD_LIBRARY_PATH"] == "/opt/netcdf/lib"


def test_the_appdir_has_what_appimagetool_requires(tmp_path):
    app = tmp_path / "NCExplorer"
    app.mkdir()
    (app / "NCExplorer").write_text("#!/bin/sh\necho started \"$@\"\n")
    (app / "NCExplorer").chmod(0o755)
    appdir = tmp_path / "AppDir"
    build.stage_appdir(app, appdir)

    desktop = (appdir / "NCExplorer.desktop").read_text()
    icon = re.search(r"^Icon=(.+)$", desktop, re.M).group(1)
    assert (appdir / f"{icon}.png").is_file()
    assert (appdir / ".DirIcon").exists()
    out = build.subprocess.check_output([str(appdir / "AppRun"), "a b"], text=True)
    assert out == "started a b\n"


def test_both_platforms_build_the_same_cdo():
    def pinned(script):
        text = (ROOT / script).read_text()
        return re.findall(r'^CDO_(?:VERSION|SHA256)="(.+)"$', text, re.M)

    assert len(pinned("provision_cdo_macos.sh")) == 2
    assert pinned("provision_cdo_linux.sh") == pinned("provision_cdo_macos.sh")

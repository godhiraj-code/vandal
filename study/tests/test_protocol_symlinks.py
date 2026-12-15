"""Protocol app folders: links outside the app folder are skipped, never materialized."""
import io
import tarfile

import pytest

from study.protocol_run import plan
from study.worker import extract_source, protocol_app_root

APP = "examples/javascript-es5/dist"
PROTOCOL = {"test_paths": [APP + "/tests_agent/test_todos.py"], "overlay_root": APP + "/tests_agent"}


def build(tmp_path, links, files):
    path = tmp_path / "source.tar"
    with tarfile.open(path, "w") as tar:
        for folder in ["examples", "examples/javascript-es5", APP, "examples/typescript-react",
                       "examples/typescript-react/node_modules", "examples/typescript-react/node_modules/.bin",
                       "examples/typescript-react/node_modules/JSONStream"]:
            item = tarfile.TarInfo(folder)
            item.type = tarfile.DIRTYPE
            tar.addfile(item)
        for file in files:
            item = tarfile.TarInfo(file)
            item.size = 3
            tar.addfile(item, io.BytesIO(b"own"))
        for name, target in links:
            item = tarfile.TarInfo(name)
            item.type = tarfile.SYMTYPE
            item.linkname = target
            tar.addfile(item)
    return path


FILES = [APP + "/index.html", "examples/typescript-react/node_modules/JSONStream/bin.js"]
BIN = ("examples/typescript-react/node_modules/.bin/JSONStream", "../JSONStream/bin.js")


def test_protocol_app_root_from_overlay_root():
    assert protocol_app_root(PROTOCOL) == APP
    assert protocol_app_root({"overlay_root": "tests_agent"}) == ""
    assert protocol_app_root({"test_paths": ["tests/test_a.py"]}) == ""
    assert protocol_app_root(None) == ""


def test_committed_todomvc_recipe_resolves_to_dist_folder():
    row, recipe, suite = plan("codex", "todomvc")
    assert row["app_path"] == APP and protocol_app_root(recipe) == APP


def test_node_modules_link_outside_protocol_app_is_skipped_and_listed(tmp_path):
    path = build(tmp_path, [BIN], FILES)
    skipped = extract_source(path, tmp_path / "out", PROTOCOL)
    assert skipped == [{"path": BIN[0], "target": "examples/typescript-react/node_modules/JSONStream/bin.js",
                        "reason": "outside protocol app folder " + APP}]
    assert (tmp_path / "out" / APP / "index.html").read_bytes() == b"own"
    assert not (tmp_path / "out" / BIN[0]).is_symlink() and not (tmp_path / "out" / BIN[0]).exists()


def test_same_link_still_rejected_without_protocol_app_subfolder(tmp_path):
    path = build(tmp_path, [BIN], FILES)
    for recipe in (None, {"test_paths": ["tests/test_a.py"]},
                   {"test_paths": ["tests_agent/test_a.py"], "overlay_root": "tests_agent"}):
        if recipe is None:
            with pytest.raises(ValueError, match="nonregular"):
                extract_source(path, tmp_path / "strict", recipe)
        else:
            with pytest.raises(ValueError, match="symlink intersects"):
                extract_source(path, tmp_path / "whole", recipe)


@pytest.mark.parametrize("name,target,files", [
    # link inside the served app folder
    (APP + "/vendor.js", "app.js", FILES + [APP + "/app.js"]),
    # link outside that points into the served app folder
    ("examples/link.js", "javascript-es5/dist/index.html", FILES),
    # link outside whose target is missing
    ("examples/typescript-react/node_modules/.bin/gone", "../missing/bin.js", FILES),
    # link outside with an absolute target
    ("examples/typescript-react/node_modules/.bin/abs", "/etc/passwd", FILES),
])
def test_links_touching_protocol_app_or_unsafe_still_rejected(tmp_path, name, target, files):
    with pytest.raises(ValueError):
        extract_source(build(tmp_path, [(name, target)], files), tmp_path / "out", PROTOCOL)

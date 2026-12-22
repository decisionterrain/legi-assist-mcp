import json
import os
from contextlib import closing

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from legi_assist_mcp import files
from legi_assist_mcp.data import Data
from legi_assist_mcp.files import Files


def test_empty_directory_and_missing_profiles(tmp_path):
    with closing(Files(tmp_path)) as reader:
        data = Data(reader)
        assert data.sessions() == []
        with pytest.raises(ToolError):
            data.agencies()
        with pytest.raises(ToolError):
            data.bills(2026)


def test_cache_and_refresh(data, root, monkeypatch):
    index = root / "2026rs/frontend_data.json"
    first = data.bills(2026)
    with monkeypatch.context() as patch:
        patch.setattr(json, "loads", lambda _: pytest.fail("Unexpected reparse"))
        assert data.bills(2026) is first
    replacement = root / "new.json"
    replacement.write_bytes(index.read_bytes().replace(b"Transit grant", b"Transit award"))
    os.utime(replacement, ns=(index.stat().st_atime_ns, index.stat().st_mtime_ns))
    replacement.replace(index)
    assert data.bills(2026)["HB0001"].title == "Transit award"
    for invalid in [b"[", b"{}", b"\xff"]:
        index.write_bytes(invalid)
        with pytest.raises(ToolError):
            data.bills(2026)
    index.write_text("[]")
    assert data.bills(2026) == {}
    index.unlink()
    with pytest.raises(ToolError):
        data.bills(2026)
    assert data.sessions() == []


def test_profile_and_text_refresh(data, root):
    assert len(data.agencies()) == 2
    agencies = root / "maryland_agencies.json"
    agencies.write_text("[]")
    with pytest.raises(ToolError):
        data.agencies()
    agencies.write_text("{}")
    assert data.agencies() == []
    md = root / "2026rs/md/HB0001.md"
    assert data.text(2026, "HB1", "bill", 0, 2).text == "Aé"
    md.write_text("new")
    assert data.text(2026, "HB1", "bill", 0, 2).text == "ne"
    md.write_bytes(b"\xff")
    with pytest.raises(ToolError):
        data.text(2026, "HB1", "bill", 0, 2)


@pytest.mark.parametrize(
    "path",
    [
        "2026rs",
        "2026rs/frontend_data.json",
        "2026rs/md",
        "2026rs/md/HB0001.md",
        "maryland_agencies.json",
    ],
)
def test_symlinks_cannot_escape(data, root, path):
    data.bills(2026)
    data.agencies()
    target = root / path
    outside = root.parent / "outside"
    target.rename(outside)
    target.symlink_to(outside)
    if path.startswith("2026rs/md"):
        assert data.details(2026, "HB1").available_documents.count("bill") == 0
        with pytest.raises(ToolError):
            data.text(2026, "HB1", "bill", 0, 10)
    elif path.startswith("2026rs"):
        assert data.sessions() == []
        with pytest.raises(ToolError):
            data.bills(2026)
    else:
        with pytest.raises(ToolError):
            data.agencies()


def test_pinned_root_and_bad_paths(data, root):
    original = root.parent / "original"
    root.rename(original)
    root.symlink_to(root.parent)
    assert data.sessions() == [2026]
    with pytest.raises(OSError):
        Files(root)
    for part in ("..", "/etc", "2026rs/../2026rs", "a\x00b"):
        with pytest.raises(ToolError):
            data.files.text(part)


def test_size_limits_and_non_regular_files(root, data, monkeypatch):
    monkeypatch.setattr(files, "MAX_JSON", 64)
    monkeypatch.setattr(files, "MAX_TEXT", 4)
    with pytest.raises(ToolError, match="size"):
        data.agencies()
    with pytest.raises(ToolError, match="size"):
        data.text(2026, "HB1", "bill", 0, 4)
    os.mkfifo(root / "2026rs/md/HB0002.md")
    with pytest.raises(ToolError, match="regular"):
        data.text(2026, "HB2", "bill", 0, 4)


def test_change_during_read_does_not_enter_cache(data, root, monkeypatch):
    index = root / "2026rs/frontend_data.json"
    original = os.fdopen

    def replace_contents(fd, *args, **kwargs):
        index.write_text("[]")
        return original(fd, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "fdopen", replace_contents)
        with pytest.raises(ToolError, match="changed during"):
            data.bills(2026)
    assert data.bills(2026) == {}

"""v2.4 polish: preferences, spec versions, N/A rows, spec sheet options, Explorer foreground."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

import docx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from test_delivery_kit import _config  # noqa: E402

from modules import setup, user_prefs  # noqa: E402
from modules.config import load_config, validate_config  # noqa: E402
from modules.delivery_kit import build_delivery_kit, preview_delivery_kit  # noqa: E402
from modules.spec_generator import (  # noqa: E402
    SpecGenerationError,
    generate_spec,
    next_spec_version,
    parse_spec_version,
    spec_doc_filename,
)


def _show(tmp: str, data: dict | None = None) -> Path:
    root = Path(tmp) / "show"
    root.mkdir()
    (root / "show_config.json").write_text(json.dumps(data or _config()), encoding="utf-8")
    return root


def _video_rows(path: Path) -> list[list[str]]:
    doc = docx.Document(str(path))
    return [[c.text for c in r.cells] for r in doc.tables[1].rows]


def _texts(path: Path) -> list[str]:
    return [p.text for p in docx.Document(str(path)).paragraphs]


def test_preferences_round_trip_and_new_show_prefill() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = str(Path(tmp) / "Local")
        assert user_prefs.load_preferences() == {
            "company_name": "",
            "operator_name": "",
            "operator_email": "",
        }
        parent = Path(tmp) / "shows"
        parent.mkdir()
        plain = setup.create_new_show(parent, "Plain", "2026-12-22")
        op = json.loads((plain / "show_config.json").read_text(encoding="utf-8"))["operator"]
        assert op["name"] == "REPLACE_WITH_OPERATOR_NAME", op

        saved = user_prefs.save_preferences(
            {"company_name": " Prestige AV ", "operator_name": "JJ Painter", "operator_email": ""}
        )
        assert saved["company_name"] == "Prestige AV", saved
        assert user_prefs.preferences_path().name == "preferences.json"
        assert user_prefs.preferences_path().parent == user_prefs.get_user_data_root()

        filled = setup.create_new_show(parent, "Filled", "2026-12-22")
        assert filled.name == "Filled_2026-12-22", filled
        op = json.loads((filled / "show_config.json").read_text(encoding="utf-8"))["operator"]
        assert op["company_name"] == "Prestige AV", op
        assert op["name"] == "JJ Painter", op
        assert op["email"] == "REPLACE_WITH_OPERATOR_EMAIL", op


def test_spec_versions_increment() -> None:
    assert parse_spec_version("v3") == 3
    assert parse_spec_version("3") == 3
    assert parse_spec_version("V02") == 2
    for bad in ("", "vx", "v0", "-1"):
        try:
            parse_spec_version(bad)
            raise AssertionError(f"{bad!r} should be rejected")
        except SpecGenerationError:
            pass
    assert spec_doc_filename("Demo Show", 2) == "Demo Show_DeliverySpec_v2.docx"
    assert spec_doc_filename("Demo Show", 2, "JJ") == "Demo Show_DeliverySpec_v2_JJ.docx"
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp)
        cfg = load_config(root)
        assert next_spec_version(root, cfg.show_name) == 1
        first = generate_spec(root, cfg)
        assert first.name == "PRI 2026_DeliverySpec_v1.docx", first
        second = generate_spec(root, cfg, initials="JJ")
        assert second.name == "PRI 2026_DeliverySpec_v2_JJ.docx", second
        third = generate_spec(root, cfg, version="v5")
        assert third.name == "PRI 2026_DeliverySpec_v5.docx", third
        assert next_spec_version(root, cfg.show_name) == 6
        assert first.exists() and second.exists()
        (root / "PRI 2026_DeliverySpec.docx").write_bytes(b"legacy")
        assert next_spec_version(root, cfg.show_name) == 6


def test_legacy_spec_counts_as_v1() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp)
        (root / "PRI 2026_DeliverySpec.docx").write_bytes(b"legacy")
        assert next_spec_version(root, "PRI 2026") == 2


def test_delivery_kit_prefers_newest_versioned_spec() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp)
        cfg = load_config(root)
        generate_spec(root, cfg)
        generate_spec(root, cfg)
        legacy = root / "PRI 2026_DeliverySpec.docx"
        legacy.write_bytes((root / "PRI 2026_DeliverySpec_v1.docx").read_bytes())
        os.utime(legacy, None)
        info = preview_delivery_kit(root)
        latest = [d["filename"] for d in info["spec_docs"] if d["latest"]]
        assert latest == ["PRI 2026_DeliverySpec_v2.docx"], info["spec_docs"]
        built = build_delivery_kit(root, include_pattern_paths=[])
        assert built["included_files"][0] == "PRI 2026_DeliverySpec_v2.docx", built


def test_na_rows_are_omitted() -> None:
    data = _config()
    data["expected_specs"] = {
        "framerate": None,
        "color_space": None,
        "color_range": None,
        "audio_sample_rate": None,
        "audio_channels": None,
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp, data)
        labels = [r[0] for r in _video_rows(generate_spec(root, load_config(root)))]
        for omitted in ("Frame Rate", "Color Space", "Audio"):
            assert omitted not in labels, labels
        assert "Codec" in labels and "Resolution" in labels, labels

    data = _config()
    data["expected_specs"]["color_space"] = "n/a"
    data["expected_specs"]["framerate"] = None
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp, data)
        labels = [r[0] for r in _video_rows(generate_spec(root, load_config(root)))]
        assert "Color Space" not in labels and "Frame Rate" not in labels, labels
        assert "Audio" in labels, labels

    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp)
        labels = [r[0] for r in _video_rows(generate_spec(root, load_config(root)))]
        for kept in ("Frame Rate", "Color Space", "Audio"):
            assert kept in labels, labels


def test_legacy_delivery_color_space_still_loads() -> None:
    data = _config()
    data["delivery"] = {"color_space": "Rec.709"}
    validate_config(data)
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp, data)
        rows = _video_rows(generate_spec(root, load_config(root)))
        color = [r for r in rows if r[0] == "Color Space"]
        assert color and color[0][1] == "Rec.709", rows


def test_spec_sheet_options() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = _show(tmp)
        cfg = load_config(root)
        default = generate_spec(root, cfg)
        texts = _texts(default)
        assert any(t.strip().startswith("FOLDER STRUCTURE") for t in texts)
        assert any(t.strip().startswith("FILENAME CONVENTION") for t in texts)
        assert any(t.strip().startswith("BEFORE FULL DELIVERY") for t in texts)
        assert len(docx.Document(str(default)).tables[0].columns) == 4
        assert len(docx.Document(str(default)).tables) == 3

        no_folder = generate_spec(root, cfg, options={"folder_structure": False})
        texts = _texts(no_folder)
        assert not any(t.strip().startswith("FOLDER STRUCTURE") for t in texts), texts
        assert not any(t.startswith("Delivery organization:") for t in texts), texts
        assert any(t.strip().startswith("FILENAME CONVENTION") for t in texts)

        no_naming = generate_spec(root, cfg, options={"naming_convention": False})
        texts = _texts(no_naming)
        assert not any(t.strip().startswith("FILENAME CONVENTION") for t in texts), texts
        assert not any(t.startswith("Full example:") for t in texts), texts
        assert len(docx.Document(str(no_naming)).tables) == 2
        assert any(t.strip().startswith("FOLDER STRUCTURE") for t in texts)

        no_test = generate_spec(root, cfg, options={"test_render": False})
        texts = _texts(no_test)
        assert not any(t.strip().startswith("BEFORE FULL DELIVERY") for t in texts), texts
        assert any("KEY RULES" in t for t in texts)

        no_notes = generate_spec(root, cfg, options={"screen_notes_column": False})
        table = docx.Document(str(no_notes)).tables[0]
        assert len(table.columns) == 3, len(table.columns)
        assert [c.text for c in table.rows[0].cells] == ["Screen ID", "Descriptive Name", "Resolution"]


def test_explorer_foreground_helpers() -> None:
    command = setup._explorer_foreground_command()
    assert command[0] == "powershell.exe" and "-Command" in command
    assert "SMIT_EXPLORER_FOLDER" in command[-1]
    assert "SetForegroundWindow" in command[-1]

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with mock.patch.object(setup.sys, "platform", "win32"), mock.patch.object(
            setup, "_open_in_windows_explorer", return_value=True
        ) as win:
            assert setup.open_in_explorer(folder) is True
            assert win.called

        calls: list[list[str]] = []
        with mock.patch.object(setup.sys, "platform", "linux"), mock.patch.object(
            setup.subprocess, "Popen", side_effect=lambda args, **kw: calls.append(list(args))
        ):
            assert setup.open_in_explorer(folder) is True
        assert calls and calls[0][0] == "xdg-open", calls

        started: list[list[str]] = []
        threads: list[object] = []

        class FakeThread:
            def __init__(self, target=None, args=(), name=None, daemon=None):
                threads.append(args)

            def start(self):
                pass

        with mock.patch.object(setup.subprocess, "Popen", side_effect=lambda args, **kw: started.append(list(args))), \
                mock.patch.object(setup, "_allow_set_foreground") as allow, \
                mock.patch("threading.Thread", FakeThread):
            assert setup._open_in_windows_explorer(folder.resolve()) is True
        assert allow.called
        assert started and started[0][0] == "explorer.exe", started
        assert threads and Path(threads[0][0]) == folder.resolve(), threads

    assert setup.open_in_explorer(Path(tmp) / "missing") is False


def test_preferences_api() -> None:
    from fastapi.testclient import TestClient

    from backend.main import app

    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = str(Path(tmp) / "Local")
        client = TestClient(app)
        assert client.get("/api/preferences").json()["operator_name"] == ""
        res = client.put(
            "/api/preferences",
            json={"company_name": "Prestige AV", "operator_name": "JJ", "operator_email": "jj@example.com"},
        )
        assert res.status_code == 200, res.text
        assert client.get("/api/preferences").json()["company_name"] == "Prestige AV"

        root = _show(tmp)
        info = client.get("/api/spec/next-version", params={"path": str(root)}).json()
        assert info["next_version"] == "v1", info
        res = client.post(
            "/api/spec/generate",
            json={
                "path": str(root),
                "version": "v1",
                "initials": "JJ",
                "options": {"test_render": False},
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["output_path"].endswith("PRI 2026_DeliverySpec_v1_JJ.docx"), body
        assert body["next_version"] == "v2", body


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failures = 0
    for test in tests:
        try:
            test()
            print(f"PASS  {test.__name__}")
        except Exception as exc:
            failures += 1
            print(f"FAIL  {test.__name__}: {exc!r}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        return 1
    print(f"\nAll {len(tests)} v2.4 polish tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

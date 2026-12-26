"""Run the published Board helper against a disposable vault."""
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


class BoardImageBoundaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.vault = self.root / "vault"
        self.vault.mkdir()
        (self.vault / ".patina").mkdir()
        (self.vault / ".patina/vault.json").write_text("{}")
        self.board = self.helper("Patina board 工具")

    def helper(self, section, root=None):
        marker = '"""' + section
        source = marker + (ROOT / "README.md").read_text().split(marker, 1)[1].split(chr(96) * 3, 1)[0]
        source = source.replace('Path("~/Patina").expanduser()', f'Path({str(root or self.vault)!r})')
        scope = {}
        exec(compile(source, f"README.md:{section}", "exec"), scope)
        return scope

    def test_review_copy_preserves_the_image_and_png_dimensions(self):
        images = self.vault / "photos"
        images.mkdir()
        data = b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">II", 30, 50) + bytes(2)
        (images / "photo.png").write_bytes(data)
        relative = "photos/photo.png"
        self.assertEqual(self.board["image_size"](relative), (30, 50))
        self.assertEqual(self.board["fingerprint"](relative)["size"], len(data))
        scratch = self.root / "scratch"
        scratch.mkdir()
        copied = self.board["copy_image_for_review"](relative, scratch)
        self.assertEqual(copied.parent, scratch)
        self.assertEqual(copied.read_bytes(), data)

    def test_readers_skip_symlinks_even_inside_the_vault(self):
        image = self.vault / "photo.png"
        image.write_bytes(b"image data")
        (self.vault / "alias.png").symlink_to(image)
        self.assertIsNone(self.board["image_size"]("alias.png"))
        with self.assertRaises(OSError):
            self.board["copy_image_for_review"]("alias.png", self.root)

    def test_readers_reject_invalid_vault_relative_paths(self):
        for relative in ("", "/photo.png", "folder/../photo.png", 42):
            with self.subTest(relative=relative):
                self.assertIsNone(self.board["image_size"](relative))
                with self.assertRaises(ValueError):
                    self.board["copy_image_for_review"](relative, self.root)

    def test_metadata_save_and_move_preserve_content_and_chosen_root_alias(self):
        alias = self.root / "chosen-vault"
        alias.symlink_to(self.vault, target_is_directory=True)
        metadata = self.helper("Patina 側檔工具", alias)
        (self.vault / "photo.jpg").write_bytes(b"image")
        original = metadata["edit"]("photo.jpg", add_tags=["stairs"], rating=4)
        metadata["move"]("photo.jpg", "album/a.jpg")
        metadata["move_folder"]("album", "archive")
        self.assertEqual((self.vault / "archive/a.jpg").read_bytes(), b"image")
        sidecar = self.vault / ".patina/meta/archive/a.jpg.json"
        self.assertEqual(json.loads(sidecar.read_bytes()), original)
        self.assertTrue(metadata["check"]())
        self.assertFalse((self.vault / ".patina/meta/album").exists())

    def test_board_save_preserves_existing_and_unknown_fields(self):
        directory = self.vault / ".patina/boards"
        directory.mkdir()
        board = directory / "b123456789abc.json"
        board.write_text(json.dumps({"format": 1, "id": board.stem, "name": "Test", "extra": {"keep": True}}))
        self.board["add_text"]("Test", "Fixture")
        stored = self.board["board"]("Test")
        self.assertEqual(stored["extra"], {"keep": True})
        self.assertEqual(stored["elements"][0]["text"], "Fixture")

    def test_metadata_operators_skip_aliases_and_keep_original(self):
        metadata = self.helper("Patina 側檔工具")
        photo = self.vault / "photo.jpg"
        photo.write_bytes(b"image")
        metadata["edit"]("photo.jpg", add_tags=["stairs"])
        alias = self.vault / "mirror"
        alias.symlink_to(self.vault, target_is_directory=True)
        with self.assertRaises(OSError):
            metadata["edit"]("mirror/photo.jpg", rating=4)
        with self.assertRaises(OSError):
            metadata["move"]("photo.jpg", "mirror/photo.jpg")
        self.assertEqual(photo.read_bytes(), b"image")
        self.assertTrue(metadata["check"]())

    def test_image_size_fallback_reads_descriptor_without_staging_and_notes_caches_lookups(self):
        photos = self.vault / "photos"
        photos.mkdir()
        bmp = (
            b"BM" + struct.pack("<IHHI", 78, 0, 0, 54)
            + struct.pack("<IIIHHIIIIII", 40, 4, 6, 1, 24, 0, 0, 0, 0, 0, 0)
            + b"\x00" * 24
        )
        (photos / "sample.bmp").write_bytes(bmp)
        boards_dir = self.vault / ".patina/boards"
        boards_dir.mkdir()
        (boards_dir / "b123456789abc.json").write_text(json.dumps({
            "format": 1,
            "id": "b123456789abc",
            "name": "Demo",
            "elements": [
                {"id": "e000000000001", "type": "image", "path": "photos/sample.bmp", "x": 0, "y": 0, "w": 40, "h": 60, "z": 1},
                {"id": "e000000000002", "type": "label", "n": 1, "on": "e000000000001", "x": 0.5, "y": 0.5, "text": "one", "z": 2, "replies": []},
                {"id": "e000000000003", "type": "label", "n": 2, "on": "e000000000001", "x": 0.25, "y": 0.5, "text": "two", "z": 3, "replies": []},
            ],
            "removed": [],
        }))
        real_run = subprocess.run
        calls = []

        def tracked_run(cmd, *args, **kwargs):
            stdin_file = kwargs.get("stdin")
            offset = os.lseek(stdin_file.fileno(), 0, os.SEEK_CUR) if stdin_file is not None else None
            staged = [(p.name, os.readlink(p) if p.is_symlink() else None) for p in Path(cmd[-1]).parent.iterdir()]
            calls.append((cmd, kwargs, offset, staged))
            if shutil.which("osascript") is None:  # Linux 沒有 ImageIO：回它在 macOS 對這張圖印的「寬 高 方向」
                return subprocess.CompletedProcess(cmd, 0, stdout="4 6 1\n", stderr="")
            return real_run(cmd, *args, **kwargs)

        with mock.patch.object(self.board["subprocess"], "run", side_effect=tracked_run):
            result = self.board["notes"]("b123456789abc")

        self.assertEqual(len(calls), 1)
        # ImageIO 靠副檔名認 NEF 這類 RAW：交給它的路徑要帶原副檔名，內容來自已開啟的描述符，暫存資料夾裡沒有檔案內容
        self.assertEqual(calls[0][3], [("image.bmp", "/dev/fd/0")])
        self.assertIsNotNone(calls[0][1].get("stdin"))
        self.assertEqual(calls[0][2], 0)
        self.assertFalse(Path(calls[0][0][-1]).parent.exists())
        self.assertEqual([n["px"] for n in result], [(2, 3), (1, 3)])

    def test_deeply_nested_malformed_board_does_not_block_other_boards(self):
        boards_dir = self.vault / ".patina/boards"
        boards_dir.mkdir()
        (boards_dir / "b111111111111.json").write_text(json.dumps({
            "format": 1, "id": "b111111111111", "name": "Good", "elements": [], "removed": [],
        }))
        nested = "[" * 2000 + "]" * 2000
        (boards_dir / "b222222222222.json").write_text(nested)

        real_loads = json.loads

        def loads_with_recursion_error(data, *args, **kwargs):
            text = data.decode() if isinstance(data, (bytes, bytearray)) else data
            if text == nested:
                raise RecursionError("maximum recursion depth exceeded")
            return real_loads(data, *args, **kwargs)

        with mock.patch.object(self.board["json"], "loads", side_effect=loads_with_recursion_error):
            listed = {entry["id"]: entry["name"] for entry in self.board["boards"]()}
            self.assertEqual(listed, {"b111111111111": "Good", "b222222222222": "（讀不了）"})
            self.assertEqual(self.board["board"]("Good")["id"], "b111111111111")
            self.assertFalse(self.board["check_boards"]())

        original_boards = self.board["boards"]
        self.board["boards"] = lambda: (_ for _ in ()).throw(AssertionError("exact id lookup must not scan all boards"))
        try:
            self.assertEqual(self.board["find"]("b111111111111"), "b111111111111")
            self.assertEqual(self.board["board"]("b111111111111")["name"], "Good")
        finally:
            self.board["boards"] = original_boards

    def test_review_copy_enforces_limits_and_cleans_up_on_close_failure(self):
        photos = self.vault / "photos"
        photos.mkdir()
        (photos / "a.png").write_bytes(b"a" * 60)
        (photos / "b.png").write_bytes(b"b" * 60)

        scratch = self.root / "review-scratch"
        scratch.mkdir()
        with self.assertRaises(ValueError):
            self.board["copy_image_for_review"]("photos/a.png", scratch, max_bytes=50)
        self.assertEqual(list(scratch.iterdir()), [])

        first = self.board["copy_image_for_review"]("photos/a.png", scratch, max_bytes=100, max_total_bytes=100)
        self.assertEqual(first.read_bytes(), b"a" * 60)
        with self.assertRaises(ValueError):
            self.board["copy_image_for_review"]("photos/b.png", scratch, max_bytes=100, max_total_bytes=100)
        self.assertEqual(list(scratch.iterdir()), [first])

        with self.assertRaises(ValueError):
            self.board["copy_image_for_review"]("photos/b.png", scratch, max_bytes=100, max_total_bytes=500, max_files=1)
        self.assertEqual(list(scratch.iterdir()), [first])

        first.unlink()
        second = self.board["copy_image_for_review"]("photos/b.png", scratch, max_bytes=100, max_total_bytes=100, max_files=1)
        self.assertEqual(second.read_bytes(), b"b" * 60)
        second.unlink()

        real_ntf = tempfile.NamedTemporaryFile

        class CloseFailTempFile:
            def __init__(self, *args, **kwargs):
                self._inner = real_ntf(*args, **kwargs)
                self.name = self._inner.name

            def __enter__(self):
                self._inner.__enter__()
                return self

            def write(self, data):
                return self._inner.write(data)

            def __exit__(self, exc_type, exc, tb):
                self._inner.__exit__(exc_type, exc, tb)
                raise OSError("simulated close failure")

        with mock.patch.object(self.board["tempfile"], "NamedTemporaryFile", side_effect=CloseFailTempFile):
            with self.assertRaises(OSError):
                self.board["copy_image_for_review"]("photos/a.png", scratch)
        self.assertEqual(list(scratch.iterdir()), [])

        @contextmanager
        def growing_source(_root, _rel):
            stream = io.BytesIO(b"x" * 80)
            stream.fileno = lambda: 0
            yield stream

        fake_stat = mock.Mock(st_size=10)
        with mock.patch.dict(self.board, {"open_regular": growing_source}), \
             mock.patch.object(os, "fstat", return_value=fake_stat):
            with self.assertRaises(ValueError):
                self.board["copy_image_for_review"]("photos/a.png", scratch, max_bytes=50)
        self.assertEqual(list(scratch.iterdir()), [])

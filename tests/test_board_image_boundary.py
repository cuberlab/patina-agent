"""Run the published Board helper against a disposable vault."""
import json
import struct
import tempfile
import unittest
from pathlib import Path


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

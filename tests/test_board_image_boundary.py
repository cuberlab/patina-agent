"""Run the published Board helper against a disposable vault."""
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
        marker = '"""Patina board 工具'
        source = marker + (ROOT / "README.md").read_text().split(marker, 1)[1].split("```", 1)[0]
        source = source.replace('Path("~/Patina").expanduser()', f'Path({str(self.vault)!r})')
        self.board = {}
        exec(compile(source, "README.md:Board 工具", "exec"), self.board)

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

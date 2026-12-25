"""Keep docs/vault-format.md in step with Patina's rules that external agents act on."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "vault-format.md").read_text()
README = (ROOT / "README.md").read_text()


def section(text, title):
    return text.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


class VaultFormatDocTests(unittest.TestCase):
    def test_sidecar_with_source_is_kept(self):
        sidecar = section(DOC, "側檔")
        self.assertIn("也沒有 `source`，就刪掉側檔", sidecar)
        self.assertIn("有 `source` 的側檔留著", sidecar)
        self.assertNotIn("全部空的時候側檔會被刪掉", DOC)
        self.assertIn("有 `source` 就留著", README)

    def test_trashed_fingerprint_matches_reconcile(self):
        sidecar = section(DOC, "側檔")
        self.assertIn("只用它比對在 Finder 放回原路徑的檔案", sidecar)
        self.assertIn("改記成 `fingerprint`", sidecar)
        self.assertNotIn("復原後 Patina 會移除它", DOC)

    def test_iphone_fingerprint_and_ignore_rules(self):
        self.assertIn("iPhone 在存整理資料時寫入指紋", section(DOC, "側檔"))
        self.assertIn("iPhone 版不用手動設忽略規則", section(DOC, "Syncthing 設定"))
        self.assertIn("iPhone 版不用手動設", section(README, "Syncthing 設定"))

    def test_removed_sidecar_suffix(self):
        self.assertIn("`~` 和 8 個十六進位字元", section(DOC, "檔案"))

    def test_board_rules(self):
        boards = section(DOC, "Boards")
        self.assertIn("TIFF 先轉成 PNG，其他格式的原始資料不重新編碼", boards)
        self.assertIn("遇到符號連結或失效的路徑時保留元素，畫成缺圖的灰框", boards)
        self.assertIn("看到 `.recovery` 檔不要刪", boards)
        self.assertIn("`.recovery` 結尾的副本也不要刪", section(README, "同步衝突"))


if __name__ == "__main__":
    unittest.main()

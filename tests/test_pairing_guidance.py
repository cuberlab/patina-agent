"""Check the pairing identity requirements in both agent entry points."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PairingGuidanceTests(unittest.TestCase):
    def test_readme_verifies_id_before_enabling_sharing(self):
        readme = (ROOT / "README.md").read_text()
        step = readme.split("### 3. Mac 接受手機、分享圖庫", 1)[1].split("### 4.", 1)[0]
        verification, commands = step.split("```sh", 1)
        self.assertIn("逐段核對 ID", verification)
        self.assertIn("ID 不相符或圖庫不明確就停止", verification)
        self.assertIn("config devices add --device-id <手機 ID>", commands)
        self.assertIn("config folders <資料夾 ID> devices add --device-id <手機 ID>", commands)
        self.assertIn("名稱由對方裝置提供，只供顯示", step)

    def test_skill_requires_verified_device_and_selected_folder(self):
        skill = (ROOT / "SKILL.md").read_text().split("## iPhone 配對", 1)[1]
        self.assertIn("完整裝置 ID", skill)
        self.assertIn("逐段核對", skill)
        self.assertIn("只分享使用者指定的圖庫", skill)
        self.assertIn("無法驗證 ID 或圖庫就停止", skill)

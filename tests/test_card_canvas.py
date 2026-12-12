from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from astrbot_plugin_anime.rendering.card_canvas import CardCanvas


class CardCanvasTests(unittest.TestCase):
    def test_saved_card_uses_double_resolution_without_changing_logical_layout(self):
        canvas = CardCanvas(200, 150, "dark")
        canvas.text(10, 12, "清晰度测试", 16)
        canvas.panel((10, 50, 100, 90))

        with tempfile.TemporaryDirectory() as directory:
            output = canvas.save(Path(directory) / "card.png")
            with Image.open(output) as image:
                self.assertEqual(image.size, (400, 600))
                self.assertEqual(image.getpixel((110, 140)), (34, 55, 70))


if __name__ == "__main__":
    unittest.main()

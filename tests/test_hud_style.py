import os
import tempfile
import unittest

from hud_exporter import HudConfig, write_ass


class HudStyleTests(unittest.TestCase):
    def _style(self, **settings):
        """Return the ASS HUD style as a {field: value} dict."""
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'hud.ass')
            write_ass([], HudConfig(**settings), path)
            with open(path, encoding='utf-8') as file:
                lines = file.read().splitlines()
        names = next(line for line in lines if line.startswith('Format: Name'))
        values = next(line for line in lines if line.startswith('Style: '))
        return dict(zip(names[8:].split(', '), values[7:].split(',')))

    def test_text_colour_is_written_blue_green_red(self):
        self.assertEqual(self._style(font_colour='FF8000')['PrimaryColour'], '&H000080FF')

    def test_background_box_is_drawn_with_the_chosen_opacity(self):
        style = self._style(bg_alpha=140)
        self.assertEqual(style['BorderStyle'], '3')
        self.assertGreater(int(style['Outline']), 0)
        self.assertEqual(style['OutlineColour'], '&H73000000')   # 255 - 140 = 0x73


if __name__ == '__main__':
    unittest.main()

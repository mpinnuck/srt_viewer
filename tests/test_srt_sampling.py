import csv
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import config
from controller import Controller
from hud_exporter import HudConfig, build_hud_frames, write_ass
from srt_parser import SRTParser


def write_srt(path, seconds, speed_ms, no_fix_s=0.0, clock_jump_at=None, hover_at=None):
    """A 60 fps SRT flying north at speed_ms, with positions updating at 10 Hz."""
    start = datetime(2026, 9, 16, 12, 0, 0)
    blocks = []
    for n in range(int(seconds * 60)):
        t = n / 60
        fix = t >= no_fix_s
        gps_update = min(n // 6, int(hover_at * 10)) if hover_at is not None else n // 6
        lat = -33.7 + math.degrees(speed_ms * gps_update / 10 / 6_371_000) if fix else 0
        altitude = 50 + max(0, t - hover_at) if hover_at is not None else 50
        clock = start + timedelta(seconds=t - (4.6 if clock_jump_at and t >= clock_jump_at else 0))
        ms = round(t * 1000)
        stamp = f'00:{ms // 60000:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'
        blocks.append(
            f'{n + 1}\n{stamp} --> {stamp}\n<font size="28">FrameCnt: {n + 1}, DiffTime: 16ms\n'
            f'{clock:%Y-%m-%d %H:%M:%S}.{clock.microsecond // 1000:03d}\n'
            f'[iso: 100] [shutter: 1/640.0] [fnum: 1.8] [ev: 0] [color_md: default] '
            f'[focal_len: 24.00] [latitude: {lat:.6f}] [longitude: {151.1 if fix else 0:.6f}] '
            f'[rel_alt: {altitude:.3f} abs_alt: {altitude + 40:.3f}] [ct: 5600] </font>')
    Path(path).write_text('\n\n'.join(blocks) + '\n\n', encoding='utf-8')


class SamplingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'flight.SRT'

    def test_default_is_one_sample_per_second(self):
        write_srt(self.path, 30, 12)
        times = [f.video_time for f in SRTParser().parse(str(self.path))]
        self.assertEqual(len(times), 30)
        self.assertTrue(all(abs(b - a - 1) < 0.02 for a, b in zip(times, times[1:])))

    def test_speed_is_right_at_full_rate_and_one_hertz(self):
        write_srt(self.path, 30, 12, clock_jump_at=15)
        for stride in (1, 10):
            speeds = [f.speed_ms for f in SRTParser(stride).parse(str(self.path))]
            for speed in speeds[5:]:
                self.assertAlmostEqual(speed, 12, delta=0.5)

    def test_samples_without_a_fix_are_skipped(self):
        write_srt(self.path, 20, 12, no_fix_s=5)
        frames = SRTParser(1).parse(str(self.path))
        self.assertTrue(all(f.latitude < -33 for f in frames))
        self.assertLess(SRTParser.stats(frames)['total_dist_m'], 200)

    def test_hover_keeps_chart_and_hud_samples(self):
        write_srt(self.path, 20, 12, hover_at=10)
        frames = SRTParser().parse(str(self.path))
        hud = build_hud_frames(str(self.path))
        self.assertEqual(len(frames), 20)
        self.assertTrue(all(abs(b.video_time - a.video_time - 1) < 0.02
                            for a, b in zip(frames, frames[1:])))
        self.assertGreater(frames[-1].rel_alt, 58)
        self.assertEqual(frames[-1].speed_ms, 0)
        settings = Mock()
        settings.get.side_effect = lambda key, default=None: default
        controller = Controller(settings)
        controller.frames = frames
        _, chart_altitudes = controller.altitude_series()
        self.assertGreater(chart_altitudes[-1], 58)
        csv_path = self.path.with_suffix('.csv')
        controller.export_csv(str(csv_path))
        with csv_path.open(newline='') as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 20)
        self.assertGreater(float(rows[-1]['rel_alt_m']), 58)
        self.assertGreaterEqual(hud[-1].video_time, 19.9)
        self.assertGreater(hud[-1].rel_alt, 59)
        self.assertEqual(hud[-1].speed_ms, 0)
        self.assertIsNone(hud[-1].heading)
        self.assertAlmostEqual(hud[-1].vspeed_ms, 1, delta=0.1)
        ass = self.path.with_suffix('.ass')
        write_ass(hud, HudConfig(), str(ass))
        self.assertIn('0:00:20.00', ass.read_text(encoding='utf-8'))

    def test_stationary_flight_produces_chart_samples(self):
        write_srt(self.path, 20, 0)
        frames = SRTParser().parse(str(self.path))
        self.assertEqual(len(frames), 20)
        self.assertTrue(all(frame.speed_ms == 0 for frame in frames))

    def test_old_stride_setting_is_ignored(self):
        saved = self.path.with_name('config.json')
        saved.write_text(json.dumps({'stride': 60, 'alt_type': 'abs'}))
        with patch.object(config, '_CONFIG_PATH', saved):
            settings = config.Config()
        self.assertEqual(settings.get('gps_stride'), 10)
        self.assertIsNone(settings.get('stride'))
        self.assertEqual(settings.get('alt_type'), 'abs')

    def test_custom_legacy_stride_is_preserved(self):
        saved = self.path.with_name('config.json')
        for value in (1, 20):
            with self.subTest(value=value):
                saved.write_text(json.dumps({'stride': value}))
                with patch.object(config, '_CONFIG_PATH', saved):
                    settings = config.Config()
                    settings.save()
                self.assertEqual(settings.get('gps_stride'), value)
                self.assertEqual(json.loads(saved.read_text())['gps_stride'], value)

    def test_existing_gps_stride_takes_precedence(self):
        saved = self.path.with_name('config.json')
        saved.write_text(json.dumps({'stride': 20, 'gps_stride': 5}))
        with patch.object(config, '_CONFIG_PATH', saved):
            settings = config.Config()
        self.assertEqual(settings.get('gps_stride'), 5)


if __name__ == '__main__':
    unittest.main()

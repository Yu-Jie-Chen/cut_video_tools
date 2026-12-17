import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'cut_video.py'


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SCRIPT.exists():
            spec = importlib.util.spec_from_file_location('cut_video', SCRIPT)
            cls.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.module)
        else:
            cls.module = None

    def api(self):
        self.assertIsNotNone(self.module, 'Reusable timeline helper has not been implemented')
        return self.module

    def manifest(self):
        return {'source': 'input.mp4', 'source_duration': 10,
                'keep': [[1, 3], [5, 9]], 'speed': 2,
                'captions': [{'start': 1.5, 'end': 2.5, 'text': '第一句'},
                             {'start': 3.2, 'end': 4, 'text': '已删除'},
                             {'start': 5.5, 'end': 7, 'text': '第二句'}]}

    def test_cuts_and_speed_remap_subtitles_without_removed_speech(self):
        m = self.api()
        plan = m.validate(self.manifest())
        captions = m.remap_captions(plan)
        self.assertEqual(captions, [
            {'start': .25, 'end': .75, 'text': '第一句', 'highlight': False},
            {'start': 1.25, 'end': 2, 'text': '第二句', 'highlight': False}])
        self.assertEqual(m.duration(plan), 3)

    def test_final_cover_defaults_to_exact_topic_and_version(self):
        import json
        import tempfile
        m = self.api()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'input.mp4'
            source.touch()
            manifest = root / 'task.json'
            manifest.write_text(json.dumps(self.manifest()), encoding='utf-8')
            dest = root / 'video' / '主题_成片_v2.mp4'
            dest.parent.mkdir()
            other = dest.with_name('主题_封面_v1.png')
            other.write_bytes(b'\x89PNG\r\n\x1a\n')
            self.assertTrue(m.validate(self.manifest())['embed_cover'])
            # Preparation and preview do not depend on a finished cover.
            m.prepare(manifest, root / 'draft')
            with self.assertRaisesRegex(ValueError, 'cover'):
                m.prepare(manifest, root / 'final', delivery=dest)
            self.assertFalse((root / 'final').exists())
            matched = dest.with_name('主题_封面_v2.png')
            matched.write_bytes(other.read_bytes())
            plan = m.prepare(manifest, root / 'final', delivery=dest)
            self.assertEqual(Path(plan['cover']), matched.resolve())
            # A reviewed earlier image can be selected explicitly.
            manifest.write_text(json.dumps({**self.manifest(), 'cover': 'video/' + other.name}))
            custom = m.prepare(manifest, root / 'override', delivery=dest)
            self.assertEqual(Path(custom['cover']), other.resolve())
            other.write_bytes(b'not an image')
            with self.assertRaisesRegex(ValueError, 'PNG'):
                m.prepare(manifest, root / 'invalid', delivery=dest)

    def test_cover_options_are_explicit(self):
        m = self.api()
        self.assertFalse(m.validate({**self.manifest(), 'embed_cover': False})['embed_cover'])
        for invalid in ({'embed_cover': 'false'}, {'embed_cover': 0}, {'cover': ' '}, {'cover': 2}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                m.validate({**self.manifest(), **invalid})

    def test_rejects_bad_ranges_and_speeds(self):
        m = self.api()
        for override in ({'keep': [[1, 4], [3, 8]]}, {'keep': [[0, 11]]},
                         {'keep': []}, {'speed': 0}, {'speed': float('nan')},
                         {'keep': [[2, 1]]}, {'width': 1079}, {'captions': [
                             {'start': 2, 'end': 3, 'text': 'a'},
                             {'start': 2.5, 'end': 4, 'text': 'b'}]}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                m.validate({**self.manifest(), **override})

    def test_subtitle_cannot_inject_ass_formatting(self):
        m = self.api()
        self.assertNotIn('\\pos', m.ass_text(r'{\pos(0,0)}正文'))
        self.assertIn(r'\N', m.ass_text('第一行\n第二行'))

    def test_rounded_time_carries_into_next_minute(self):
        m = self.api()
        self.assertEqual(m.srt_time(59.9996), '00:01:00,000')
        self.assertEqual(m.ass_time(59.996), '0:01:00.00')

    def test_music_gap_defaults_and_invalid_overrides(self):
        m = self.api()
        self.assertEqual(m.validate(self.manifest())['music_gap_db'], 21)
        self.assertEqual(m.validate({**self.manifest(), 'music_gap_db': 18})['music_gap_db'], 18)
        for gap in (-1, 61, True, '21', float('nan'), float('inf')):
            with self.subTest(gap=gap), self.assertRaises(ValueError):
                m.validate({**self.manifest(), 'music_gap_db': gap})

    def test_speech_cleanup_defaults_and_controls(self):
        m = self.api()
        plan = m.validate(self.manifest())
        self.assertEqual(plan['noise_reduction'], 'auto')
        self.assertEqual(plan['noise_profile'], 'environment')
        self.assertEqual(plan['denoise_strength'], 1)
        self.assertTrue(plan['music_transient_guard'])
        balanced = m.validate({**self.manifest(), 'noise_profile': 'balanced'})
        self.assertEqual(balanced['denoise_strength'], .85)
        self.assertEqual(plan['voice_target_lufs'], -16)
        for fields in ({'noise_reduction': 'magic'}, {'denoise_strength': -1},
                       {'denoise_strength': 1.1}, {'denoise_strength': True},
                       {'voice_target_lufs': -40}, {'voice_target_lufs': -8},
                       {'voice_target_lufs': float('nan')}, {'denoise_model': 17},
                       {'noise_profile': 'erase_everything'}, {'music_transient_guard': 'yes'},
                       {'music_transient_guard': 1}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                m.validate({**self.manifest(), **fields})

    def test_rnnoise_requires_model_and_safe_local_alias(self):
        import json
        import tempfile
        m = self.api()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'input.mp4').write_bytes(b'placeholder')
            manifest = base / 'task.json'
            manifest.write_text(json.dumps({**self.manifest(), 'noise_reduction': 'rnnoise'}))
            with self.assertRaisesRegex(ValueError, 'model'):
                m.prepare(manifest, base / 'missing-model')
            model = base / "model's [custom].rnnn"
            model.write_text('model fixture')
            manifest.write_text(json.dumps({**self.manifest(), 'noise_reduction': 'rnnoise',
                                            'denoise_model': model.name}))
            plan = m.prepare(manifest, base / 'prepared')
            self.assertEqual(plan['noise_reduction_resolved'], 'rnnoise')
            self.assertEqual((base / 'prepared/denoise.rnnn').read_bytes(), model.read_bytes())
            self.assertIn('arnndn=m=denoise.rnnn', (base / 'prepared/filter.txt').read_text())

    def test_auto_denoise_discovers_model_or_records_fft_fallback(self):
        import json
        import tempfile
        from unittest.mock import patch
        m = self.api()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'input.mp4').write_bytes(b'placeholder')
            manifest = base / 'task.json'
            manifest.write_text(json.dumps(self.manifest()))
            with patch.object(Path, 'cwd', return_value=base):
                plan = m.prepare(manifest, base / 'fallback')
                self.assertEqual(plan['noise_reduction_resolved'], 'fft')
                model = base / 'models/rnnoise/std.rnnn'
                model.parent.mkdir(parents=True)
                model.write_text('model fixture')
                plan = m.prepare(manifest, base / 'neural')
                self.assertEqual(plan['noise_reduction_resolved'], 'rnnoise')
                manifest.write_text(json.dumps({**self.manifest(), 'denoise_strength': 0}))
                plan = m.prepare(manifest, base / 'disabled')
                self.assertEqual(plan['noise_reduction_resolved'], 'off')

    def test_off_frame_cuts_share_the_same_frame_grid_as_subtitles(self):
        m = self.api()
        plan = m.validate({'source': 'input.mp4', 'source_duration': 10,
                           'keep': [[i*.5+.031, i*.5+.222] for i in range(20)],
                           'speed': 1, 'fps': 30, 'captions': [
                               {'start': 9.533333333333333, 'end': 9.7, 'text': '尾句'}]})
        self.assertAlmostEqual(m.duration(plan), 4.0)
        self.assertAlmostEqual(m.remap_captions(plan)[0]['start'], 3.8)


if __name__ == '__main__':
    unittest.main()

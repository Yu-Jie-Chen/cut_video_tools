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

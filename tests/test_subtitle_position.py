import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import cut_video
import fit_subtitles


@unittest.skipUnless(os.environ.get('FFMPEG'), 'Set FFMPEG for rendered layout checks')
class SubtitlePositionTests(unittest.TestCase):
    def test_reposition_preserves_titles_timing_and_fonts_with_actual_bottom_margin(self):
        self.assertTrue(hasattr(fit_subtitles, 'position_subtitles'),
                        'Missing subtitle-only positioning entry point')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            plan = cut_video.validate({'source': 'source.mp4', 'source_duration': 4,
                'keep': [[0, 4]], 'title': ['标题'], 'captions': [
                    {'start': 0, 'end': 1, 'text': '单行字幕'},
                    {'start': 1, 'end': 3, 'text': '两行字幕\n保留换行'}]})
            cut_video.write_subtitles(plan, folder)
            path = folder / 'subtitles.ass'
            content = path.read_text(encoding='utf-8-sig')
            content = content.replace(',,单行字幕', ',,{\\pos(536,1620)\\fs123}单行字幕')
            path.write_text(content, encoding='utf-8-sig')
            original = [x for x in content.splitlines() if x.startswith('Dialogue: ')]
            report = fit_subtitles.position_subtitles(path, os.environ['FFMPEG'], bottom_margin=120)
            revised = [x for x in path.read_text(encoding='utf-8-sig').splitlines()
                       if x.startswith('Dialogue: ')]
            self.assertEqual(original[:2], revised[:2])
            for before, after in zip(original, revised):
                self.assertEqual(before.split(',', 9)[:9], after.split(',', 9)[:9])
            self.assertIn(r'\fs123', revised[2])
            self.assertIn(r'\N', revised[3])
            self.assertEqual(len(report['events']), 2)
            for event in report['events']:
                self.assertEqual(event['bounds'][3], 1800)
                self.assertGreater(event['bounds'][1], 1400)


if __name__ == '__main__':
    unittest.main()

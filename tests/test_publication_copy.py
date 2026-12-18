import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import cut_video


class PublicationCopyTests(unittest.TestCase):
    def task(self, **overrides):
        return {'source': '学校原片.mp4', 'source_duration': 5, 'keep': [[0, 2], [3, 5]],
                'title': ['做题没效果，先学建模'], 'cover': '提分旧项目/cover.png',
                'captions': [{'start': 0, 'end': 1, 'text': '物理的核心'},
                             {'start': 1, 'end': 2, 'text': '不在于刷题'},
                             {'start': 2, 'end': 3, 'text': '已剪掉的提分口播'},
                             {'start': 3, 'end': 5, 'text': '而在于建模'}], **overrides}

    def test_keeps_study_methods_and_ignores_private_paths_and_removed_speech(self):
        plan = self.task(tags=['#物理建模', '#做题方法'], cover_text='先画受力图，再分析',
                         release_title='学物理，先分清过程', music_credit='学校乐团',
                         publication='学会校验单位，需要几分钟？',
                         stickers=['确保过程完整', '确保分母相同', '提升分析能力'])
        self.assertEqual(cut_video.validate(plan)['title'], plan['title'])

    def test_rejects_public_fields_before_any_files_are_created(self):
        for field, value, term in [
                ('title', ['刷题不提分？先学建模'], '提分'),
                ('title', ['如何提', '分'], '提分'),
                ('cover_text', ['学', '校'], '学校'),
                ('release_title', '刷\u200b 分', '刷分'),
                ('publication', '提\n高成绩', '提高成绩'),
                ('tags', ['#方法', '#刷·分'], '刷分'),
                ('publish_text', '七天涨２０分', '涨20分'),
                ('description', '成绩还是不见上涨', '成绩'),
                ('cover_title', '學校', '学校'),
                ('stickers', ['保证录取'], '保证录取'),
                ('publish_title', '快速升分', '升分'),
                ('hashtags', '#包过', '包过')]:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                task = Path(tmp) / 'task.json'
                task.write_text(json.dumps(self.task(**{field: value})), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, field + '.*' + term):
                    cut_video.prepare(task, Path(tmp) / 'work')
                self.assertFalse((Path(tmp) / 'work').exists())

    def test_reports_all_hits_including_caption_boundary_on_edited_timeline(self):
        task = self.task(title=['学校'], cover_text='刷分')
        task['captions'][1]['text'] = '物理提'
        task['captions'][-1]['text'] = '分的核心'
        with self.assertRaises(ValueError) as err:
            cut_video.validate(task)
        for word in ('学校', '刷分', '提分', 'captions', '0.87'):
            self.assertIn(word, str(err.exception))

    def test_check_copy_works_without_media_or_ffmpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            manifest = folder / 'task.json'
            manifest.write_text(json.dumps(self.task()), encoding='utf-8-sig')
            cmd = [sys.executable, str(SCRIPTS / 'cut_video.py'), 'check-copy',
                   '--ffmpeg', 'missing-ffmpeg', '--manifest', str(manifest)]
            result = subprocess.run(cmd, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for name, content in [
                ('copy.txt', '物理学习\n#刷 分'),
                ('digits.srt', '1\n00:00:00,000 --> 00:00:00,800\n多考\n20\n分'),
                ('caption.srt', '1\n00:00:00,000 --> 00:00:00,800\n提\n\n'
                                '2\n00:00:00,800 --> 00:00:01,300\n分'),
                ('caption.ass', r'Dialogue: 1,0:00:00.00,0:00:01.00,Title,,0,0,0,,学{\fs120}\N校')]:
                with self.subTest(name=name):
                    path = folder / name
                    path.write_text(content, encoding='utf-8-sig')
                    result = subprocess.run(cmd + ['--copy-file', str(path)], capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(name, result.stderr.decode('utf-8'))

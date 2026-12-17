from pathlib import Path
import hashlib
import importlib.util
import json
import random
import tempfile
import unittest


class MusicSelectionTests(unittest.TestCase):
    def test_rotation_preserves_task_and_credits_and_rejected_tracks(self):
        spec = importlib.util.spec_from_file_location('selector', Path(__file__).resolve().parents[1]/'scripts/select_music.py')
        api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(api)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); library = root/'music'; library.mkdir()
            records = []
            for i in range(8):
                payload = f'music fixture {i}'.encode()
                (library/f'{i}.mp3').write_bytes(payload)
                records.append({'title': str(i), 'file': f'{i}.mp3', 'artist': 'Test artist',
                    'random_enabled': True, 'full_decode': 'passed', 'license': 'CC BY 4.0',
                    'source': f'https://example.test/{i}', 'license_url': 'https://creativecommons.org/licenses/by/4.0/',
                    'sha256': hashlib.sha256(payload).hexdigest()})
            records[7]['talking_head_mix_preference'] = {'status': 'user rejected'}
            records[6]['random_enabled'] = False
            (library/'来源记录.json').write_text(json.dumps(records), encoding='utf-8')
            manifest = root/'task.json'
            manifest.write_text(json.dumps({'source':'source.mp4','keep':[[0,8]], 'cover':'poster.png'}))
            original = manifest.read_bytes(); chosen = []
            for i in range(12):
                result = api.select(manifest, root/'tasks'/f'{i}.json', library, random.Random(i))
                name = Path(result['music']).name
                self.assertNotIn(name, chosen[-5:])
                self.assertNotIn(name, ['6.mp3','7.mp3'])
                self.assertIn('CC BY 4.0', result['music_credit'])
                self.assertEqual(result['source'], str(root/'source.mp4'))
                self.assertEqual(result['cover'], str(root/'poster.png'))
                self.assertEqual(result['keep'], [[0,8]])
                chosen.append(name)
            self.assertEqual(manifest.read_bytes(), original)
            with self.assertRaisesRegex(ValueError, 'reuse'):
                api.select(manifest, root/'tasks/0.json', library)
            with self.assertRaisesRegex(ValueError, 'already specifies'):
                api.select(root/'tasks/0.json',root/'unexpected.json',library)
            for record in records:
                record['random_enabled'] = False
            (library/'来源记录.json').write_text(json.dumps(records),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'No enabled'):
                api.select(manifest,root/'empty.json',library)


if __name__ == '__main__':
    unittest.main()

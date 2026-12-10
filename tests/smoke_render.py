"""Exercise real FFmpeg rendering with synthetic media; no private inputs.

Run: python tests/smoke_render.py --ffmpeg /path/to/ffmpeg --work /new/temp/folder
Optional PyAV validates encoded metadata in addition to the full decode.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import media_runtime as runtime


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    root = args.work.resolve()
    root.mkdir(parents=True, exist_ok=False)
    ffmpeg = str(args.ffmpeg.resolve())
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'cut_video.py'
    source = root / 'source.mp4'
    runtime.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=size=320x568:rate=30:duration=4', '-f', 'lavfi', '-i',
                    'sine=frequency=440:sample_rate=48000:duration=4', '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(source)], check=True)
    music = root / 'music.wav'
    runtime.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
                    'sine=frequency=220:duration=1', str(music)], check=True)
    runtime.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
                    'aevalsrc=0.02*sin(2*PI*330*t)*(0.2+0.8*lt(mod(t\\,0.7)\\,0.3)):s=48000:d=3',
                    str(root / 'music-varied.wav')], check=True)
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    plan = {'source': 'source.mp4', 'source_duration': 4, 'keep': [[.2, 1.4], [2, 3.8]],
            'speed': 1.25, 'width': 320, 'height': 568, 'fps': 30,
            'noise_reduction': 'off',  # Sine fixtures are not speech.
            'title': ['口播样式测试', '自然清晰'], 'captions': [
                {'start': .3, 'end': 1.2, 'text': '第一段字幕'},
                {'start': 2.1, 'end': 3.5, 'text': '第二段重点', 'highlight': True}]}
    for name in ['voice', 'music', 'music-custom', 'off-grid']:
        task = {**plan}
        expected_duration = 2.4
        expected_captions = [.08, 1.04, 2.16]
        if name.startswith('music'):
            task.update(music='music.wav', music_credit='Synthetic sine wave generated for testing')
            if name == 'music-custom':
                task.update(music_gap_db=18, music='music-varied.wav')
        if name == 'off-grid':
            task.update(speed=1, keep=[[i*.5+.031, i*.5+.222] for i in range(8)],
                        captions=[{'start': 1/30, 'end': .2, 'text': '首段'},
                                  {'start': 3.5+1/30, 'end': 3.7, 'text': '尾段'}])
            expected_duration = 1.6
            expected_captions = [0, 1.4, 1.5666666666666667]
        manifest = root / f'{name}.json'
        manifest.write_text(json.dumps(task, ensure_ascii=False), encoding='utf-8')
        video = root / f'{name}.mp4'
        command = [sys.executable, str(script), 'render', '--manifest', str(manifest),
                   '--work', str(root / name), '--output', str(video), '--ffmpeg', os.path.relpath(ffmpeg)]
        subprocess.run(command, check=True)
        layout = json.loads((root / name / 'subtitles.layout.json').read_text(encoding='utf-8'))
        assert layout['events']
        for event in layout['events']:
            left, top, right, bottom = event['bounds']
            assert left >= 54 and right <= 1026 and 0 < top < bottom < 1920, event
        voice_report = json.loads((root / name / 'voice_processing.json').read_text(encoding='utf-8'))
        assert voice_report['noise_reduction_used'] == 'off'
        assert abs(voice_report['verified_voice_lufs'] + 16) <= 1
        if name.startswith('music'):
            mix = json.loads((root / name / 'audio_mix.json').read_text(encoding='utf-8'))
            assert mix['target_gap_db'] == task.get('music_gap_db', 21)
            assert abs(mix['measured_gap_db'] - mix['target_gap_db']) <= .3, mix
        subprocess.run([sys.executable, str(script), 'decode-check', '--output', str(video),
                        '--ffmpeg', ffmpeg], check=True)
        # Repeating the same request must fail without changing the successful export.
        digest = hashlib.sha256(video.read_bytes()).hexdigest()
        repeat = subprocess.run(command, capture_output=True)
        assert repeat.returncode != 0
        assert digest == hashlib.sha256(video.read_bytes()).hexdigest()
        caps = json.loads((root / name / 'captions.json').read_text(encoding='utf-8'))
        assert abs(caps[0]['start'] - expected_captions[0]) < .00001
        assert abs(caps[1]['start'] - expected_captions[1]) < .00001
        assert abs(caps[1]['end'] - expected_captions[2]) < .00001
        try:
            import av
        except ImportError:
            print('PyAV unavailable: metadata check skipped; full decode passed.')
        else:
            with av.open(str(video)) as media:
                v, a = media.streams.video[0], media.streams.audio[0]
                assert (v.width, v.height) == (320, 568)
                assert v.codec_context.name == 'h264'
                assert a.codec_context.name == 'aac'
                assert abs(media.duration / 1e6 - expected_duration) < .08
                assert abs(float(v.duration * v.time_base) - float(a.duration * a.time_base)) < .08
                if name == 'off-grid':
                    assert v.frames == 48, 'Each cut must retain exactly six 30-fps frames'
        runtime.run([ffmpeg, '-hide_banner', '-v', 'error', '-ss', '1.4', '-i', str(video),
                        '-frames:v', '1', str(root / f'{name}-preview.png')], check=True)
    assert original_hash == hashlib.sha256(source.read_bytes()).hexdigest()
    # Short previews must use the same full-timeline calibration as the final export.
    subprocess.run([sys.executable, str(script), 'render', '--manifest', str(root / 'music.json'),
                    '--work', str(root / 'short-preview'), '--output', str(root / 'short-preview.mp4'),
                    '--ffmpeg', ffmpeg, '--preview-seconds', '1'], check=True)
    preview_mix = json.loads((root / 'short-preview/audio_mix.json').read_text(encoding='utf-8'))
    final_mix = json.loads((root / 'music/audio_mix.json').read_text(encoding='utf-8'))
    assert preview_mix == final_mix
    # Do not amplify silence or publish a misleading successful export.
    runtime.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
                    'anullsrc=r=48000:cl=stereo:d=1', str(root / 'silent.wav')], check=True)
    silent = {**plan, 'music': 'silent.wav', 'music_credit': 'Synthetic silence'}
    (root / 'silent.json').write_text(json.dumps(silent), encoding='utf-8')
    rejected = subprocess.run([sys.executable, str(script), 'render', '--manifest', str(root / 'silent.json'),
                               '--work', str(root / 'silent'), '--output', str(root / 'silent.mp4'),
                               '--ffmpeg', ffmpeg], capture_output=True)
    assert rejected.returncode != 0
    assert b'music is silent or too quiet' in rejected.stderr, rejected.stderr
    assert not (root / 'silent.mp4').exists()
    print('PASS: cut/speed mapping, voice and ducked-music rendering, decode, overwrite refusal, original preserved.')


if __name__ == '__main__':
    main()

"""Real small FFmpeg jobs: bounded threads, sequential export/decode, fail-fast."""
from pathlib import Path
import argparse
import json
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import media_runtime as runtime
import cut_video


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    root = args.work.resolve()
    root.mkdir(parents=True, exist_ok=False)
    ffmpeg = str(args.ffmpeg.resolve())
    script = Path(__file__).resolve().parents[1] / 'scripts/cut_video.py'
    runtime.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
                 'testsrc2=size=96x160:rate=10:duration=2', '-f', 'lavfi', '-i',
                 'sine=frequency=440:sample_rate=48000:duration=2',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                 '-shortest', str(root / 'source.mp4')], check=True)
    runtime.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=96x160',
                 '-frames:v', '1', str(root / 'art.png')], check=True)
    plan = {'source': 'source.mp4', 'source_duration': 2, 'keep': [[0, 2]], 'cover': 'art.png',
            'speed': 1, 'width': 96, 'height': 160, 'fps': 10, 'noise_reduction': 'off',
            'captions': [{'start': .2, 'end': 1.5, 'text': 'Serial video'}]}
    (root / 'task.json').write_text(json.dumps(plan), encoding='utf-8')

    def job(name, manifest='task.json'):
        return {'manifest': manifest, 'work': name, 'output': name+'.mp4'}

    def batch(name, jobs):
        path = root / (name+'.json')
        path.write_text(json.dumps(jobs), encoding='utf-8')
        return subprocess.run([sys.executable, str(script), 'render-batch', '--jobs', str(path),
                               '--ffmpeg', ffmpeg], capture_output=True, text=True, encoding='utf-8')

    result = batch('jobs', [job('first'), job('second')])
    assert result.returncode == 0, result.stderr
    reports = json.loads(result.stdout)
    assert len(reports) == 2
    for report in reports:
        assert report['full_decode'] == 'passed'
        assert report['cover_embedded'] and report['playback_unchanged']
        assert report['resource_limits'] == runtime.LIMITS
        assert Path(report['output']).is_file()
    assert (root/'first/render.check.json').stat().st_mtime_ns <= (root/'second/render.log').stat().st_mtime_ns
    # Debug output confirms the bounded options are accepted by the actual FFmpeg binary.
    check = runtime.run([ffmpeg, '-v', 'debug', '-i', str(root/'first.mp4'),
                         '-map', '0:V:0', '-map', '0:a:0', '-f', 'null', '-'],
                        capture_output=True, text=True, encoding='utf-8', errors='replace', check=True)
    (root/'bounded-decode.log').write_text(check.stderr, encoding='utf-8')
    assert "Reading option '-threads'" in check.stderr and "with argument '2'" in check.stderr
    assert "Reading option '-filter_complex_threads'" in check.stderr

    # Simulate corruption between successful encoding and the real decode check.
    # A bad candidate must never reach the requested output or start job two.
    decode_jobs = root/'decode-failure.json'
    decode_jobs.write_text(json.dumps([job('decode-failure'), job('after-bad-decode')]), encoding='utf-8')
    actual_decode = cut_video.decode_check
    def corrupt_then_decode(output, binary):
        Path(output).write_bytes(b'corrupt synthetic export')
        actual_decode(output, binary)
    with patch.object(cut_video, 'decode_check', side_effect=corrupt_then_decode):
        try:
            cut_video.render_batch(decode_jobs, ffmpeg)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError('Corrupt export passed full decode')
    assert not (root/'decode-failure.mp4').exists()
    assert not (root/'decode-failure/render.check.json').exists()
    assert not (root/'after-bad-decode').exists()

    (root/'invalid.json').write_text(json.dumps({**plan, 'source': 'missing.mp4'}), encoding='utf-8')
    failed = batch('failure', [job('before-failure'), job('invalid', 'invalid.json'), job('never-started')])
    assert failed.returncode != 0
    assert 'missing.mp4' in failed.stderr, failed.stderr
    assert (root/'before-failure/render.check.json').is_file()
    assert not (root/'never-started').exists()
    assert not (root/'invalid/render.check.json').exists()
    duplicate = batch('duplicate', [job('duplicate'), job('duplicate')])
    assert duplicate.returncode != 0
    assert 'unique' in duplicate.stderr, duplicate.stderr
    assert not (root/'duplicate').exists()
    # Completed exports cannot be silently overwritten on another batch run.
    repeated = batch('repeat', [job('first')])
    assert repeated.returncode != 0
    assert 'Output exists' in repeated.stderr, repeated.stderr
    print('PASS: 2 sequential exports with full decode, bounded FFmpeg flags, failure stops the queue, duplicate/overwrite refusal.')


if __name__ == '__main__':
    main()

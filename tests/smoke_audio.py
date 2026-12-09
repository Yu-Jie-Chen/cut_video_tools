"""Verify speech processing using generated signals and optional local speech.

python tests/smoke_audio.py --ffmpeg /ffmpeg --work /new/folder [--speech source.mp4 --model std.rnnn]
Private speech remains in the supplied local work directory, never in the repository.
"""
from pathlib import Path
import argparse
import importlib.util
import json
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--model', type=Path)
    parser.add_argument('--speech', type=Path)
    args = parser.parse_args()
    root = args.work.resolve()
    root.mkdir(parents=True, exist_ok=False)
    binary = str(args.ffmpeg.resolve())
    spec = importlib.util.spec_from_file_location('cv', Path(__file__).resolve().parents[1] / 'scripts/cut_video.py')
    cv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cv)

    def ff(*parts):
        subprocess.run([binary, '-v', 'error', '-nostdin', '-n', *parts], check=True)

    reports = {}
    for name, amplitude in [('quiet', .015), ('loud', .2)]:
        file = root / (name + '.wav')
        ff('-f', 'lavfi', '-i', f'aevalsrc={amplitude}*sin(2*PI*220*t):s=48000:d=8', str(file))
        task = {'source': str(file), 'source_duration': 8, 'keep': [[0, 8]], 'speed': 1,
                'noise_reduction': 'off'}
        manifest = root / (name + '.json')
        manifest.write_text(json.dumps(task), encoding='utf-8')
        work = root / name
        plan = cv.prepare(manifest, work)
        report = cv.calibrate_voice(plan, work, binary)
        assert abs(report['verified_voice_lufs'] + 16) <= .5
        reports[name] = report
    assert abs(reports['quiet']['verified_voice_lufs'] - reports['loud']['verified_voice_lufs']) <= .5

    # Explicit FFT works without a model and has the same measured loudness contract.
    task.update(noise_reduction='fft', voice_target_lufs=-18)
    manifest = root / 'fft.json'
    manifest.write_text(json.dumps(task), encoding='utf-8')
    plan = cv.prepare(manifest, root / 'fft')
    reports['fft'] = cv.calibrate_voice(plan, root / 'fft', binary)
    assert reports['fft']['noise_reduction_used'] == 'fft'
    assert abs(reports['fft']['verified_voice_lufs'] + 18) <= .5

    # Never turn silence into a normalized successful output.
    silent = root / 'silent.wav'
    ff('-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=4', str(silent))
    manifest = root / 'silent.json'
    manifest.write_text(json.dumps({**task, 'source': str(silent), 'source_duration': 4, 'keep': [[0, 4]]}), encoding='utf-8')
    plan = cv.prepare(manifest, root / 'silent')
    try:
        cv.calibrate_voice(plan, root / 'silent', binary)
    except ValueError:
        pass
    else:
        raise AssertionError('Silent input accepted')

    if args.speech:
        source = root / 'speech.wav'
        ff('-i', str(args.speech.resolve()), '-map', '0:a:0', '-t', '12', '-ar', '48000', '-ac', '1', str(source))
        for mode in ['off', 'fft'] + (['rnnoise'] if args.model else []):
            task = {'source': str(source), 'source_duration': 12, 'keep': [[0, 12]],
                    'speed': 1, 'noise_reduction': mode}
            if mode == 'rnnoise':
                task['denoise_model'] = str(args.model.resolve())
            manifest = root / ('speech-' + mode + '.json')
            manifest.write_text(json.dumps(task), encoding='utf-8')
            work = root / ('speech-' + mode)
            plan = cv.prepare(manifest, work)
            reports['speech-' + mode] = cv.calibrate_voice(plan, work, binary)
            with (work / 'export.log').open('w') as log:
                subprocess.run([binary, '-v', 'error', '-nostdin', '-n', '-i', str(source),
                                '-filter_complex', cv.filters(plan, audio_only=True), '-map', '[aout]',
                                '-t', '12', '-c:a', 'pcm_f32le', str(work / 'voice.wav')],
                               cwd=work, stdout=log, stderr=log, check=True)
            ff('-xerror', '-i', str(work / 'voice.wav'), '-map', '0:a:0', '-f', 'null', '-')
    (root / 'reports.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    print(json.dumps({key: {'mode': value['noise_reduction_used'], 'lufs': value['verified_voice_lufs']}
                      for key, value in reports.items()}, indent=2))
    print('PASS: normalization of quiet/loud inputs, FFT, silence rejection, and supplied speech modes.')


if __name__ == '__main__':
    main()

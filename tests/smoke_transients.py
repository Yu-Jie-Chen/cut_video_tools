"""Check music impulse control at equal mean level with real FFmpeg."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    root = args.work.resolve()
    root.mkdir(parents=True, exist_ok=False)
    ff = str(args.ffmpeg.resolve())
    spec = importlib.util.spec_from_file_location('cv', Path(__file__).resolve().parents[1] / 'scripts/cut_video.py')
    cv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cv)
    for name, expression in [('voice', '0.1*sin(2*PI*440*t)'),
                             ('music', '0.002*sin(2*PI*330*t)+0.2*sin(2*PI*70*t)*between(mod(t\\,2)\\,1\\,1.06)')]:
        subprocess.run([ff, '-v', 'error', '-f', 'lavfi', '-i',
                        f'aevalsrc={expression}:s=48000:d=8', str(root / f'{name}.wav')], check=True)
    reports = {}
    for name, enabled in [('off', False), ('on', True)]:
        task = {'source': 'voice.wav', 'source_duration': 8, 'keep': [[0, 8]],
                'speed': 1, 'title': [], 'captions': [], 'noise_reduction': 'off',
                'music': 'music.wav', 'music_credit': 'Synthetic fixture',
                'music_transient_guard': enabled, 'music_gap_db': 18}
        manifest = root / f'{name}.json'
        manifest.write_text(json.dumps(task), encoding='utf-8')
        folder = root / name
        plan = cv.prepare(manifest, folder)
        cv.calibrate_voice(plan, folder, ff)
        reports[name] = cv.calibrate_music(plan, folder, ff)
        assert abs(reports[name]['measured_gap_db'] - 18) <= .3
    reduction = reports['off']['verified_music_peak_dbfs'] - reports['on']['verified_music_peak_dbfs']
    # RMS recalibration restores some gain; this is a compressor, not a hard
    # peak ceiling. Require a meaningful drop above meter rounding error.
    assert reduction >= 2, reports
    assert reports['off']['music_transient_threshold_db'] is None
    (root / 'report.json').write_text(json.dumps({'peak_reduction_db': reduction, **reports}, indent=2), encoding='utf-8')
    print(f'PASS: impulse peaks reduced {reduction:.1f} dB at the same mean music/voice gap; disable works.')


if __name__ == '__main__':
    main()

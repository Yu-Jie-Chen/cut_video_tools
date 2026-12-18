"""Render a reviewed talking-head timeline. Python stdlib + FFmpeg with libass."""
from pathlib import Path
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile

# Support callers that load this file directly with importlib.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import media_runtime as runtime
import publication_copy
import static_cover


def number(value, label, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label} must be a number')
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f'{label} must be finite and >= {minimum}')
    return float(value)


def validate(data):
    p = dict(data)
    if not isinstance(p.get('source'), str) or not p['source'].strip():
        raise ValueError('source is required')
    p['source_duration'] = number(p['source_duration'], 'source_duration', .001)
    p['speed'] = number(p.get('speed', 1.15), 'speed', .5)
    if p['speed'] > 2:
        raise ValueError('speed must be between 0.5 and 2')
    for key, default in [('width', 1080), ('height', 1920), ('fps', 30)]:
        value = number(p.get(key, default), key, 1)
        if value != int(value) or (key != 'fps' and int(value) % 2):
            raise ValueError(f'{key} must be integral; dimensions must be even')
        p[key] = int(value)
    previous = 0
    snapped = []
    if not isinstance(p.get('keep'), list) or not p['keep']:
        raise ValueError('keep must contain reviewed source-time ranges')
    for pair in p['keep']:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError('each keep range must be [start, end]')
        a, b = (number(pair[0], 'keep start'), number(pair[1], 'keep end'))
        if a < previous or b <= a or b > p['source_duration']:
            raise ValueError('keep ranges must be ordered, disjoint and within source')
        previous = b
        first = round(a * p['fps'])
        last = min(round(b * p['fps']), math.floor(p['source_duration'] * p['fps'] + 1e-8))
        if last <= first:
            raise ValueError('keep range is shorter than one output frame after rounding')
        snapped.append([first / p['fps'], last / p['fps']])
    p['keep'] = snapped
    previous = 0
    p.setdefault('captions', [])
    for cap in p['captions']:
        a, b = number(cap['start'], 'caption start'), number(cap['end'], 'caption end')
        if a < previous or b <= a or b > p['source_duration']:
            raise ValueError('captions must be ordered, disjoint and within source')
        if not isinstance(cap.get('text'), str) or not cap['text'].strip():
            raise ValueError('caption text is required')
        previous = b
    title = p.get('title', [])
    if not isinstance(title, list) or len(title) > 2 or any(not isinstance(t, str) for t in title):
        raise ValueError('title must be a list of at most two lines')
    p['title'] = title
    p.setdefault('embed_cover', True)
    if not isinstance(p['embed_cover'], bool):
        raise ValueError('embed_cover must be boolean')
    if 'cover' in p and (not isinstance(p['cover'], str) or not p['cover'].strip()):
        raise ValueError('cover must be a nonempty image path')
    p['subtitle_bottom_margin'] = number(p.get('subtitle_bottom_margin', 120), 'subtitle_bottom_margin')
    if p['subtitle_bottom_margin'] > 960:
        raise ValueError('subtitle_bottom_margin must be between 0 and 960 on the ASS canvas')
    if p.get('music') and not str(p.get('music_credit', '')).strip():
        raise ValueError('music_credit must record the source and permission/attribution')
    p['music_gap_db'] = number(p.get('music_gap_db', 21), 'music_gap_db')
    if p['music_gap_db'] > 60:
        raise ValueError('music_gap_db must be between 0 and 60')
    p['noise_reduction'] = p.get('noise_reduction', 'auto')
    if p['noise_reduction'] not in ('auto', 'off', 'fft', 'rnnoise'):
        raise ValueError('noise_reduction must be auto, off, fft or rnnoise')
    p['noise_profile'] = p.get('noise_profile', 'environment')
    if p['noise_profile'] not in ('balanced', 'environment'):
        raise ValueError('noise_profile must be balanced or environment')
    p['denoise_strength'] = number(p.get('denoise_strength', 1 if p['noise_profile'] == 'environment' else .85), 'denoise_strength')
    if p['denoise_strength'] > 1:
        raise ValueError('denoise_strength must be between 0 and 1')
    p['voice_target_lufs'] = number(p.get('voice_target_lufs', -16), 'voice_target_lufs', -24)
    if p['voice_target_lufs'] > -12:
        raise ValueError('voice_target_lufs must be between -24 and -12')
    if p.get('denoise_model') is not None and not isinstance(p['denoise_model'], str):
        raise ValueError('denoise_model must be a path string')
    # These values are computed locally, never trusted from input JSON.
    p.pop('voice_measurements', None)
    p.pop('noise_reduction_resolved', None)
    p.pop('music_transient_threshold_db', None)
    p['music_transient_guard'] = p.get('music_transient_guard', True)
    if not isinstance(p['music_transient_guard'], bool):
        raise ValueError('music_transient_guard must be boolean')
    publication_copy.check_plan(p, remap_captions(p))
    return p


def duration(plan):
    return sum(b - a for a, b in plan['keep']) / plan['speed']


def edited_time(t, plan):
    return sum(max(0, min(t, b) - a) for a, b in plan['keep']) / plan['speed']


def remap_captions(plan):
    result = []
    for cap in plan['captions']:
        a, b = edited_time(cap['start'], plan), edited_time(cap['end'], plan)
        if round(b * 100) > round(a * 100):
            result.append({'start': a, 'end': b, 'text': cap['text'],
                           'highlight': bool(cap.get('highlight', False))})
    return result


def ass_text(text):
    # Plain subtitles cannot introduce ASS positioning or formatting commands.
    return text.replace('\\', '＼').replace('{', '｛').replace('}', '｝').replace('\r', '').replace('\n', r'\N')


def ass_time(t):
    n = round(max(0, t) * 100)
    return f'{n // 360000}:{n // 6000 % 60:02}:{n // 100 % 60:02}.{n % 100:02}'


def srt_time(t):
    n = round(max(0, t) * 1000)
    return f'{n // 3600000:02}:{n // 60000 % 60:02}:{n // 1000 % 60:02},{n % 1000:03}'


def write_subtitles(plan, folder):
    captions = remap_captions(plan)
    srt = '\n'.join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n"
                    for i, c in enumerate(captions, 1))
    (folder / 'subtitles.srt').write_text(srt, encoding='utf-8-sig')
    header = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Subtitle,Microsoft YaHei,108,&H00FFFFFF,&H00FFFFFF,&H00111111,&H80000000,-1,0,0,0,100,100,1,0,1,7,2,2,64,64,300,1
Style: TitleOuter,Microsoft YaHei,130,&H00FFFFFF,&H00FFFFFF,&H00FFFFFF,&H60000000,-1,0,0,0,100,100,1,0,1,17,3,8,50,50,110,1
Style: Title,Microsoft YaHei,130,&H0038EFFF,&H0038EFFF,&H00101010,&H60000000,-1,0,0,0,100,100,1,0,1,11,2,8,50,50,110,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    header = header.replace('64,64,300,1', f"64,64,{plan.get('subtitle_bottom_margin', 120):g},1")
    events = []
    for style, layer in [('TitleOuter', 0), ('Title', 1)]:
        for i, title in enumerate(plan['title']):
            size = min(130 if i == 0 else 170, int(900 / max(1, len(title))))
            events.append(f'Dialogue: {layer},0:00:00.00,{ass_time(duration(plan))},{style},,0,0,0,,{{\\pos(540,{105 + 150*i})\\fs{size}}}{ass_text(title)}')
    for cap in captions:
        highlight = r'{\c&H0038EFFF&}' if cap['highlight'] else ''
        events.append(f"Dialogue: 2,{ass_time(cap['start'])},{ass_time(cap['end'])},Subtitle,,0,0,0,,{highlight}{ass_text(cap['text'])}")
    (folder / 'subtitles.ass').write_text(header + '\n'.join(events) + '\n', encoding='utf-8-sig')
    (folder / 'captions.json').write_text(json.dumps(captions, ensure_ascii=False, indent=2), encoding='utf-8')


def voice_chain(plan, report=False):
    mode = plan.get('noise_reduction_resolved', 'off')
    strength = plan.get('denoise_strength', .85)
    environment = plan.get('noise_profile') == 'environment' and mode != 'off'
    chain = ['aresample=48000', 'aformat=channel_layouts=stereo',
             f'highpass=f={100 if environment else 65}']
    if environment:
        # Conservative short-click repair, not broad event/speaker removal.
        # overlap-save preserves untouched samples and does not add latency.
        chain.append('adeclick=t=6:m=s')
    # At 48 kHz RNNoise delays one 480-sample frame; afftdn delays two
    # 600-sample hops. Flush that tail and remove the initial delay before
    # time stretching, so cleanup cannot shift the words or truncate endings.
    delay = {'rnnoise': 480, 'fft': 1200}.get(mode, 0)
    if delay:
        chain.append(f'apad=pad_len={delay}')
    if mode == 'rnnoise':
        chain.append(f'arnndn=m=denoise.rnnn:mix={strength}')
    elif mode == 'fft':
        chain.append(f'afftdn=nr={max(.01, 12*strength):.3f}:nf=-50:tn=1:gs=6')
    if delay:
        samples = round(sum(b - a for a, b in plan['keep']) * 48000)
        chain.extend([f'atrim=start_sample={delay}:end_sample={delay+samples}', 'asetpts=PTS-STARTPTS'])
    chain.extend([f"atempo={plan['speed']}",
                  'acompressor=threshold=0.0631:ratio=2:attack=10:release=180:makeup=1'])
    norm = f"loudnorm=I={plan.get('voice_target_lufs', -16)}:TP=-1.5:LRA=7"
    stats = plan.get('voice_measurements')
    if stats:
        for option, key in [('measured_I', 'input_i'), ('measured_LRA', 'input_lra'),
                            ('measured_TP', 'input_tp'), ('measured_thresh', 'input_thresh'),
                            ('offset', 'target_offset')]:
            norm += f':{option}={float(stats[key]):.4f}'
        norm += ':linear=true'
    if report:
        norm += ':print_format=json'
    return ','.join(chain + [norm])


def music_guard(plan):
    threshold_db = plan.get('music_transient_threshold_db')
    if plan.get('music_transient_guard') and threshold_db is not None:
        threshold = 10 ** (float(threshold_db) / 20)
        return f'acompressor=threshold={threshold:.9f}:ratio=6:attack=0.3:release=120:knee=2:detection=peak:makeup=1,'
    return ''


def filters(plan, *, audio_only=False, music_gain_db=0, measure=False, voice_report=False):
    parts = []
    n = len(plan['keep'])
    if not audio_only:
        parts.append(f"[0:V:0]fps={plan['fps']},split={n}" + ''.join(f'[v{i}]' for i in range(n)))
    parts.append(f'[0:a:0]asplit={n}' + ''.join(f'[a{i}]' for i in range(n)))
    for i, (a, b) in enumerate(plan['keep']):
        first, last = round(a * plan['fps']), round(b * plan['fps'])
        if not audio_only:
            parts.append(f'[v{i}]trim=start_frame={first}:end_frame={last},setpts=PTS-STARTPTS[vc{i}]')
        parts.append(f'[a{i}]atrim=start={a:.9f}:end={b:.9f},asetpts=PTS-STARTPTS[ac{i}]')
    if not audio_only:
        parts.append(''.join(f'[vc{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0[cv]')
    parts.append(''.join(f'[ac{i}]' for i in range(n)) + f'concat=n={n}:v=0:a=1[ca]')
    w, h, fps, speed, length = plan['width'], plan['height'], plan['fps'], plan['speed'], duration(plan)
    if not audio_only:
        parts.append(f'[cv]setpts=PTS/{speed},fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,ass=subtitles.ass[vout]')
    voice_input = '[ca]'
    if measure:
        parts.extend(['[ca]asplit=2[ca_checked][voice_raw]',
                      '[voice_raw]volumedetect@voice_input,anullsink'])
        voice_input = '[ca_checked]'
    parts.append(voice_input + voice_chain(plan, report=voice_report) + '[voice]')
    if plan.get('music'):
        fade = min(1.6, length / 2)
        parts.append(f'[1:a:0]atrim=duration={length:.9f},asetpts=PTS-STARTPTS[mi]')
        music_input = '[mi]'
        if measure:
            parts.extend(['[mi]asplit=2[mi_checked][music_raw]',
                          '[music_raw]volumedetect@music_input,anullsink'])
            music_input = '[mi_checked]'
        parts.extend([
            '[voice]asplit=2[v][key]',
            music_input + f'aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-34:TP=-9:LRA=6,afade=t=in:d={min(.7, length / 2)},afade=t=out:st={length-fade}:d={fade}[music]',
            '[music][key]sidechaincompress=threshold=0.035:ratio=5:attack=15:release=350[duck]',
            '[duck]' + music_guard(plan) + f'volume={music_gain_db:.3f}dB[bgm]'])
        if measure:
            parts.extend(['[v]volumedetect@voice[vmeasured]',
                          '[bgm]volumedetect@music[mmeasured]'])
        stems = '[vmeasured][mmeasured]' if measure else '[v][bgm]'
        parts.append(stems + 'amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.8913:level=0,aresample=48000[aout]')
    else:
        parts.append('[voice]alimiter=limit=0.8913:level=0,aresample=48000[aout]')
    return ';\n'.join(parts)


def measure_voice(plan, folder, ffmpeg, name):
    voice_plan = {**plan, 'music': None}
    args = [ffmpeg, '-hide_banner', '-nostdin', '-i', plan['source'],
            '-filter_complex', filters(voice_plan, audio_only=True, voice_report=True),
            '-map', '[aout]', '-t', str(duration(plan)), '-f', 'null', '-']
    path = folder / name
    with path.open('w', encoding='utf-8') as log:
        proc = runtime.run(args, cwd=folder, stdout=log, stderr=log)
    if proc.returncode:
        raise RuntimeError(f'Voice processing failed; inspect {path}')
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', path.read_text(encoding='utf-8', errors='replace'))
    if not blocks:
        raise RuntimeError(f'Voice loudness measurement missing; inspect {path}')
    stats = json.loads(blocks[-1])
    for key in ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset', 'output_i'):
        if not math.isfinite(float(stats[key])):
            raise ValueError(f'Voice is silent or cannot be normalized; inspect {path}')
    return stats


def calibrate_voice(plan, folder, ffmpeg):
    plan.pop('voice_measurements', None)
    stats = measure_voice(plan, folder, ffmpeg, 'voice_measure.log')
    correction = plan['voice_target_lufs'] - float(stats['input_i'])
    if abs(correction) > 30:
        raise ValueError('Voice loudness correction exceeds 30 dB; check recording and speech content')
    plan['voice_measurements'] = stats
    verified = measure_voice(plan, folder, ffmpeg, 'voice_verify.log')
    actual = float(verified['output_i'])
    if abs(actual - plan['voice_target_lufs']) > 1:
        raise RuntimeError(f'Voice normalization missed target: {actual} LUFS; inspect voice_verify.log')
    report = {'noise_reduction_requested': plan['noise_reduction'],
              'noise_reduction_used': plan['noise_reduction_resolved'],
              'noise_profile': plan['noise_profile'],
              'short_click_repair': plan['noise_profile'] == 'environment' and plan['noise_reduction_resolved'] != 'off',
              'voice_highpass_hz': 100 if plan['noise_profile'] == 'environment' and plan['noise_reduction_resolved'] != 'off' else 65,
              'denoise_strength': plan['denoise_strength'],
              'denoise_delay_compensated_ms': {'rnnoise': 10, 'fft': 25}.get(plan['noise_reduction_resolved'], 0),
              'model': plan.get('denoise_model'), 'target_lufs': plan['voice_target_lufs'],
              'pre_leveling_lufs': float(stats['input_i']), 'verified_voice_lufs': actual,
              'normalization_type': verified['normalization_type'],
              'measurement': 'processed voice before music, entire edited timeline',
              'actual_listening': 'required; not certified by loudness measurements'}
    (folder / 'voice_processing.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    (folder / 'filter.txt').write_text(filters(plan), encoding='utf-8')
    return report


def measure_mix(plan, folder, ffmpeg, gain, name):
    """Measure full edited stems after ducking/fades, before summing/limiting."""
    graph = filters(plan, audio_only=True, music_gain_db=gain, measure=True)
    args = [ffmpeg, '-hide_banner', '-nostdin', '-i', plan['source'],
            '-stream_loop', '-1', '-i', plan['music'], '-filter_complex', graph,
            '-map', '[aout]', '-t', str(duration(plan)), '-f', 'null', '-']
    path = folder / name
    with path.open('w', encoding='utf-8') as log:
        proc = runtime.run(args, cwd=folder, stdout=log, stderr=log)
    if proc.returncode:
        raise RuntimeError(f'Audio measurement failed; inspect {path}')
    log_text = path.read_text(encoding='utf-8', errors='replace')
    levels = {}
    # Check pre-normalization silence too: loudnorm can produce non-finite
    # samples for silent inputs, which s16 volume meters may report as 0 dBFS.
    for stem in ('voice_input', 'music_input', 'voice', 'music'):
        match = re.search(r'\[volumedetect@' + stem + r'\s+@[^\]]+\]\s+mean_volume:\s+(-?\d+(?:\.\d+)?) dB', log_text)
        if not match:
            raise RuntimeError(f'Cannot measure {stem}; inspect {path}')
        levels[stem] = float(match.group(1))
        if levels[stem] <= -80:
            raise ValueError(f'{stem.removesuffix("_input")} is silent or too quiet to calibrate; inspect {path}')
        peak = re.search(r'\[volumedetect@' + stem + r'\s+@[^\]]+\]\s+max_volume:\s+(-?\d+(?:\.\d+)?) dB', log_text)
        if not peak:
            raise RuntimeError(f'Cannot measure {stem} peak; inspect {path}')
        levels[stem + '_peak'] = float(peak.group(1))
    return levels


def calibrate_music(plan, folder, ffmpeg):
    target = plan['music_gap_db']
    plan.pop('music_transient_threshold_db', None)
    initial = measure_mix(plan, folder, ffmpeg, 0, 'audio_measure.log')
    baseline = initial
    if plan['music_transient_guard']:
        plan['music_transient_threshold_db'] = max(-60, min(-6, initial['music'] + 6))
        baseline = measure_mix(plan, folder, ffmpeg, 0, 'audio_guard_measure.log')
    gain = round(baseline['voice'] - baseline['music'] - target, 3)
    if abs(gain) > 30:
        raise ValueError(f'Music correction {gain} dB exceeds 30 dB; check the inputs or target')
    verified = measure_mix(plan, folder, ffmpeg, gain, 'audio_verify.log')
    gap = round(verified['voice'] - verified['music'], 2)
    if abs(gap - target) > .3:
        raise RuntimeError(f'Music calibration missed target: {gap} vs {target} dB')
    report = {'metric': 'whole-clip RMS dBFS difference, post-ducking/fades, pre-sum/limiter',
              'target_gap_db': target, 'measured_gap_db': gap,
              'voice_mean_dbfs': verified['voice'], 'music_mean_dbfs': verified['music'],
              'initial_music_mean_dbfs': initial['music'], 'music_gain_db': gain,
              'music_transient_guard': plan['music_transient_guard'],
              'music_transient_threshold_db': plan.get('music_transient_threshold_db'),
              'initial_music_crest_db': round(initial['music_peak'] - initial['music'], 2),
              'verified_music_crest_db': round(verified['music_peak'] - verified['music'], 2),
              'verified_music_peak_dbfs': verified['music_peak'],
              'measured_duration_seconds': duration(plan), 'tolerance_db': .3}
    (folder / 'audio_mix.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    (folder / 'filter.txt').write_text(filters(plan, music_gain_db=gain), encoding='utf-8')
    return report


def resolve_input(value, base):
    path = Path(value).expanduser()
    path = (base / path).resolve() if not path.is_absolute() else path.resolve()
    if not path.is_file():
        raise ValueError(f'Input not found: {path}')
    return path


def prepare(manifest, folder, *, delivery=None, cover=None):
    plan = validate(json.loads(manifest.read_text(encoding='utf-8-sig')))
    plan['source'] = str(resolve_input(plan['source'], manifest.parent))
    if cover is not None:
        plan.update(cover=str(cover.resolve()), embed_cover=True)
    if delivery is not None and plan['embed_cover']:
        plan['cover'] = str(static_cover.resolve_cover(plan, manifest.parent, delivery))
    if plan.get('music'):
        plan['music'] = str(resolve_input(plan['music'], manifest.parent))
    mode = plan['noise_reduction']
    model = None
    if mode in ('auto', 'rnnoise') and plan['denoise_strength'] > 0:
        if plan.get('denoise_model'):
            model = resolve_input(plan['denoise_model'], manifest.parent)
        elif mode == 'auto':
            model = next((p.resolve() for p in (manifest.parent / 'models/rnnoise/std.rnnn',
                                               Path.cwd() / 'models/rnnoise/std.rnnn') if p.is_file()), None)
        if mode == 'rnnoise' and model is None:
            raise ValueError('rnnoise requires denoise_model; run setup_audio.py first')
    if mode == 'off' or plan['denoise_strength'] == 0:
        resolved = 'off'
    else:
        resolved = 'rnnoise' if model else 'fft'
    plan['noise_reduction_resolved'] = resolved
    if model:
        plan['denoise_model'] = str(model)
    # New work folder protects previous ASS edits and manifests.
    folder.mkdir(parents=True, exist_ok=False)
    if model:
        # Fixed local alias avoids FFmpeg path escaping (drive letters, quotes, commas).
        shutil.copyfile(model, folder / 'denoise.rnnn')
    write_subtitles(plan, folder)
    (folder / 'filter.txt').write_text(filters(plan), encoding='utf-8')
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return plan


def decode_check(output, ffmpeg):
    runtime.run([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
                 '-i', str(output), '-map', '0:V:0', '-map', '0:a:0',
                 '-f', 'null', '-'], check=True)


def check_destination(output):
    if output.exists():
        raise ValueError(f'Output exists; select a new version: {output}')
    if output.suffix.lower() != '.mp4':
        raise ValueError('Output must have .mp4 extension')


def finish_cover(source, image, folder, output, ffmpeg):
    # A failed artwork or decode check must not leave an apparent delivery.
    with tempfile.TemporaryDirectory(prefix='cover-', dir=folder) as tmp:
        candidate = Path(tmp) / 'covered.mp4'
        result = static_cover.embed(source, image, candidate, ffmpeg, folder / 'cover.log')
        decode_check(candidate, ffmpeg)
        output.parent.mkdir(parents=True, exist_ok=True)
        with candidate.open('rb') as src, output.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        result['output_sha256'] = static_cover.digest(output)
        if result['output_sha256'] != static_cover.digest(candidate):
            raise RuntimeError('Delivery copy differs from the verified MP4')
    return result


def save_check(folder, output, **details):
    report = {'output': str(output), 'work': str(folder), 'full_decode': 'passed',
              'resource_limits': runtime.LIMITS, **details}
    (folder / 'render.check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


@runtime.media_job()
def attach_cover(source, cover, folder, output, ffmpeg):
    check_destination(output)
    if not source.is_file() or source.suffix.lower() != '.mp4':
        raise ValueError('Expected an existing MP4 as --input')
    image = static_cover.resolve_cover({'cover': str(cover)}, Path.cwd(), output)
    folder.mkdir(parents=True, exist_ok=False)
    details = finish_cover(source, image, folder, output, ffmpeg)
    return save_check(folder, output, source=str(source), **details)


@runtime.media_job()
def render(manifest, folder, output, ffmpeg, preview=None, *, cover=None):
    check_destination(output)
    plan = prepare(manifest, folder, delivery=output if preview is None else None, cover=cover)
    embed = preview is None and plan['embed_cover']
    encoded = folder / 'playback.mp4' if embed else output
    if embed and encoded.resolve() == output.resolve():
        raise ValueError('Choose a delivery path outside the working playback file')
    # Keep imports usable when this file is loaded via importlib by callers.
    import importlib.util
    spec = importlib.util.spec_from_file_location('text_fit', Path(__file__).with_name('fit_subtitles.py'))
    text_fit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(text_fit)
    text_fit.fit_ass(folder / 'subtitles.ass', ffmpeg, bottom_margin=plan['subtitle_bottom_margin'])
    calibrate_voice(plan, folder, ffmpeg)
    if plan.get('music'):
        # Calibrate the full timeline even when rendering a short preview.
        calibrate_music(plan, folder, ffmpeg)
    output.parent.mkdir(parents=True, exist_ok=True)
    length = min(preview, duration(plan)) if preview is not None else duration(plan)
    args = [ffmpeg, '-hide_banner', '-nostdin', '-n', '-i', plan['source']]
    if plan.get('music'):
        args += ['-stream_loop', '-1', '-i', plan['music']]
    args += ['-filter_complex', (folder / 'filter.txt').read_text(encoding='utf-8'), '-map', '[vout]', '-map', '[aout]',
             '-c:v', 'libx264', '-preset', 'fast', '-crf', '19',
             '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
             '-movflags', '+faststart', '-map_metadata', '-1', '-t', str(length), str(encoded)]
    with (folder / 'render.log').open('w', encoding='utf-8') as log:
        proc = runtime.run(args, cwd=folder, stdout=log, stderr=log)
    if proc.returncode:
        raise RuntimeError(f'Render failed; inspect {folder / "render.log"}. Any MP4 is incomplete.')
    if embed:
        details = finish_cover(encoded, Path(plan['cover']), folder, output, ffmpeg)
    else:
        decode_check(output, ffmpeg)
        details = {'cover_embedded': False, 'cover_mode': 'preview' if preview is not None else 'disabled'}
    return save_check(folder, output, expected_duration=length, **details)


def render_batch(jobs_file, ffmpeg):
    """Render and fully decode each job before starting the next; fail fast."""
    jobs_file = Path(jobs_file).resolve()
    jobs = json.loads(jobs_file.read_text(encoding='utf-8-sig'))
    if not isinstance(jobs, list) or not jobs:
        raise ValueError('--jobs must contain a nonempty JSON array')
    resolved = []
    destinations = set()
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError('Each job must specify manifest, work and output')
        paths = []
        for key in ('manifest', 'work', 'output'):
            if not isinstance(job.get(key), str) or not job[key].strip():
                raise ValueError(f'Each job requires a nonempty {key} path')
            paths.append((jobs_file.parent / job[key]).resolve())
        for path in paths[1:]:
            if path in destinations:
                raise ValueError(f'Batch work/output paths must be unique: {path}')
            destinations.add(path)
        resolved.append(paths)
    return [render(manifest, folder, output, ffmpeg) for manifest, folder, output in resolved]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'render', 'render-batch', 'attach-cover', 'decode-check', 'check-copy'])
    parser.add_argument('--input', type=Path, help='Existing MP4 for attach-cover')
    parser.add_argument('--cover', type=Path, help='Static PNG or JPEG for render or attach-cover')
    parser.add_argument('--jobs', type=Path, help='JSON array of manifest/work/output paths; processed in order')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--copy-file', type=Path, action='append', default=[],
                        help='UTF-8 TXT, SRT or ASS for check-copy, repeat for additional files')
    parser.add_argument('--work', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--preview-seconds', type=float)
    args = parser.parse_args()
    if args.input and args.action != 'attach-cover':
        parser.error('--input applies only to attach-cover')
    if args.cover and args.action not in ('render', 'attach-cover'):
        parser.error('--cover applies only to render or attach-cover')
    if args.copy_file and args.action != 'check-copy':
        parser.error('--copy-file applies only to check-copy')
    binary = shutil.which(args.ffmpeg)
    if args.action not in ('prepare', 'check-copy') and not binary:
        parser.error('FFmpeg not found; use --ffmpeg with an installed binary')
    if binary:
        binary = str(Path(binary).resolve())
    try:
        if args.action == 'check-copy':
            if not (args.manifest or args.copy_file):
                parser.error('check-copy requires --manifest or --copy-file')
            if any((args.jobs, args.work, args.output, args.preview_seconds is not None)):
                parser.error('check-copy accepts no batch, render or preview options')
            if args.manifest:
                validate(json.loads(args.manifest.read_text(encoding='utf-8-sig')))
            publication_copy.check_files(args.copy_file)
            print('所提供的文本未命中避用词。仍需听原声并逐字查看画面和封面。')
            return
        if args.action == 'attach-cover':
            if not all((args.input, args.cover, args.work, args.output)):
                parser.error('attach-cover requires --input, --cover, --work and --output')
            if args.manifest or args.jobs or args.preview_seconds is not None:
                parser.error('attach-cover accepts no timeline, batch or preview options')
            print(json.dumps(attach_cover(args.input.resolve(), args.cover.resolve(),
                                          args.work.resolve(), args.output.resolve(), binary),
                             ensure_ascii=False))
            return
        if args.action == 'render-batch':
            if not args.jobs:
                parser.error('--jobs is required')
            if any((args.manifest, args.work, args.output, args.preview_seconds is not None)):
                parser.error('render-batch uses --jobs; per-video and preview options are not accepted')
            print(json.dumps(render_batch(args.jobs, binary), ensure_ascii=False))
            return
        if args.action == 'decode-check':
            if not args.output or not args.output.is_file():
                parser.error('--output must name an existing video')
            decode_check(args.output.resolve(), binary)
            print('Full video/audio decode passed. Visual, sync and metadata review still required.')
            return
        if not args.manifest or not args.work:
            parser.error('--manifest and --work are required')
        if args.preview_seconds is not None:
            number(args.preview_seconds, 'preview seconds', .001)
        if args.action == 'prepare':
            plan = prepare(args.manifest.resolve(), args.work.resolve())
            print(json.dumps({'duration': duration(plan), 'work': str(args.work.resolve())}))
        else:
            if not args.output:
                parser.error('--output is required')
            print(json.dumps(render(args.manifest.resolve(), args.work.resolve(), args.output.resolve(),
                                    binary, args.preview_seconds, cover=args.cover), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')
    main()

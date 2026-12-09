"""Render a reviewed talking-head timeline. Python stdlib + FFmpeg with libass."""
from pathlib import Path
import argparse
import json
import math
import shutil
import subprocess
import sys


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
    if p.get('music') and not str(p.get('music_credit', '')).strip():
        raise ValueError('music_credit must record the source and permission/attribution')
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


def filters(plan):
    parts = []
    n = len(plan['keep'])
    parts.append(f"[0:V:0]fps={plan['fps']},split={n}" + ''.join(f'[v{i}]' for i in range(n)))
    parts.append(f'[0:a:0]asplit={n}' + ''.join(f'[a{i}]' for i in range(n)))
    for i, (a, b) in enumerate(plan['keep']):
        first, last = round(a * plan['fps']), round(b * plan['fps'])
        parts.append(f'[v{i}]trim=start_frame={first}:end_frame={last},setpts=PTS-STARTPTS[vc{i}]')
        parts.append(f'[a{i}]atrim=start={a:.9f}:end={b:.9f},asetpts=PTS-STARTPTS[ac{i}]')
    parts.append(''.join(f'[vc{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0[cv]')
    parts.append(''.join(f'[ac{i}]' for i in range(n)) + f'concat=n={n}:v=0:a=1[ca]')
    w, h, fps, speed, length = plan['width'], plan['height'], plan['fps'], plan['speed'], duration(plan)
    parts.append(f'[cv]setpts=PTS/{speed},fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,ass=subtitles.ass[vout]')
    parts.append(f'[ca]atempo={speed},aresample=48000,aformat=channel_layouts=stereo,highpass=f=65,loudnorm=I=-16:TP=-1.5:LRA=7[voice]')
    if plan.get('music'):
        fade = min(1.6, length / 2)
        parts.extend([
            '[voice]asplit=2[v][key]',
            f'[1:a:0]atrim=duration={length:.9f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-34:TP=-9:LRA=6,afade=t=in:d={min(.7, length / 2)},afade=t=out:st={length-fade}:d={fade}[music]',
            '[music][key]sidechaincompress=threshold=0.035:ratio=5:attack=15:release=350[duck]',
            '[v][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.8913:level=0,aresample=48000[aout]'])
    else:
        parts.append('[voice]alimiter=limit=0.8913:level=0,aresample=48000[aout]')
    return ';\n'.join(parts)


def resolve_input(value, base):
    path = Path(value).expanduser()
    path = (base / path).resolve() if not path.is_absolute() else path.resolve()
    if not path.is_file():
        raise ValueError(f'Input not found: {path}')
    return path


def prepare(manifest, folder):
    plan = validate(json.loads(manifest.read_text(encoding='utf-8-sig')))
    plan['source'] = str(resolve_input(plan['source'], manifest.parent))
    if plan.get('music'):
        plan['music'] = str(resolve_input(plan['music'], manifest.parent))
    # New work folder protects previous ASS edits and manifests.
    folder.mkdir(parents=True, exist_ok=False)
    write_subtitles(plan, folder)
    (folder / 'filter.txt').write_text(filters(plan), encoding='utf-8')
    (folder / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return plan


def render(manifest, folder, output, ffmpeg, preview=None):
    if output.exists():
        raise ValueError(f'Output exists; select a new version: {output}')
    if output.suffix.lower() != '.mp4':
        raise ValueError('Output must have .mp4 extension')
    plan = prepare(manifest, folder)
    output.parent.mkdir(parents=True, exist_ok=True)
    length = min(preview, duration(plan)) if preview is not None else duration(plan)
    args = [ffmpeg, '-hide_banner', '-nostdin', '-n', '-threads', '4', '-i', plan['source']]
    if plan.get('music'):
        args += ['-stream_loop', '-1', '-i', plan['music']]
    args += ['-filter_complex', (folder / 'filter.txt').read_text(encoding='utf-8'), '-map', '[vout]', '-map', '[aout]',
             '-c:v', 'libx264', '-preset', 'fast', '-crf', '19', '-threads', '4',
             '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
             '-movflags', '+faststart', '-map_metadata', '-1', '-t', str(length), str(output)]
    with (folder / 'render.log').open('w', encoding='utf-8') as log:
        proc = subprocess.run(args, cwd=folder, stdout=log, stderr=log)
    if proc.returncode:
        raise RuntimeError(f'Render failed; inspect {folder / "render.log"}. Any MP4 is incomplete.')
    return {'output': str(output), 'expected_duration': length, 'work': str(folder)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'render', 'decode-check'])
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--preview-seconds', type=float)
    args = parser.parse_args()
    binary = shutil.which(args.ffmpeg)
    if args.action != 'prepare' and not binary:
        parser.error('FFmpeg not found; use --ffmpeg with an installed binary')
    if binary:
        binary = str(Path(binary).resolve())
    try:
        if args.action == 'decode-check':
            if not args.output or not args.output.is_file():
                parser.error('--output must name an existing video')
            subprocess.run([binary, '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
                            '-i', str(args.output.resolve()), '-map', '0:V:0', '-map', '0:a:0',
                            '-f', 'null', '-'], check=True)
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
            print(json.dumps(render(args.manifest.resolve(), args.work.resolve(),
                                    args.output.resolve(), binary, args.preview_seconds), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()

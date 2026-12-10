"""Fit ASS text to safe width using actual libass rasterization (stdlib only)."""
from pathlib import Path
import json
import math
import re
import subprocess
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import media_runtime as runtime


def measure(header, groups, ffmpeg, folder):
    lines = []
    for i, group in enumerate(groups):
        for fields in group:
            row = fields.copy()
            row[1], row[2] = f'0:{i//60:02}:{i%60:02}.00', f'0:{(i+1)//60:02}:{(i+1)%60:02}.00'
            lines.append('Dialogue: ' + ','.join(row))
    (folder/'measure.ass').write_text(header+'\n'.join(lines)+'\n', encoding='utf-8-sig')
    command = [ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
               f'color=c=0x808080:s=1080x1920:r=1:d={len(groups)}',
               '-vf', 'ass=measure.ass', '-frames:v', str(len(groups)),
               '-pix_fmt', 'gray', '-f', 'rawvideo', '-']
    boxes = []
    with tempfile.TemporaryFile() as error, runtime.open_process(
            command, cwd=folder, stdout=subprocess.PIPE, stderr=error) as proc:
        for _ in groups:
            frame = proc.stdout.read(1080*1920)
            if len(frame) != 1080*1920:
                proc.stdout.close()
                proc.wait(); error.seek(0)
                raise RuntimeError(error.read().decode(errors='replace'))
            table = bytes(0 if abs(i-frame[0]) <= 2 else 1 for i in range(256))
            mask = frame.translate(table)
            first, last = mask.find(b'\x01'), mask.rfind(b'\x01')
            if first < 0:
                boxes.append([540, 0, 540, 0]); continue
            y0, y1 = first//1080, last//1080
            left, right = 1080, 0
            for y in range(y0, y1+1):
                row = mask[y*1080:(y+1)*1080]
                a, b = row.find(b'\x01'), row.rfind(b'\x01')
                if a >= 0: left, right = min(left, a), max(right, b+1)
            boxes.append([left, y0, right, y1+1])
        proc.stdout.close()
        assert proc.wait() == 0
    return boxes


def position_subtitles(path, ffmpeg, bottom_margin=120):
    """Move only Subtitle events; preserve titles, fonts, wording and timing.

    The margin is measured from the actual ink/outline to the canvas bottom.
    Existing reviewed ASS files can use this without re-fitting their text.
    """
    if (isinstance(bottom_margin, bool) or not isinstance(bottom_margin, (int, float))
            or not math.isfinite(bottom_margin) or not 0 <= bottom_margin <= 960):
        raise ValueError('bottom_margin must be a finite number between 0 and 960')
    path = Path(path).resolve()
    content = path.read_text(encoding='utf-8-sig')
    if not re.search(r'^PlayResX:\s*1080\s*$', content, re.M) or not re.search(
            r'^PlayResY:\s*1920\s*$', content, re.M):
        raise ValueError('Subtitle positioning requires a 1080x1920 ASS canvas')
    if 'Dialogue: ' not in content:
        return {'events': []}
    head, tail = content.split('Dialogue: ', 1)
    lines = ('Dialogue: ' + tail).splitlines()
    selected = [(i, line.removeprefix('Dialogue: ').split(',', 9))
                for i, line in enumerate(lines) if line.startswith('Dialogue: ')
                and line.split(',', 4)[3] == 'Subtitle']
    if not selected:
        return {'events': []}
    groups = [[row] for _, row in selected]
    pos = r'\\pos\((-?[\d.]+),(-?[\d.]+)\)'
    for group in groups:
        row = group[0]
        if r'\move(' in row[9]:
            raise ValueError('Animated subtitles need a separate layout review')
        if not re.search(pos, row[9]):
            row[9] = r'{\an2\pos(540,1620)}' + row[9]
    with tempfile.TemporaryDirectory(prefix='subtitle-position-', dir=path.parent) as tmp:
        folder = Path(tmp)
        boxes = measure(head, groups, ffmpeg, folder)
        for group, box in zip(groups, boxes):
            if box[3] <= box[1]:
                raise ValueError('Subtitle has no visible glyphs')
            shift = round(1920 - bottom_margin - box[3])
            group[0][9] = re.sub(pos, lambda m: f'\\pos({m[1]},{float(m[2])+shift:g})', group[0][9])
        boxes = measure(head, groups, ffmpeg, folder)
        for group, box in zip(groups, boxes):
            if (box[0] < 0 or box[2] > 1080 or box[1] <= 0
                    or abs(box[3] - (1920 - bottom_margin)) > 1):
                raise ValueError(f'Positioned subtitle exceeds canvas or margin: {group[0][9]} {box}')
    for i, row in selected:
        lines[i] = 'Dialogue: ' + ','.join(row)
    path.write_text(head + '\n'.join(lines) + '\n', encoding='utf-8-sig')
    report = {'canvas': [1080, 1920], 'bottom_margin': bottom_margin,
              'method': 'actual libass glyph/outline bounds; subtitle-only movement',
              'events': [{'text': re.sub(r'\{[^}]*\}', '', g[0][9]), 'bounds': b}
                         for g, b in zip(groups, boxes)]}
    path.with_suffix('.position.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def fit_ass(path, ffmpeg, safe_width=972, bottom_margin=120):
    """Preserve wording/timing/styles; captions up to 140, titles up to 240."""
    path = Path(path).resolve()
    content = path.read_text(encoding='utf-8-sig')
    if 'Dialogue: ' not in content:
        return {'events': []}
    head, tail = content.split('Dialogue: ', 1)
    rows = [line.removeprefix('Dialogue: ').split(',', 9)
            for line in ('Dialogue: '+tail).splitlines() if line.startswith('Dialogue: ')]
    groups, keys = [], {}
    for row in rows:
        plain = re.sub(r'\{[^}]*\}', '', row[9])
        key = (row[1], row[2], plain, row[3] == 'Subtitle')
        if key not in keys:
            keys[key] = len(groups)
            groups.append([])
        groups[keys[key]].append(row)
    sizes = []
    for group in groups:
        size = 140 if group[0][3] == 'Subtitle' else 180
        sizes.append(size)
        for row in group:
            row[9] = re.sub(r'\\fs[\d.]+', '', row[9])
            row[9] = '{\\fs'+str(size)+'}'+row[9]
    with tempfile.TemporaryDirectory(prefix='text-fit-', dir=path.parent) as tmp:
        folder = Path(tmp)
        for _ in range(3):
            boxes = measure(head, groups, ffmpeg, folder)
            changed = False
            for i, (group, box) in enumerate(zip(groups, boxes)):
                width = box[2]-box[0]
                cap = 140 if group[0][3] == 'Subtitle' else 240
                new = max(12, min(cap, int(sizes[i]*(safe_width-8)/max(width, 1))))
                if new != sizes[i]:
                    changed = True
                    sizes[i] = new
                    for row in group:
                        row[9] = re.sub(r'\\fs[\d.]+', r'\\fs'+str(new), row[9])
            if not changed: break
        boxes = measure(head, groups, ffmpeg, folder)
        titles = [i for i,g in enumerate(groups) if g[0][3] != 'Subtitle']
        if len(titles) == 2:
            first, second = titles
            shift = max(0, boxes[first][3]+24-boxes[second][1])
            if shift:
                for row in groups[second]:
                    row[9] = re.sub(r'\\pos\((\d+),(\d+)\)',
                        lambda m: f'\\pos({m[1]},{int(m[2])+shift})', row[9])
                boxes = measure(head, groups, ffmpeg, folder)
        # Punctuation and glyph bearings can make visual bounds asymmetric.
        # Center the rendered ink (including outlines), not just ASS advance width.
        for group, box in zip(groups, boxes):
            shift_x = round(540-(box[0]+box[2])/2)
            for row in group:
                if r'\pos(' in row[9]:
                    row[9] = re.sub(r'\\pos\((\d+),(\d+)\)',
                        lambda m: f'\\pos({int(m[1])+shift_x},{m[2]})', row[9])
                else:
                    row[9] = '{\\pos('+str(540+shift_x)+',1620)}'+row[9]
        boxes = measure(head, groups, ffmpeg, folder)
        margin = (1080-safe_width)//2
        for _ in range(3):
            if all(b[0] >= margin and b[2] <= 1080-margin for b in boxes):
                break
            for i, (group, box) in enumerate(zip(groups, boxes)):
                if box[2]-box[0] > safe_width-8:
                    sizes[i] = int(sizes[i]*(safe_width-12)/(box[2]-box[0]))
                    for row in group:
                        row[9] = re.sub(r'\\fs[\d.]+', r'\\fs'+str(sizes[i]), row[9])
            boxes = measure(head, groups, ffmpeg, folder)
            for group, box in zip(groups, boxes):
                shift_x = round(540-(box[0]+box[2])/2)
                for row in group:
                    row[9] = re.sub(r'\\pos\((\d+),(\d+)\)',
                        lambda m: f'\\pos({int(m[1])+shift_x},{m[2]})', row[9])
            boxes = measure(head, groups, ffmpeg, folder)
        for group, box in zip(groups, boxes):
            if box[0] < margin or box[2] > 1080-margin or box[1] <= 0 or box[3] >= 1920:
                raise ValueError(f'Text exceeds safe area: {group[0][9]} {box}')
    path.write_text(head+'\n'.join('Dialogue: '+','.join(row) for row in rows)+'\n', encoding='utf-8-sig')
    positioned = position_subtitles(path, ffmpeg, bottom_margin)
    subtitle_bounds = iter(e['bounds'] for e in positioned['events'])
    boxes = [next(subtitle_bounds) if g[0][3] == 'Subtitle' else b for g, b in zip(groups, boxes)]
    report = {'canvas': [1080,1920], 'safe_width': safe_width, 'method': 'actual libass glyph/outline bounds',
              'subtitle_bottom_margin': bottom_margin,
              'events': [{'text': re.sub(r'\{[^}]*\}', '', g[0][9]), 'font_size': s, 'bounds': b}
                         for g,s,b in zip(groups,sizes,boxes)]}
    path.with_suffix('.layout.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

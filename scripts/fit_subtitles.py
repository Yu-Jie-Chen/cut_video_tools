"""Fit ASS text to safe width using actual libass rasterization (stdlib only)."""
from pathlib import Path
import json
import re
import subprocess
import tempfile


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
    with tempfile.TemporaryFile() as error:
        proc = subprocess.Popen(command, cwd=folder, stdout=subprocess.PIPE, stderr=error)
        for _ in groups:
            frame = proc.stdout.read(1080*1920)
            if len(frame) != 1080*1920:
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
        assert proc.wait() == 0
    return boxes


def fit_ass(path, ffmpeg, safe_width=972):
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
    report = {'canvas': [1080,1920], 'safe_width': safe_width, 'method': 'actual libass glyph/outline bounds',
              'events': [{'text': re.sub(r'\{[^}]*\}', '', g[0][9]), 'font_size': s, 'bounds': b}
                         for g,s,b in zip(groups,sizes,boxes)]}
    path.with_suffix('.layout.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

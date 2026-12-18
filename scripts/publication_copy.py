"""User-defined wording checks for educational videos. No OCR or speech recognition."""
from bisect import bisect_right
import re
import unicodedata


# This is an editorial preference, not a platform policy or an approval prediction.
AVOID = re.compile(
    r'学校|名校|重点中学|重点小学|刷分|提分|涨分|增分|升分(?!析|辨|解|类)'
    r'|(?<!确)保[分过录]|包[过录]|(?:保证|承诺|确保)(?:录取|考上|考过|上岸|拿高分|满分)'
    r'|(?:提高|提升|拉高|刷高)(?:考试|学习)?(?:成绩|分数)'
    r'|(?:成绩|分数)(?:还是|仍然|一直)?(?:不见|没有|快速|稳步|大幅|不|没)?(?:提升|提高|上涨|上升)'
    r'|(?:提[高升]?|涨|增加|多考|稳拿|直升)[0-9零一二两三四五六七八九十百]+分(?!钟|析|之)'
)
PUBLIC_FIELDS = ('title', 'video_title', 'cover_text', 'cover_title', 'parts',
                 'release_title', 'publish_title', 'publication', 'publish_text',
                 'description', 'tags', 'hashtags', 'stickers')
SIMPLIFY = str.maketrans('學漲績數錄過穩試習鐘兩證諾滿類', '学涨绩数录过稳试习钟两证诺满类')


def compact(text):
    # Match visible words across spaces, punctuation, line wraps and zero-width marks.
    text = unicodedata.normalize('NFKC', text).translate(SIMPLIFY)
    return ''.join(c for c in text if c.isalnum())


def matches(label, parts, starts=None):
    chunks, offsets, offset = [], [], 0
    for part in parts:
        if not isinstance(part, str):
            raise ValueError(f'{label} must be text or a list of strings')
        chunk = compact(part)
        chunks.append(chunk)
        offsets.append(offset)
        offset += len(chunk)
    for hit in AVOID.finditer(''.join(chunks)):
        where = label
        if starts is not None:
            index = bisect_right(offsets, hit.start()) - 1
            where += f'[{index + 1}] ({starts[index]:.2f}s)'
        yield f'{where} 含「{hit.group()}」'


def reject(hits):
    if hits:
        raise ValueError('发布用词需调整，请核对原声和画面并修改后重试。\n' + '\n'.join(dict.fromkeys(hits)))


def check_plan(plan, captions):
    """Read only public copy and the captions remaining after timeline edits."""
    hits = []
    for field in PUBLIC_FIELDS:
        value = plan.get(field)
        if value is not None:
            hits.extend(matches(field, value if isinstance(value, list) else [value]))
    hits.extend(matches('captions', [c['text'] for c in captions], [c['start'] for c in captions]))
    reject(hits)


def check_files(paths):
    """Check final text, including subtitle edits outside the JSON renderer."""
    hits = []
    for path in paths:
        text = path.read_text(encoding='utf-8-sig')
        suffix = path.suffix.lower()
        if suffix == '.ass':
            groups = {}
            for line in text.splitlines():
                if line.startswith('Dialogue:'):
                    row = line.split(',', 9)
                    if len(row) != 10:
                        raise ValueError(f'{path.name} contains an invalid ASS event')
                    plain = re.sub(r'\{[^}]*\}|\\[Nnh]', '', row[9])
                    groups.setdefault(row[3], []).append(plain)
            if not groups:
                raise ValueError(f'{path.name} contains no ASS dialogue')
            for style, lines in groups.items():
                hits.extend(matches(f'{path.name} ({style})', lines))
        elif suffix == '.srt':
            # Skip cue numbers and times, but keep numbers spoken on a line of their own.
            body = re.sub(r'(?m)^(?:[ \t]*\d+[ \t]*\n)?[ \t]*\d+:\d+:\d+[,.]\d+ *-->[^\n]*', '', text)
            hits.extend(matches(path.name, [re.sub(r'<[^>]*>', '', body)]))
        elif suffix == '.txt':
            hits.extend(matches(path.name, [text]))
        else:
            raise ValueError(f'Expected a UTF-8 TXT, SRT or ASS file: {path.name}')
    reject(hits)

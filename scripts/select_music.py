"""Choose a licensed local track once per task; preserve the input manifest."""
from pathlib import Path
import argparse
from datetime import datetime, timezone
import hashlib
import json
import random


def select(manifest, output, library, rng=None):
    manifest, output, library = Path(manifest).resolve(), Path(output).resolve(), Path(library).resolve()
    if output.exists():
        raise ValueError('Selected task already exists; reuse it for preview and final rendering')
    task = json.loads(manifest.read_text(encoding='utf-8-sig'))
    if task.get('music'):
        raise ValueError('Task already specifies music; preserve that choice')
    catalog = json.loads((library/'来源记录.json').read_text(encoding='utf-8-sig'))
    candidates = []
    for record in catalog:
        path = (library/record['file']).resolve()
        preference = record.get('talking_head_mix_preference', {})
        if (record.get('random_enabled') is not True or record.get('full_decode') != 'passed'
                or 'rejected' in preference.get('status', '').lower()
                or record.get('license') != 'CC BY 4.0' or not record.get('source')
                or not record.get('license_url') or not record.get('artist')
                or not path.is_relative_to(library) or not path.is_file()):
            continue
        candidates.append(record)
    if not candidates:
        raise ValueError('No enabled, verified, licensed local music; inspect the library catalog')
    history_path = library/'使用历史.json'
    history = json.loads(history_path.read_text(encoding='utf-8')) if history_path.exists() else []
    recent = [row['file'] for row in history[-5:]]
    available = [r for r in candidates if r['file'] not in recent]
    # A small pool gradually relaxes the oldest exclusion, never silently fails.
    while not available and recent:
        recent.pop(0)
        available = [r for r in candidates if r['file'] not in recent]
    chosen = (rng or random.SystemRandom()).choice(available or candidates)
    music = library/chosen['file']
    if hashlib.sha256(music.read_bytes()).hexdigest() != chosen.get('sha256'):
        raise ValueError(f'Music checksum changed: {chosen["file"]}; recheck before use')
    for field in ('source', 'denoise_model', 'cover'):
        if task.get(field):
            p = Path(task[field]).expanduser()
            task[field] = str((manifest.parent/p).resolve() if not p.is_absolute() else p.resolve())
    task['music'] = str(music)
    task['music_credit'] = (f'{chosen["title"]} — {chosen["artist"]}; {chosen["source"]}; '
                            f'{chosen["license"]}; {chosen["license_url"]}; '
                            'Changes: excerpt, volume adjustment, fades and voice mix')
    preference = chosen.get('talking_head_mix_preference', {})
    if 'music_gap_db' not in task and preference.get('status') == 'user accepted' and 'music_gap_db' in preference:
        task['music_gap_db'] = preference['music_gap_db']
    task['music_selection'] = {'mode': 'random', 'title': chosen['title'], 'sha256': chosen['sha256'],
                               'avoid_recent_count': 5, 'audition': 'required after mixing'}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as handle:
        json.dump(task, handle, ensure_ascii=False, indent=2)
    history.append({'file': chosen['file'], 'title': chosen['title'], 'task': str(output),
                    'selected_at': datetime.now(timezone.utc).isoformat()})
    history_path.write_text(json.dumps(history[-200:], ensure_ascii=False, indent=2), encoding='utf-8')
    return task


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--library', type=Path, default=Path('background_muise_material'))
    args = parser.parse_args()
    try:
        task = select(args.manifest, args.output, args.library)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps({'output': str(args.output), 'selected': task['music_selection']}, ensure_ascii=False))


if __name__ == '__main__':
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()

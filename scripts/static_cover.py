"""Embed a still cover as MP4 artwork without touching the playback timeline."""
import hashlib
import re
import subprocess

import media_runtime as runtime


def resolve_cover(plan, base, output):
    """An explicit path wins. Never guess from other topics or other versions."""
    if plan.get('cover'):
        image = (base / plan['cover']).resolve()
    else:
        pair = re.fullmatch(r'(.+)_成片_(v\d+)', output.stem)
        if not pair:
            raise ValueError('Final MP4 needs a static cover. Set "cover" in the manifest.')
        image = output.with_name(f'{pair[1]}_封面_{pair[2]}.png').resolve()
    if not image.is_file():
        raise ValueError(f'Static cover not found: {image}. Set "cover" to the approved image.')
    with image.open('rb') as stream:
        header = stream.read(8)
    if header != b'\x89PNG\r\n\x1a\n' and not header.startswith(b'\xff\xd8\xff'):
        raise ValueError(f'Expected a PNG or JPEG still cover: {image}')
    return image


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def _probe(ffmpeg, path, *options):
    return runtime.check_output([ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-copyts',
                                 '-i', path, *options, '-hash', 'sha256', '-'])


def _playback(ffmpeg, path):
    # framehash in stream-copy mode includes time bases, PTS/DTS, durations and
    # packet hashes. Compare streams separately so interleaving is irrelevant.
    result = {}
    for kind, selector in [('video', '0:V'), ('audio', '0:a')]:
        packets = _probe(ffmpeg, path, '-map', selector, '-c', 'copy', '-f', 'framehash')
        result[kind + '_packets_and_timing_sha256'] = hashlib.sha256(packets).hexdigest()
    first = _probe(ffmpeg, path, '-map', '0:V:0', '-frames:v', '1', '-pix_fmt', 'rgb24',
                   '-f', 'hash')
    result['first_frame_rgb_sha256'] = first.decode().strip().removeprefix('SHA256=')
    return result


@runtime.media_job()
def embed(source, image, target, ffmpeg, log):
    """Remux a skill MP4, excluding any old artwork, and verify the result."""
    expected = digest(image)
    with log.open('wb') as output:
        runtime.run([ffmpeg, '-hide_banner', '-nostdin', '-xerror', '-i', image,
                     '-map', '0:v:0', '-frames:v', '1', '-f', 'null', '-'],
                    stdout=output, stderr=subprocess.STDOUT, check=True)
        runtime.run([ffmpeg, '-hide_banner', '-nostdin', '-n', '-i', source, '-i', image,
                     '-map', '0:V:0', '-map', '0:a:0', '-map', '1:v:0', '-c', 'copy',
                     '-map_metadata', '0', '-disposition:v:1', 'attached_pic',
                     '-movflags', '+faststart', target], stdout=output, stderr=subprocess.STDOUT,
                    check=True)
    # v:1 must contain this exact image and must be excluded from V (playback).
    artwork = _probe(ffmpeg, target, '-map', '0:v:1', '-c', 'copy', '-f', 'hash')
    if artwork.strip() != f'SHA256={expected}'.encode():
        raise RuntimeError('Embedded artwork differs from the approved cover')
    playback = _playback(ffmpeg, source)
    if _playback(ffmpeg, target) != playback:
        raise RuntimeError('Cover remux changed the first frame, playback packets or timing')
    return {'cover_embedded': True, 'cover': str(image), 'cover_sha256': expected,
            'cover_mode': 'attached_pic', 'playback_unchanged': True, **playback}

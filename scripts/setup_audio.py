"""Install a pinned RNNoise model locally; no videos/audio are uploaded."""
from pathlib import Path
import argparse
import hashlib
import json
import urllib.request

MODEL_BASE = 'https://raw.githubusercontent.com/richardpl/arnndn-models/0fda24c46d78f0207d820bb970fbe85c1971b39c/'
FILES = {
    'std.rnnn': (MODEL_BASE + 'std.rnnn', '6b8943dc4a9b6b24425873992a44f29c0577503276456af46a8854774faeb294'),
    'COPYING': ('https://raw.githubusercontent.com/xiph/rnnoise/v0.2/COPYING',
                '45d37ca1cdb278c088e1aa85e0e65ca3a534ed86a28dcc96ca16810248a61d35'),
}


def install(directory):
    payloads = {}
    for name, (url, digest) in FILES.items():
        path = directory / name
        if path.exists():
            payload = path.read_bytes()
        else:
            request = urllib.request.Request(url, headers={'User-Agent': 'cut-video-tools-audio-setup'})
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = response.read(2_000_000)
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError(f'Checksum mismatch for {name}; refusing to install or overwrite')
        payloads[name] = payload
    directory.mkdir(parents=True, exist_ok=True)
    for name, payload in payloads.items():
        path = directory / name
        if not path.exists():
            with path.open('xb') as output:
                output.write(payload)
    record = {'model': str((directory / 'std.rnnn').resolve()),
              'origin': 'Original Xiph RNNoise model, FFmpeg text format',
              'sources': {name: {'url': url, 'sha256': sha} for name, (url, sha) in FILES.items()},
              'license': 'RNNoise BSD license; see COPYING', 'processing': 'local only'}
    (directory / 'source.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=Path('models/rnnoise'))
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.directory.resolve()), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')

"""Serialize media work and bound FFmpeg's per-codec/filter thread pools."""
from contextlib import contextmanager
from pathlib import Path
import errno
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

CODEC_THREADS = 2
FILTER_THREADS = 1
LIMITS = {'parallel_videos': 1, 'codec_threads': CODEC_THREADS,
          'filter_threads': FILTER_THREADS}
_mutex = threading.RLock()
_depth = 0


@contextmanager
def media_job():
    """Hold one OS lock through a whole video's processing and verification.

    Copies of the skill using the same user/temp directory share this lock.
    The OS releases it on process exit; keep the file to avoid inode races.
    """
    global _depth
    with _mutex:
        if _depth:
            _depth += 1
            try:
                yield
            finally:
                _depth -= 1
            return
        path = Path(tempfile.gettempdir()) / 'cut-video-tools-media.lock'
        with path.open('a+b') as handle:
            if not os.fstat(handle.fileno()).st_size:
                handle.write(b'\0')
                handle.flush()
            waiting = False
            while True:
                try:
                    handle.seek(0)
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if not waiting:
                        print('Waiting for the active video task to finish...', file=sys.stderr, flush=True)
                        waiting = True
                    time.sleep(.2)
            _depth = 1
            try:
                yield
            finally:
                _depth = 0
                handle.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def limit_threads(command):
    """Normalize the single-output FFmpeg commands used by this skill.

    FFmpeg codec options apply to the next input/output, so every input and
    the output need their own setting. Filter options are global. This is
    not a generic parser for arbitrary multi-output FFmpeg command lines.
    """
    command = [str(value) for value in command]
    if len(command) < 3 or '-i' not in command:
        raise ValueError('Expected a single-output FFmpeg command with at least one input')
    result = [command[0], '-filter_threads', str(FILTER_THREADS),
              '-filter_complex_threads', str(FILTER_THREADS)]
    i = 1
    while i < len(command) - 1:
        token = command[i]
        if re.fullmatch(r'-threads(?::[^=]+)?|-filter_threads|-filter_complex_threads', token):
            i += 2
            continue
        if token == '-i':
            result.extend(['-threads', str(CODEC_THREADS), '-i', command[i+1]])
            i += 2
            continue
        result.append(token)
        i += 1
    result.extend(['-threads', str(CODEC_THREADS), command[-1]])
    return result


def run(command, **kwargs):
    with media_job():
        return subprocess.run(limit_threads(command), **kwargs)


def check_output(command, **kwargs):
    with media_job():
        return subprocess.check_output(limit_threads(command), **kwargs)


@contextmanager
def open_process(command, **kwargs):
    """Keep the lock until a streaming FFmpeg child exits, including errors."""
    with media_job():
        process = subprocess.Popen(limit_threads(command), **kwargs)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()

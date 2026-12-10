from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))


class MediaRuntimeTests(unittest.TestCase):
    def runtime(self):
        import media_runtime
        return media_runtime

    def test_limits_apply_to_each_input_and_output_without_changing_filter(self):
        runtime = self.runtime()
        graph = '[0:v]scale=320:568[v]'
        command = ['ffmpeg', '-threads', '8', '-i', 'voice.mp4',
                   '-threads:a', '16', '-stream_loop', '-1', '-i', 'music.wav',
                   '-filter_complex_threads', '8', '-filter_complex', graph,
                   '-filter_threads', '6', '-c:v', 'libx264', '-threads:v:0', '12', 'out.mp4']
        result = runtime.limit_threads(command)
        for i, value in enumerate(result):
            if value == '-i':
                self.assertEqual(result[i-2:i], ['-threads', '2'])
        self.assertEqual(result[-3:], ['-threads', '2', 'out.mp4'])
        self.assertEqual(result[result.index('-filter_complex')+1], graph)
        self.assertEqual(result[result.index('-filter_threads')+1], '1')
        self.assertEqual(result[result.index('-filter_complex_threads')+1], '1')
        self.assertNotIn('-threads:a', result)
        self.assertNotIn('-threads:v:0', result)
        self.assertEqual(command[2], '8', 'Caller command must not be mutated')

    def wait_file(self, path, process):
        deadline = time.monotonic() + 8
        while not path.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(process.communicate()[1])
            time.sleep(.02)
        self.assertTrue(path.exists(), str(path))

    def start_worker(self, folder, mode):
        code = '''
from pathlib import Path
import sys, time
sys.path.insert(0, sys.argv[1])
import media_runtime as runtime
root, mode = Path(sys.argv[2]), sys.argv[3]
(root / (mode + '-attempt')).touch()
with runtime.media_job():
    (root / (mode + '-entered')).touch()
    if mode == 'holder':
        while not (root / 'release').exists():
            time.sleep(.02)
    (root / (mode + '-finished')).touch()
'''
        proc = subprocess.Popen([sys.executable, '-c', code, str(SCRIPTS), str(folder), mode],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        return proc

    def test_two_processes_do_not_overlap_and_terminated_owner_releases_lock(self):
        self.runtime()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            holder = self.start_worker(root, 'holder')
            self.wait_file(root / 'holder-entered', holder)
            waiter = self.start_worker(root, 'waiter')
            self.wait_file(root / 'waiter-attempt', waiter)
            time.sleep(.15)
            self.assertFalse((root / 'waiter-entered').exists())
            holder.terminate()
            holder.communicate(timeout=5)
            waiter.communicate(timeout=8)
            self.assertEqual(waiter.returncode, 0)
            self.assertTrue((root / 'waiter-finished').exists())

    def test_nested_calls_and_exception_release_lock(self):
        runtime = self.runtime()
        with self.assertRaisesRegex(ValueError, 'fixture'):
            with runtime.media_job():
                with runtime.media_job():
                    raise ValueError('fixture')
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.start_worker(Path(tmp), 'waiter')
            proc.communicate(timeout=8)
            self.assertEqual(proc.returncode, 0)


if __name__ == '__main__':
    unittest.main()

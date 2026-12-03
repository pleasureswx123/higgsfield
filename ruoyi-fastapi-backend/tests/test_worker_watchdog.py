"""用真实子进程验证心跳停顿后的接管，以及显式停止不会拉起下一代。"""
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event, Timer

from module_higgsfield.worker_watchdog import supervise


class WorkerWatchdogTests(unittest.TestCase):
    def test_hung_worker_replaced_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            script = directory / 'worker.py'
            script.write_text("""
import asyncio, os, socket, sys, time
from pathlib import Path

async def main():
    directory = Path(sys.argv[1])
    port_file = directory / 'port'
    with socket.socket() as sock:
        port = int(port_file.read_text()) if port_file.exists() else 0
        sock.bind(('127.0.0.1', port))
        sock.listen()
        with (directory / 'runs').open('a') as log:
            print(os.getpid(), file=log)
        (directory / 'status.json').touch()
        if not port:
            port_file.write_text(str(sock.getsockname()[1]))
            time.sleep(60)
        else:
            (directory / 'stop').touch()

asyncio.run(main())
""", encoding='utf-8')
            stopping = Event()
            timer = Timer(8, stopping.set)
            timer.start()
            try:
                supervise([sys.executable, str(script), temporary], directory, stopping,
                          startup=3, stale=0.4, interval=0.05, backoff=0.02)
            finally:
                timer.cancel()
            self.assertTrue((directory / 'stop').exists())
            first, second = (directory / 'runs').read_text().splitlines()
            self.assertNotEqual(first, second)

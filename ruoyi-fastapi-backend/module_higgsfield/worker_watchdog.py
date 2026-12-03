"""在独立进程中监督图片、视频工作器，事件循环卡死时重建子进程。"""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from threading import Event


def heartbeat_stamp(path):
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return None


def kill_worker(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        # Windows 虚拟环境可能经启动器间接运行 Python，必须一同回收子进程。
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], check=False,
                       stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        process.kill()
    process.wait(timeout=10)


def supervise(command, directory, stopping, *, startup=90, stale=45, interval=1, backoff=5):
    directory.mkdir(parents=True, exist_ok=True)
    status = directory / 'status.json'
    stop_file = directory / 'stop'
    while not stopping.is_set() and not stop_file.exists():
        previous = heartbeat_stamp(status)
        deadline = time.monotonic() + startup
        process = subprocess.Popen(command)
        signalled = False
        try:
            while process.poll() is None:
                if stopping.is_set() and not signalled:
                    # 容器停止时由工作器按原有流程排空，避免留下永久停止标记。
                    if os.name == 'nt':
                        stop_file.touch()
                    else:
                        process.terminate()
                    signalled = True
                current = heartbeat_stamp(status)
                if current is not None and current != previous:
                    previous = current
                    deadline = time.monotonic() + stale
                if time.monotonic() >= deadline:
                    print('工作器心跳中断，正在回收进程。', file=sys.stderr, flush=True)
                    break
                time.sleep(interval)
        finally:
            kill_worker(process)
        if stop_file.exists() or stopping.wait(backoff):
            break
        print('工作器已退出，正在重新启动。', file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--control-dir', required=True, type=Path)
    args, _ = parser.parse_known_args()
    stopping = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopping.set())
    supervise([sys.executable, '-m', 'module_higgsfield.worker', *sys.argv[1:]], args.control_dir, stopping)


if __name__ == '__main__':
    main()

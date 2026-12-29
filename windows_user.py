"""Start a single power.py wave through the same user's ordinary desktop shell."""
import argparse
import ctypes
import os
import json
from pathlib import Path
import subprocess
import sys
import time


def check(value):
    if not value:
        raise RuntimeError('expected same-session non-elevated desktop; inspect wave before continuing')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('wave', type=Path)
    parser.add_argument('mode', choices=['standard','max','research'])
    parser.add_argument('jobs', type=Path)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    wave = args.wave.resolve()
    jobs = args.jobs.resolve(strict=True)
    log = wave.with_name(wave.name+'.dispatch.log')
    result = wave.with_name(wave.name+'.dispatch.rc')
    script = Path(__file__).resolve()
    check(os.name == 'nt' and not wave.exists() and not result.exists())
    if args.child:
        check(not ctypes.windll.shell32.IsUserAnAdmin())
        with log.open('xb') as f:
            rc = subprocess.run([sys.executable, '-I','-B','-X','utf8',script.with_name('power.py'),
                                 wave,'start',args.mode,jobs], stdout=f, stderr=subprocess.STDOUT).returncode
        with result.open('x') as f:
            f.write(str(rc))
        return rc
    import pythoncom
    import win32api
    import win32com.client as com
    import win32process
    import win32security as sec
    def token(pid):
        handle = win32api.OpenProcess(4096, False, pid)
        t = sec.OpenProcessToken(handle, 8)
        get = lambda name: sec.GetTokenInformation(t, name)
        return (get(sec.TokenUser)[0], get(sec.TokenSessionId), get(sec.TokenElevation))
    check(not log.exists())
    hwnd = ctypes.windll.user32.GetShellWindow()
    check(hwnd)
    owner = token(win32process.GetWindowThreadProcessId(hwnd)[1])
    check(owner[:2] == token(os.getpid())[:2] and not owner[2])
    wins = com.Dispatch('Shell.Application').Windows()
    empty = com.VARIANT(pythoncom.VT_VARIANT | pythoncom.VT_BYREF, 0)
    out = com.VARIANT(pythoncom.VT_I4 | pythoncom.VT_BYREF, 0)
    desktop = wins.FindWindowSW(empty, empty, 8, out, 1).Document.Application
    params = subprocess.list2cmdline(['-I','-B',script,wave,args.mode,jobs,'--child'])
    desktop.ShellExecute(sys.executable, params, str(wave.parent), 'open', 0)
    start = time.monotonic()
    deadline = start + 1260 * (1 + len(json.loads(jobs.read_bytes())))
    while not result.exists() or not result.stat().st_size:
        time.sleep(0.5)
        check(log.exists() or time.monotonic()-start < 20)
        check(time.monotonic() < deadline)
    print(log.read_text(encoding='utf8',errors='replace')[-2048:])
    return int(result.read_text())


if __name__ == '__main__':
    sys.exit(main())

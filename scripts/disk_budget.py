import os
import shutil
import stat
import threading
import time


GIB = 1024**3


def scratch_usage(root):
    paths = [root]
    seen = set()
    total = 0
    while paths:
        path = paths.pop()
        try:
            info = os.lstat(path)
            is_dir = stat.S_ISDIR(info.st_mode)
            if is_dir or info.st_nlink > 1:
                key = (info.st_dev, info.st_ino)
                if key in seen:
                    continue
                seen.add(key)
            if is_dir:
                with os.scandir(path) as entries:
                    paths.extend(entry.path for entry in entries)
            total += info.st_blocks * 512
        except FileNotFoundError:
            continue
    return total


class DiskBudget:
    def __init__(self, path, min_free_gib, scratch_root=None, max_scratch_gib=0):
        self.path = path
        self.min_free = min_free_gib * GIB
        self.scratch_root = scratch_root
        self.max_scratch = max_scratch_gib * GIB
        self.next_scan = 0
        self.scratch = 0
        self.lock = threading.Lock()

    def scratch_full(self, reserve):
        return self.max_scratch and self.scratch + reserve >= self.max_scratch

    def wait(self, reserve=0, *, path=None):
        path = self.path if path is None else path
        with self.lock:
            paused = False
            while True:
                now = time.monotonic()
                if self.scratch_root is not None and (now >= self.next_scan or self.scratch_full(reserve)):
                    self.scratch = scratch_usage(self.scratch_root)
                    self.next_scan = time.monotonic() + 60
                if self.scratch_full(reserve):
                    raise RuntimeError(
                        f"Scratch budget exhausted at {self.scratch_root}: "
                        f"{self.scratch / GIB:.1f} GiB used + {reserve / GIB:g} GiB reserved "
                        f"against a {self.max_scratch / GIB:g} GiB cap. Free scratch space before resuming."
                    )
                free = shutil.disk_usage(path).free
                if free >= self.min_free + reserve:
                    if paused:
                        print("Disk budget restored; resuming evaluation.", flush=True)
                    return
                if not paused:
                    print(f"Pausing evaluation for disk budget: {free / GIB:.1f} GiB free at {path}, "
                          f"{self.scratch / GIB:.1f} GiB scratch used.", flush=True)
                    paused = True
                time.sleep(60)

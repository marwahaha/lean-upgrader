#!/usr/bin/env python3
"""Node-local copy of a Lean toolchain, so lean opens its ~12k toolchain files on NVMe, not NFS.

The .olean/.ir bytes come from the workspace pack (scripts/olean_pack.py, already on local disk);
only bin/ and the shared libraries are copied from NFS. The pack index is then pointed at the
local paths so shim/olean_pack.c keeps serving them from the pack.
  scripts/local_toolchain.py NFS_TOOLCHAIN LOCAL_TOOLCHAIN WS/olean.pack
"""
import os
import shutil
import sys

from olean_pack import EXTS

SKIP = EXTS + (".a", ".ilean", ".hash")


def main():
    src, dst, pack = sys.argv[1:4]
    src, dst = os.path.realpath(src), os.path.abspath(dst)
    idx = pack + ".idx"
    entries = [l.rstrip("\n").split("\t") for l in open(idx)]
    if not os.path.exists(os.path.join(dst, ".ready")):
        tmp = dst + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        for root, dirs, files in os.walk(src):
            rel = os.path.relpath(root, src)
            if rel == "src":
                dirs[:] = []
                continue
            os.makedirs(os.path.join(tmp, rel), exist_ok=True)
            for f in files:
                s, d = os.path.join(root, f), os.path.join(tmp, rel, f)
                if os.path.islink(s):
                    os.symlink(os.readlink(s), d)
                elif not f.endswith(SKIP):
                    shutil.copyfile(s, d)
                    os.chmod(d, os.stat(s).st_mode & 0o777)
        n = 0
        with open(pack, "rb") as p:
            for off, size, path in entries:
                for pre in (src, dst):
                    if path.startswith(pre + "/"):
                        d = os.path.join(tmp, path[len(pre) + 1:])
                        os.makedirs(os.path.dirname(d), exist_ok=True)
                        p.seek(int(off))
                        with open(d, "wb") as o:
                            o.write(p.read(int(size)))
                        n += 1
        if not n:
            sys.exit(f"no {src} files in {idx}")
        shutil.rmtree(dst, ignore_errors=True)
        os.rename(tmp, dst)
        open(os.path.join(dst, ".ready"), "w").close()
        print(f"{dst}: {n} files from pack", file=sys.stderr)
    if any(path.startswith(src + "/") for _, _, path in entries):
        with open(idx + ".tmp", "w") as o:
            for off, size, path in entries:
                if path.startswith(src + "/"):
                    path = dst + path[len(src):]
                o.write(f"{off}\t{size}\t{path}\n")
        os.replace(idx + ".tmp", idx)


if __name__ == "__main__":
    main()

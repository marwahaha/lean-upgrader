#!/usr/bin/env python3
"""Concatenate the .olean/.ir files under DIRS into one 64 KiB-aligned pack for shim/olean_pack.c.

  scripts/olean_pack.py OUT.pack DIR... -> OUT.pack + OUT.pack.idx ("offset<TAB>size<TAB>realpath", sorted)
  scripts/olean_pack.py --split N OUT.pack -> OUT.pack.d/{0..N-1}.pack(.idx), files dealt round-robin

Split packs because every process maps ~20k ranges of the pack: with ~120 processes on one file,
the kernel serializes all those mappings on that file's i_mmap lock (grace builds ran at ~60% sys).
"""
import os, sys

ALIGN = 1 << 16
EXTS = (".olean", ".olean.server", ".olean.private", ".ir", ".ir.sig")


def split(n, pack):
    d = pack + ".d"
    if os.path.exists(os.path.join(d, ".ready")):
        return
    os.makedirs(d, exist_ok=True)
    ents = [l.rstrip("\n").split("\t") for l in open(pack + ".idx")]
    with open(pack, "rb") as r:
        for k in range(n):
            idx, off = [], 0
            with open(f"{d}/{k}.pack", "wb") as w:
                for o, size, p in ents[k::n]:
                    r.seek(int(o))
                    data = r.read(int(size))
                    w.write(data + b"\0" * (-len(data) % ALIGN))
                    idx.append(f"{off}\t{size}\t{p}\n")
                    off += len(data) + (-len(data) % ALIGN)
            with open(f"{d}/{k}.pack.idx", "w") as f:
                f.writelines(idx)
    open(os.path.join(d, ".ready"), "w").close()
    print(f"{d}: {len(ents)} files in {n} packs", file=sys.stderr)


def main():
    if sys.argv[1] == "--split":
        return split(int(sys.argv[2]), sys.argv[3])
    out, dirs = sys.argv[1], sys.argv[2:]
    files = sorted({os.path.realpath(os.path.join(r, f)) for d in dirs for r, _, fs in os.walk(d, followlinks=True)
                    for f in fs if f.endswith(EXTS)}, key=os.fsencode)
    idx, off = [], 0
    with open(out + ".tmp", "wb") as w:
        for p in files:
            with open(p, "rb") as r:
                data = r.read()
            w.write(data)
            pad = -len(data) % ALIGN
            w.write(b"\0" * pad)
            idx.append(f"{off}\t{len(data)}\t{p}\n")
            off += len(data) + pad
    with open(out + ".idx.tmp", "w") as f:
        f.writelines(idx)
    os.replace(out + ".tmp", out); os.replace(out + ".idx.tmp", out + ".idx")
    print(f"{out}: {len(files)} files, {off / 1e9:.1f} GB", file=sys.stderr)


if __name__ == "__main__":
    main()

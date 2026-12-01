// LD_PRELOAD shim: load .olean files into anonymous memory instead of file-backed mmap.
//
// Lean mmaps every imported .olean (and .olean.server/.private, .ir, .ir.sig) at a fixed base address and keeps
// the mapping for the whole run, so each mapping pins a kernel `struct file`. A file importing a
// slice of Mathlib holds ~22k of them; Empire AI compute nodes have fs.file-max=131072, which caps
// a node at a handful of concurrent Lean processes. Here the same address range is mapped
// anonymously and filled with pread(): Lean sees an identical mapping at the requested address
// (no relocation), and no file reference survives. Cost: pages are private per process instead
// of shared page cache (RSS grows by the size of the imported oleans).
//
//   gcc -O2 -shared -fPIC -o olean_nommap.so olean_nommap.c -ldl
//   LD_PRELOAD=$PWD/olean_nommap.so lean ...
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static void *(*real_mmap)(void *, size_t, int, int, int, off_t);

static int is_olean(int fd) {
    char link[64], path[4096];
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, path, sizeof path - 1);
    if (n <= 0) return 0;
    path[n] = 0;
    return strstr(path, ".olean") || strstr(path, ".ir");   // also .ir / .ir.sig (module system)
}

void *mmap(void *addr, size_t len, int prot, int flags, int fd, off_t off) {
    if (!real_mmap) real_mmap = dlsym(RTLD_NEXT, "mmap");
    if (fd < 0 || !(flags & MAP_PRIVATE) || off != 0 || !is_olean(fd))
        return real_mmap(addr, len, prot, flags, fd, off);
    void *p = real_mmap(addr, len, prot | PROT_WRITE, flags | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) return p;
    size_t done = 0;
    while (done < len) {
        ssize_t r = pread(fd, (char *)p + done, len - done, (off_t)done);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) break;  // short file: the rest stays zero, as with a file mapping past EOF
        done += (size_t)r;
    }
    if (!(prot & PROT_WRITE)) mprotect(p, len, prot);
    return p;
}
void *mmap64(void *addr, size_t len, int prot, int flags, int fd, off_t off)
    __attribute__((alias("mmap")));

import re
from bisect import bisect_right
from difflib import SequenceMatcher


RADIUS = 40
DECL = re.compile(r"^(?:@\[[^\n]*\]\s*)?(?:(?:private|protected|noncomputable|unsafe|partial)\s+)*"
                  r"(?:theorem|lemma|def|abbrev|example|instance|structure|class|inductive|opaque)\b")
POSITION = re.compile(r"^(?:.*?\.lean:)?(\d+):\d+:\s")
QUOTED = re.compile(r"`([\w'.]+)`")
HEADER = re.compile(r"^(?:(?:public|private|meta)\s+)*(?:import|module|prelude)\b")
FROM_VERSION = "v4.33.1"
TO_VERSION = "v4.34.0"
VERSION = re.compile(r"v?[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)*")


def migration_versions(row):
    versions = row.get("from", FROM_VERSION), row.get("to", TO_VERSION)
    if not all(isinstance(version, str) and VERSION.fullmatch(version) for version in versions):
        raise ValueError("Expected Lean versions such as v4.33.1 and v4.34.0")
    return {key: "v" + version.removeprefix("v") for key, version in zip(("from", "to"), versions)}


def migration_header(from_version, to_version):
    return f"-- Upgrade Lean/Mathlib {from_version} -> {to_version}\n"


def diagnostics(errors):
    if isinstance(errors, str):
        errors = re.split(r"\n(?=(?:.*?\.lean:)?\d+:\d+:\s)", errors) if errors else []
    for error in errors:
        if isinstance(error, dict):
            yield int(error.get("line") or 0), str(error.get("msg", ""))
        else:
            text = str(error)
            match = POSITION.match(text)
            yield int(match[1]) if match else 0, text[match.end():] if match else text


def ranges(lines, spans):
    starts = [i for i, line in enumerate(lines) if DECL.match(line)]
    expanded = []
    for lo, hi in sorted(spans):
        a, b = max(0, lo - RADIUS), min(len(lines), hi + RADIUS)
        decl = bisect_right(starts, lo)
        if decl:
            start = starts[decl - 1]
            end = starts[decl] if decl < len(starts) else len(lines)
            if lo < end and hi <= end and end - start <= 2 * RADIUS:
                a, b = start, end
        expanded.append((a, b))
    return merge_overlapping(expanded)


def merge_overlapping(spans):
    bounds = []
    for a, b in sorted(spans):
        if bounds and a < bounds[-1][1]:
            bounds[-1] = (bounds[-1][0], max(b, bounds[-1][1]))
        else:
            bounds.append((a, b))
    return bounds


def diagnostic_windows(source, errors):
    lines = source.splitlines(keepends=True)
    spans = []
    for n, message in diagnostics(errors):
        if 0 < n <= len(lines):
            spans.append((n - 1, n))
        elif not n:
            for name in QUOTED.findall(message):
                match = re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])", source)
                if match:
                    line = source.count("\n", 0, match.start())
                    spans.append((line, line + 1))
                    break
    if not spans and lines:
        spans = [(0, 1)]
    return ranges(lines, spans)


def diff_windows(before, after, *, narrow=False):
    left, right = before.splitlines(keepends=True), after.splitlines(keepends=True)
    prefix = 0
    while prefix < min(len(left), len(right)) and left[prefix] == right[prefix]:
        prefix += 1
    end_left, end_right = len(left), len(right)
    while min(end_left, end_right) > prefix and left[end_left - 1] == right[end_right - 1]:
        end_left, end_right = end_left - 1, end_right - 1
    changes = [(a + prefix, b + prefix, right[c + prefix:d + prefix])
               for tag, a, b, c, d in SequenceMatcher(None, left[prefix:end_left],
                                                       right[prefix:end_right]).get_opcodes() if tag != "equal"]
    windows = []
    if narrow:
        spans = [(max(0, a - 1), a) if a == b == len(left) else (a, max(a + 1, b))
                 for a, b, _ in changes]
        bounds = merge_overlapping(spans)
    else:
        bounds = ranges(left, [(a, b) for a, b, _ in changes])
    assigned = [[] for _ in bounds]
    for a, b, content in changes:
        i = next(i for i in range(len(bounds) - 1, -1, -1) if bounds[i][0] <= a and b <= bounds[i][1])
        assigned[i].append((a, b, content))
    for (start, end), local in zip(bounds, assigned):
        if not local:
            continue
        result = left[start:end]
        for a, b, content in reversed(local):
            result[a - start:b - start] = content
        windows.append((start, end, "".join(result)))
    return windows


def window_prompt(source, errors, start, end, hints="", *, other_windows=(), residual=False,
                  from_version=FROM_VERSION, to_version=TO_VERSION, version_header=False):
    lines = source.splitlines(keepends=True)
    imports = "".join(line for line in lines if HEADER.match(line.rstrip()))
    positioned = list(diagnostics(errors))
    relevant = [f"{n}: {msg}" if n else msg for n, msg in positioned if not n or start < n <= end]
    if residual and not relevant and positioned:
        line, message = min(positioned, key=lambda error: min(abs(error[0] - start - 1), abs(error[0] - end)))
        relevant = [f"{line}: {message}"]
    numbered = "\n".join(f"{i + 1}: {lines[i].rstrip(chr(10)).rstrip(chr(13))}" for i in range(start, end))
    context = []
    for a, b in other_windows:
        if (a, b) == (start, end):
            continue
        snippet = lines[a:b]
        excerpt = [line.rstrip()[:160] for line in (snippet if len(snippet) <= 4 else snippet[:2] + snippet[-2:])]
        if len(snippet) > 4:
            excerpt.insert(2, "…")
        context.append(f"Lines {a + 1}–{b}:\n" + "\n".join(excerpt))
    other = "Other windows in the original file (read-only excerpts):\n" + "\n\n".join(context) + "\n\n" if context else ""
    source_version, target_version = from_version.removeprefix("v"), to_version.removeprefix("v")
    instruction = (f"Repair this rules-applied window so it compiles on Lean {target_version}." if residual else
                   f"Migrate the Lean {source_version} window to Lean {target_version}.")
    header = migration_header(from_version, to_version) if version_header else ""
    return (
        f"{header}{instruction} Preserve its meaning. "
        "Output only the replacement Lean text for the numbered window, without line numbers. "
        "The file header is read-only unless it appears in the window.\n\n"
        f"{hints}File imports/header:\n{imports}\n"
        f"Lean {target_version} compiler errors:\n{chr(10).join(relevant)}\n\n"
        f"{other}Source window (lines {start + 1}–{end}):\n{numbered}\n\nReplacement:\n"
    )


def stitch(source, replacements):
    lines = source.splitlines(keepends=True)
    output, cursor = [], 0
    for start, end, text in sorted(replacements):
        if not cursor <= start <= end <= len(lines):
            raise ValueError("Overlapping or out-of-range Lean replacement windows")
        output.extend(lines[cursor:start])
        if text:
            output.append(text if end == len(lines) or text.endswith(("\n", "\r")) else text + "\n")
        cursor = end
    output.extend(lines[cursor:])
    return "".join(output)

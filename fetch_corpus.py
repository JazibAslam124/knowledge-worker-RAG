"""Downloads the Pydantic documentation (MIT licensed) at a pinned commit and writes a cleaned
copy to knowledge-base/pydantic/. Run once:  python fetch_corpus.py

Pinned to one commit on purpose: the test questions in tests.jsonl expect this exact text.
"""
import argparse
import html
import io
import re
import tarfile
import urllib.request
from pathlib import Path

REPO = "pydantic/pydantic"
COMMIT = "42b926def1c5980216035d0144c5f365fbd8791b"  # docs as of 2026-12-14
URL = f"https://codeload.github.com/{REPO}/tar.gz/{COMMIT}"

SECTIONS = ("concepts", "integrations", "examples", "errors", "internals")
TOP_LEVEL = {"index.md", "install.md", "why.md", "migration.md", "version-policy.md"}

FENCE = re.compile(r"^\s*```")
ADMONITION = re.compile(r'^\s*(?:!!!|\?\?\?\+?)\s+(\w+)(?:\s+(?:"(.*)"|(.+)))?\s*$')
VERSION = re.compile(r"^\s*///\s*version-(added|changed|removed)\s*\|\s*(\S+)\s*$")
TAB = re.compile(r'^\s*===\s+".*"\s*$')


def mask_code(line):
    """Replace inline `code` with placeholders so link/html clean-up can't touch it."""
    spans = []

    def keep(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    return re.sub(r"`[^`]*`", keep, line), spans


def clean_inline(line):
    line, spans = mask_code(line)
    line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)          # images
    line = re.sub(r"<!--.*?-->", "", line)                      # html comments
    line = re.sub(r"\[\]\(\)", "", line)                      # empty anchor links
    line = re.sub(r"\s*\{#[\w\-]+\}", "", line)               # heading anchors
    line = re.sub(r"</?[a-zA-Z][^>]*>", "", line)              # html tags
    line = re.sub(r"\[([^\]]+)\]\[[\w.\-]*\]", r"\1", line)    # [text][autoref] -> text
    line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)       # [text](url) -> text
    line = html.unescape(line)
    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], line)


def clean(text):
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)  # front matter
    out, in_code, skipping, stack = [], False, False, []

    for line in text.splitlines():
        lead = len(line) - len(line.lstrip())

        if not in_code:
            if skipping:  # body of a "??? api" block: only links to the API reference
                if not line.strip() or lead >= 4:
                    continue
                skipping = False
            if line.strip():  # leaving admonition/tab blocks when indentation drops back
                while stack and lead <= stack[-1]:
                    stack.pop()

        dedent = 4 * len(stack)
        body = line[dedent:] if line.startswith(" " * dedent) else line.lstrip()

        if FENCE.match(line):
            in_code = not in_code
            out.append(re.sub(r"^(\s*```\w*)\s+\{.*\}\s*$", r"\1", body))
            continue
        if in_code:
            out.append(re.sub(r"\s*#\s*\(\d+\)!", "", body))
            continue

        v = VERSION.match(line)
        if v:
            what = {"added": "Added in", "changed": "Changed in", "removed": "Removed in"}[v.group(1)]
            out.append(f"*{what} {v.group(2)}{':' if v.group(1) == 'changed' else '.'}*")
            continue
        if line.strip() == "///" or re.match(r"^\s*\{\s*\.[\w\- ]+\}\s*$", line):  # block end, { .annotate }
            continue
        if re.match(r"^\s*\?\?\? api\b", line):
            skipping = True
            continue
        m = ADMONITION.match(line)
        if m:
            label = m.group(1).capitalize()
            title = m.group(2) or m.group(3)
            out.append(f"**{label}{': ' + title if title else ''}**")
            stack.append(lead)
            continue
        if TAB.match(line):
            stack.append(lead)
            continue
        if line.lstrip().startswith(":::") or "{{" in line or "{%" in line or line.strip() == "---":
            continue
        out.append(clean_inline(body))

    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def wanted(rel):
    parts = rel.split("/")
    if len(parts) == 1:
        return rel in TOP_LEVEL
    return parts[0] in SECTIONS


def main(out_dir):
    out_dir = Path(out_dir)
    print(f"downloading {URL}")
    with urllib.request.urlopen(URL, timeout=120) as resp:
        data = resp.read()
    print(f"  {len(data) / 1e6:.1f} MB")

    written, chars = 0, 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            parts = member.name.split("/", 1)
            path = parts[1] if len(parts) > 1 else ""
            if path == "LICENSE":
                (out_dir).mkdir(parents=True, exist_ok=True)
                (out_dir / "LICENSE").write_bytes(tar.extractfile(member).read())
            if not (path.startswith("docs/") and path.endswith(".md")):
                continue
            rel = path[len("docs/"):]
            if not wanted(rel):
                continue
            cleaned = clean(tar.extractfile(member).read().decode("utf-8"))
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(cleaned, encoding="utf-8")
            written += 1
            chars += len(cleaned)

    (out_dir / "SOURCE").write_text(
        f"Pydantic documentation, https://github.com/{REPO}, commit {COMMIT}.\n"
        "MIT License (see LICENSE). Lightly cleaned: mkdocs markup, HTML and autogenerated API stubs removed.\n",
        encoding="utf-8",
    )
    print(f"wrote {written} files ({chars / 1024:.0f} KB of text) to {out_dir}")

    others = [p.name for p in out_dir.parent.iterdir() if p.is_dir() and p != out_dir]
    if others:
        print(f"\nWARNING: knowledge-base/ also contains {others}.\n"
              "ingest.py indexes everything in that folder, so move or delete them if you want a clean corpus.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fetch and clean the Pydantic docs as a RAG corpus")
    ap.add_argument("--out", default=str(Path(__file__).with_name("knowledge-base") / "pydantic"))
    main(ap.parse_args().out)
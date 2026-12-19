import argparse
import json
import re
from pathlib import Path

import rag

DEFAULT_DIR = Path(__file__).with_name("knowledge-base")
FENCE = re.compile(r"^\s*```")
HEADING = re.compile(r"^(#{1,3})\s+(.*\S)\s*$")  # only h1-h3 start a new section


def sections(text):
    """Split markdown into (heading, body) pieces at headings that are not inside code blocks."""
    out, heading, buf, in_code = [], "", [], False
    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        m = None if in_code else HEADING.match(line)
        if m:
            out.append((heading, "\n".join(buf)))
            heading, buf = m.group(2), []
        else:
            buf.append(line)
    out.append((heading, "\n".join(buf)))
    return [(h, b) for h, b in out if b.strip()]


def blocks(text):
    """Paragraphs separated by blank lines, except that a fenced code block stays in one piece."""
    out, cur, in_code = [], [], False
    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        if not line.strip() and not in_code:
            if cur:
                out.append("\n".join(cur))
                cur = []
        else:
            cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return out


def split_code(block, size):
    """Cut a long fenced code block at line boundaries and re-wrap each piece in its own fence."""
    lines = block.splitlines()
    closed = len(lines) > 1 and FENCE.match(lines[-1])
    opener, closer = lines[0], (lines[-1] if closed else "```")
    body = lines[1:-1] if closed else lines[1:]
    budget = size - len(opener) - len(closer) - 2
    parts, cur, used = [], [], 0
    for line in body:
        if cur and used + len(line) + 1 > budget:
            parts.append(cur)
            cur, used = [], 0
        cur.append(line)
        used += len(line) + 1
    if cur:
        parts.append(cur)
    return ["\n".join([opener] + p + [closer]) for p in parts]


def split_prose(block, size, overlap):
    """Cut a long paragraph near `size`, at a space, keeping a little overlap."""
    out = []
    while len(block) > size:
        cut = block.rfind(" ", size // 2, size)
        cut = cut if cut > 0 else size
        out.append(block[:cut])
        block = block[max(cut - overlap, cut // 2):]
    out.append(block)
    return out


def chunk_text(text, size=800, overlap=150):
    """Pack paragraphs and code blocks into chunks of roughly `size` characters.
    `size` is soft: a chunk can run over a little when overlap is carried in.
    Overlap repeats the last whole paragraph(s) of the previous chunk, never half a code block."""
    assert overlap < size
    pieces = []
    for block in blocks(text):
        if len(block) <= size:
            pieces.append(block)
        elif FENCE.match(block.splitlines()[0]):
            pieces += split_code(block, size)
        else:
            pieces += split_prose(block, size, overlap)

    chunks, cur = [], []
    for piece in pieces:
        if cur and sum(len(p) + 2 for p in cur) + len(piece) > size:
            chunks.append("\n\n".join(cur))
            carry, total = [], 0
            for p in reversed(cur):
                if total + len(p) > overlap:
                    break
                carry.insert(0, p)
                total += len(p) + 2
            cur = carry
        cur.append(piece)
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def doc_title(text, path):
    """First top-level heading outside code blocks, else the file name made readable."""
    in_code = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        elif not in_code and line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("_", " ").replace("-", " ").title()


def main(folder=None, size=800, overlap=150):
    root = Path(folder) if folder else DEFAULT_DIR
    ids, docs, metas = [], [], []
    for path in sorted(root.rglob("*")):
        if path.suffix not in {".md", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8")
        title, rel, n = doc_title(text, path), path.relative_to(root).as_posix(), 0
        for heading, body in sections(text):
            # the title and section heading go in front of every chunk: a chunk that just says
            # "set it to True" is hopeless to retrieve unless it also says what it is about
            prefix = title if not heading or heading == title else f"{title} > {heading}"
            for chunk in chunk_text(body, size, overlap):
                ids.append(f"{rel}:{n}")
                docs.append(f"{prefix}\n\n{chunk}")
                metas.append({"source": rel, "title": title, "heading": heading})
                n += 1

    if not ids:
        raise SystemExit(
            f"no .md or .txt files found in {root.resolve()}.\n"
            "Run `python fetch_corpus.py` to download the Pydantic docs, or pass a folder of your own."
        )

    col = rag.collection(reset=True)
    for i in range(0, len(ids), 500):
        col.add(ids=ids[i:i + 500], documents=docs[i:i + 500], metadatas=metas[i:i + 500])

    files = len({m["source"] for m in metas})
    config = {"size": size, "overlap": overlap, "chunks": len(ids), "files": files}
    (Path(rag.DB_DIR) / "ingest_config.json").write_text(json.dumps(config), encoding="utf-8")
    print(f"indexed {len(ids)} chunks from {files} files (size={size}, overlap={overlap})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Chunk and index a folder of .md/.txt files")
    ap.add_argument("folder", nargs="?", help="default: knowledge-base/ next to this file (filled by fetch_corpus.py)")
    ap.add_argument("--size", type=int, default=800, help="target chunk size in characters")
    ap.add_argument("--overlap", type=int, default=150)
    a = ap.parse_args()
    main(a.folder, a.size, a.overlap)
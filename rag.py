# import json
# import os
# import time
# from pathlib import Path
#
# import chromadb
# from dotenv import load_dotenv
# from openai import OpenAI, RateLimitError
#
# load_dotenv()
# client = OpenAI()
# MODEL = os.getenv("MODEL", "gpt-4.1-mini")
# DB_DIR = os.getenv("VECTOR_DB", str(Path(__file__).with_name("vector_db")))
# COLLECTION = "knowledge_base"
# CORPUS_NAME = os.getenv("CORPUS_NAME", "the Pydantic documentation")
#
# # None = chroma's built-in open-source embedder (MiniLM, runs locally on onnx)
# EMBEDDER = None
#
# SYSTEM = """You answer questions about {corpus} using ONLY the context below.
# If the context doesn't contain the answer, say you don't know. Be concise, and mention
# the source file you used in brackets, like [pydantic/concepts/models.md].
#
# Context:
# {context}"""
#
# REWRITE_PROMPT = """Turn the user's latest message into one standalone search query for a
# vector database of documentation. Use the chat history to resolve words like "it" or
# "that". Add the most likely key terms. Reply with the query only."""
#
# RERANK_PROMPT = """You rank document chunks by how useful they are for answering a question.
# You get numbered chunks. Reply with JSON only: {"order": [3, 1, 2]} listing every chunk
# number, most useful first."""
#
#
# DAILY_HINTS = ("per day", "(tpd)", "(rpd)")
#
#
# def _wait_seconds(err, attempt):
#     """Prefer the server's own retry-after header, fall back to a growing delay."""
#     try:
#         return float(err.response.headers["retry-after"]) + 1
#     except (AttributeError, KeyError, TypeError, ValueError):
#         return 15 * attempt
#
#
# def create(**kwargs):
#     model = kwargs.pop("model", MODEL)
#     effort = os.getenv("REASONING_EFFORT")  # low/medium/high: fewer hidden tokens on gpt-oss models
#     if effort:
#         kwargs.setdefault("extra_body", {"reasoning_effort": effort})
#     for attempt in range(1, 6):
#         try:
#             return client.chat.completions.create(model=model, **kwargs)
#         except RateLimitError as err:
#             if any(hint in str(err).lower() for hint in DAILY_HINTS):
#                 # waiting a minute can't fix a daily quota, so stop right away
#                 raise RuntimeError(f"daily limit reached for {model}: {getattr(err, 'message', err)}") from err
#             wait = _wait_seconds(err, attempt)
#             print(f"rate limited, waiting {wait:.0f}s")
#             time.sleep(wait)
#     raise RuntimeError("still rate limited after several retries")
#
#
# def parse_json(raw):
#     return json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
#
#
# def collection(reset=False):
#     db = chromadb.PersistentClient(path=DB_DIR)
#     if reset:
#         try:
#             db.delete_collection(COLLECTION)
#         except Exception:
#             pass
#     extra = {} if EMBEDDER is None else {"embedding_function": EMBEDDER}
#     return db.get_or_create_collection(COLLECTION, **extra)
#
#
# def retrieve(query, k):
#     res = collection().query(query_texts=[query], n_results=k)
#     return [
#         {"text": doc, "source": meta["source"]}
#         for doc, meta in zip(res["documents"][0], res["metadatas"][0])
#     ]
#
#
# def rewrite(question, history):
#     chat = "\n".join(f"{m['role']}: {m['content']}" for m in history[-6:])
#     resp = create(messages=[
#         {"role": "system", "content": REWRITE_PROMPT},
#         {"role": "user", "content": f"History:\n{chat or '(none)'}\n\nLatest message: {question}"},
#     ])
#     return resp.choices[0].message.content.strip() or question
#
#
# def rerank(question, chunks):
#     numbered = "\n\n".join(f"[{i}] {c['text'][:600]}" for i, c in enumerate(chunks, 1))
#     resp = create(messages=[
#         {"role": "system", "content": RERANK_PROMPT},
#         {"role": "user", "content": f"Question: {question}\n\n{numbered}"},
#     ])
#     try:
#         order = [int(n) - 1 for n in parse_json(resp.choices[0].message.content)["order"]]
#     except (ValueError, KeyError, TypeError):
#         return chunks  # bad output from the model: keep the vector-search order
#     seen = [i for i in dict.fromkeys(order) if 0 <= i < len(chunks)]
#     seen += [i for i in range(len(chunks)) if i not in seen]  # anything it forgot goes last
#     return [chunks[i] for i in seen]
#
#
# def get_context(question, history=(), use_rewrite=False, use_rerank=False, k=5, pool=12):
#     query = rewrite(question, list(history)) if use_rewrite else question
#     if use_rerank:
#         return rerank(question, retrieve(query, pool))[:k]
#     return retrieve(query, k)
#
#
# def answer(question, history=(), **options):
#     chunks = get_context(question, history, **options)
#     context = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in chunks)
#     messages = [{"role": "system", "content": SYSTEM.format(corpus=CORPUS_NAME, context=context)}]
#     messages += list(history) + [{"role": "user", "content": question}]
#     reply = create(messages=messages).choices[0].message.content or ""
#     return reply, chunks



import json
import os
import time
from pathlib import Path

import chromadb
from dotenv import load_dotenv
from openai import OpenAI, RateLimitError

load_dotenv()
client = OpenAI()
MODEL = os.getenv("MODEL", "gpt-4.1-mini")
DB_DIR = os.getenv("VECTOR_DB", str(Path(__file__).with_name("vector_db")))
COLLECTION = "knowledge_base"
CORPUS_NAME = os.getenv("CORPUS_NAME", "the Pydantic documentation")

# None = chroma's built-in open-source embedder (MiniLM, runs locally on onnx)
EMBEDDER = None

SYSTEM = """You answer questions about {corpus} using ONLY the context below.
When the context answers the question, be concise and cite the source file you used in
brackets, like [pydantic/concepts/models.md].
When the context does not answer the question, reply with exactly "I don't know." and
nothing else: no citation, no explanation, no mention of the context.

Context:
{context}"""

REWRITE_PROMPT = """Turn the user's latest message into one standalone search query for a
vector database of documentation. Use the chat history to resolve words like "it" or
"that". Add the most likely key terms. Reply with the query only."""

RERANK_PROMPT = """You rank document chunks by how useful they are for answering a question.
You get numbered chunks. Reply with JSON only: {"order": [3, 1, 2]} listing every chunk
number, most useful first."""


DAILY_HINTS = ("per day", "(tpd)", "(rpd)")


def _wait_seconds(err, attempt):
    """Prefer the server's own retry-after header, fall back to a growing delay."""
    try:
        return float(err.response.headers["retry-after"]) + 1
    except (AttributeError, KeyError, TypeError, ValueError):
        return 15 * attempt


def create(**kwargs):
    model = kwargs.pop("model", MODEL)
    effort = os.getenv("REASONING_EFFORT")  # low/medium/high: fewer hidden tokens on gpt-oss models
    if effort:
        kwargs.setdefault("extra_body", {"reasoning_effort": effort})
    for attempt in range(1, 6):
        try:
            return client.chat.completions.create(model=model, **kwargs)
        except RateLimitError as err:
            if any(hint in str(err).lower() for hint in DAILY_HINTS):
                # waiting a minute can't fix a daily quota, so stop right away
                raise RuntimeError(f"daily limit reached for {model}: {getattr(err, 'message', err)}") from err
            wait = _wait_seconds(err, attempt)
            print(f"rate limited, waiting {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError("still rate limited after several retries")


def parse_json(raw):
    return json.loads(raw[raw.index("{"): raw.rindex("}") + 1])


def collection(reset=False):
    db = chromadb.PersistentClient(path=DB_DIR)
    if reset:
        try:
            db.delete_collection(COLLECTION)
        except Exception:
            pass
    extra = {} if EMBEDDER is None else {"embedding_function": EMBEDDER}
    return db.get_or_create_collection(COLLECTION, **extra)


def retrieve(query, k):
    res = collection().query(query_texts=[query], n_results=k)
    return [
        {"text": doc, "source": meta["source"]}
        for doc, meta in zip(res["documents"][0], res["metadatas"][0])
    ]


def rewrite(question, history):
    chat = "\n".join(f"{m['role']}: {m['content']}" for m in history[-6:])
    resp = create(messages=[
        {"role": "system", "content": REWRITE_PROMPT},
        {"role": "user", "content": f"History:\n{chat or '(none)'}\n\nLatest message: {question}"},
    ])
    return resp.choices[0].message.content.strip() or question


def rerank(question, chunks):
    numbered = "\n\n".join(f"[{i}] {c['text'][:600]}" for i, c in enumerate(chunks, 1))
    resp = create(messages=[
        {"role": "system", "content": RERANK_PROMPT},
        {"role": "user", "content": f"Question: {question}\n\n{numbered}"},
    ])
    try:
        order = [int(n) - 1 for n in parse_json(resp.choices[0].message.content)["order"]]
    except (ValueError, KeyError, TypeError):
        return chunks  # bad output from the model: keep the vector-search order
    seen = [i for i in dict.fromkeys(order) if 0 <= i < len(chunks)]
    seen += [i for i in range(len(chunks)) if i not in seen]  # anything it forgot goes last
    return [chunks[i] for i in seen]


def get_context(question, history=(), use_rewrite=False, use_rerank=False, k=5, pool=12):
    query = rewrite(question, list(history)) if use_rewrite else question
    if use_rerank:
        return rerank(question, retrieve(query, pool))[:k]
    return retrieve(query, k)


def answer(question, history=(), **options):
    chunks = get_context(question, history, **options)
    context = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in chunks)
    messages = [{"role": "system", "content": SYSTEM.format(corpus=CORPUS_NAME, context=context)}]
    messages += list(history) + [{"role": "user", "content": question}]
    reply = create(messages=messages).choices[0].message.content or ""
    return reply, chunks
import argparse
import json
import math
import os
import re
import time
from pathlib import Path

import rag

JUDGE_MODEL = os.getenv("JUDGE_MODEL", rag.MODEL)

JUDGE_PROMPT = """You grade an assistant's answer against a reference answer.
Score each from 1 (bad) to 5 (perfect):
accuracy: is it factually consistent with the reference? Wrong facts score 1.
completeness: does it cover everything the reference says?
relevance: does it answer the question without padding?
Reply with JSON only: {"accuracy": 0, "completeness": 0, "relevance": 0, "feedback": "one sentence"}"""

CONFIGS = {
    "baseline": {},
    "rewrite": {"use_rewrite": True},
    "rerank": {"use_rerank": True},
    "rewrite+rerank": {"use_rewrite": True, "use_rerank": True},
}


def has(chunk, keyword):
    return keyword.lower() in chunk["text"].lower()


def reciprocal_rank(chunks, keyword):
    for rank, c in enumerate(chunks, 1):
        if has(c, keyword):
            return 1 / rank
    return 0.0


def ndcg(chunks, keyword):
    rels = [1 if has(c, keyword) else 0 for c in chunks]
    dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rels))
    ideal = sum(r / math.log2(i + 2) for i, r in enumerate(sorted(rels, reverse=True)))
    return dcg / ideal if ideal else 0.0


def retrieval_scores(chunks, keywords):
    n = len(keywords)
    return {
        "mrr": sum(reciprocal_rank(chunks, k) for k in keywords) / n,
        "ndcg": sum(ndcg(chunks, k) for k in keywords) / n,
        "coverage": sum(any(has(c, k) for c in chunks) for k in keywords) / n,
    }


def judge(question, reference, reply):
    resp = rag.create(
        model=JUDGE_MODEL,
        messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": f"Question: {question}\nReference: {reference}\nAnswer: {reply}"},
        ],
    )
    return rag.parse_json(resp.choices[0].message.content)


def run(tests, options, with_judge, verbose, delay=0):
    rows = []
    for t in tests:
        if with_judge:
            reply, chunks = rag.answer(t["question"], **options)
        else:
            chunks = rag.get_context(t["question"], **options)
        row = retrieval_scores(chunks, t["keywords"])
        if with_judge:
            row.update(judge(t["question"], t["reference"], reply))
        rows.append(row)
        if delay:
            time.sleep(delay)  # stay under the per-minute token limit
        if verbose:
            print(f"  {t['question'][:55]:55} " + " ".join(f"{k}={v:.2f}" for k, v in row.items() if k != "feedback"))
    return {k: sum(r[k] for r in rows) / len(rows) for k in rows[0] if k != "feedback"}


def check_tests(tests, docs_dir):
    """A keyword that never appears in the documents makes a test unpassable, which would
    silently drag every score down. Catch that before spending any API calls."""
    corpus = " ".join(
        p.read_text(encoding="utf-8").lower()
        for p in Path(docs_dir).rglob("*")
        if p.suffix in {".md", ".txt"}
    )
    problems = []
    for t in tests:
        if not t["keywords"]:
            problems.append(f"no keywords: {t['question']}")
        problems += [f"'{k}' not found in documents: {t['question']}" for k in t["keywords"] if k.lower() not in corpus]
    for p in problems:
        print("  PROBLEM", p)
    print(f"{len(tests)} tests checked, {len(problems)} problems")
    return not problems


RESULTS_PATH = Path(__file__).with_name("eval_results.json")


def index_info():
    """What the current index was built with (written by ingest.py), so results stay comparable."""
    try:
        return json.loads((Path(rag.DB_DIR) / "ingest_config.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def print_table(results):
    cols = []
    for r in results.values():
        cols += [c for c in r if c not in cols]
    print("\n" + f"{'run':26}" + "".join(f"{c:>13}" for c in cols))
    for label, r in results.items():
        print(f"{label:26}" + "".join(f"{r[c]:13.3f}" if c in r else f"{'-':>13}" for c in cols))


REFUSAL = re.compile(
    r"don'?t know|do not know|not (?:cover|contain|mention|include|provide|in the)|"
    r"cannot (?:answer|find|determine)|can'?t (?:answer|find|determine)|"
    r"no (?:information|mention)|not (?:able|possible) to (?:answer|find)"
)


def is_refusal(reply):
    return bool(REFUSAL.search(reply.replace("\u2019", "'").lower()))


def abstain(questions, options):
    """Ask questions the docs cannot answer; a good assistant declines. Returns (rate, rows)."""
    rows = []
    for q in questions:
        reply, chunks = rag.answer(q["question"], **options)
        declined = is_refusal(reply)
        rows.append({"question": q["question"], "declined": declined, "reply": reply})
        print(f"  {'DECLINED ' if declined else 'ANSWERED '} {q['question'][:60]}")
        if VERBOSE or not declined:
            sources = sorted({c["source"] for c in chunks}) or ["none"]
            print(f"      reply:   {reply.strip()}")
            print(f"      sources: {', '.join(sources)}")
        if args_delay:
            time.sleep(args_delay)
    return sum(r["declined"] for r in rows) / len(rows), rows


VERBOSE = False
args_delay = 0


def main():
    ap = argparse.ArgumentParser(description="Evaluate the RAG pipeline on tests.jsonl")
    ap.add_argument("--tests", default=str(Path(__file__).with_name("tests.jsonl")))
    ap.add_argument("--check", action="store_true", help="only verify the test keywords exist in the documents")
    ap.add_argument("--docs", default=str(Path(__file__).with_name("knowledge-base")), help="folder the test keywords are checked against")
    ap.add_argument("--abstain", action="store_true", help="check the assistant declines questions the docs cannot answer")
    ap.add_argument("--unanswerable", default=str(Path(__file__).with_name("unanswerable.jsonl")))
    ap.add_argument("--show", action="store_true", help="print the saved results and exit")
    ap.add_argument("--k", type=int, default=5, help="how many chunks to retrieve (smaller = harder)")
    ap.add_argument("--delay", type=float, default=0, help="seconds to pause between questions (try 3 on free tiers)")
    ap.add_argument("--compare", action="store_true", help="run every config")
    ap.add_argument("--config", choices=CONFIGS, default="baseline")
    ap.add_argument("--judge", action="store_true", help="also grade full answers with an LLM")
    ap.add_argument("-v", "--verbose", action="store_true", help="per-question scores")
    args = ap.parse_args()

    saved = json.loads(RESULTS_PATH.read_text()) if RESULTS_PATH.exists() else {}
    if args.show:
        print_table(saved) if saved else print("nothing saved yet")
        return

    if args.abstain:
        global args_delay, VERBOSE
        args_delay, VERBOSE = args.delay, args.verbose
        qs = [json.loads(l) for l in Path(args.unanswerable).read_text(encoding="utf-8").splitlines() if l.strip()]
        print(f"\n== abstain check: {len(qs)} questions the docs cannot answer (k={args.k}) ==")
        try:
            rate, rows = abstain(qs, {"k": args.k})
        except RuntimeError as err:
            raise SystemExit(f"stopped: {err}")
        saved[f"abstain k={args.k}"] = {"declined": rate}
        RESULTS_PATH.write_text(json.dumps(saved, indent=2))
        print(f"\ndeclined {sum(r['declined'] for r in rows)}/{len(rows)} ({rate:.0%})")
        return

    tests = [json.loads(l) for l in Path(args.tests).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.check:
        raise SystemExit(0 if check_tests(tests, args.docs) else 1)

    for name in (list(CONFIGS) if args.compare else [args.config]):
        info = index_info()
        label = f"{name} k={args.k}" + (f" size={info['size']}" if info else "") + (" +judge" if args.judge else "")
        print(f"\n== {label}" + (f" ({info['chunks']} chunks)" if info else "") + " ==")
        try:
            scores = run(tests, {**CONFIGS[name], "k": args.k}, args.judge, args.verbose, args.delay)
        except RuntimeError as err:
            print(f"\nstopped: {err}\nfinished runs are saved. Rerun the rest later, or switch MODEL.")
            break
        saved[label] = scores
        RESULTS_PATH.write_text(json.dumps(saved, indent=2))  # saved after every config
        print("  " + "  ".join(f"{k}={v:.3f}" for k, v in scores.items()))

    print_table(saved)


if __name__ == "__main__":
    main()
# Knowledge Worker: RAG over the Pydantic documentation

A retrieval-augmented question-answering assistant. It indexes the Pydantic documentation (MIT licensed, pinned to one commit), retrieves the most relevant passages for each question, optionally rewrites the query or re-ranks the passages with an LLM, and answers using only those passages, citing the source file. A small evaluation harness measures retrieval (MRR, nDCG, coverage) and answer quality (LLM-as-judge) so changes can be compared with numbers.

Built while working through an LLM engineering course, then extended: a larger corpus, structure-aware chunking, a 62-question test set, evaluation with saved results, rate-limit handling, and a deployable web UI.

**Live demo:** https://jazibknowledgeworker.duckdns.org

## Pipeline

```
docs (markdown) -> section-aware chunks -> local embeddings -> Chroma
question -> [LLM rewrites query] -> vector search (top 12)
         -> [LLM re-ranks, keeps top k] -> LLM answers from those chunks, with citations
```

Bracketed steps are optional and can be toggled in the UI and in the evaluator.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env              # add your Groq key (or any OpenAI-compatible provider)
python fetch_corpus.py            # downloads and cleans the Pydantic docs into knowledge-base/pydantic/
python app.py                     # web UI at http://127.0.0.1:7860
```

The first run downloads Chroma's default embedding model (about 80 MB) and runs it locally, so document text is never sent to an embedding API.

To use your own documents instead, put `.md` or `.txt` files in any folder and run `python ingest.py path/to/folder`.

## Evaluation

`tests.jsonl` holds 62 questions. Each has keywords that must appear in the retrieved passages and a reference answer. Keywords are checked against the corpus before any API call.

```bash
python eval.py --check                      # verify test keywords exist in the docs (no API calls)
python eval.py -v --k 3                     # retrieval only: MRR, nDCG, coverage per question
python eval.py --compare --k 3              # baseline vs rewrite vs rerank vs both
python eval.py --config rerank --judge      # also grade answers with an LLM judge
python eval.py --show                       # print saved results
```

| Metric | What it measures |
|---|---|
| MRR | how high the first passage containing each keyword ranks (1/rank, averaged) |
| nDCG | whether passages containing the keyword rank above those that don't |
| coverage | share of keywords found anywhere in the retrieved passages |
| accuracy / completeness / relevance | 1-5 scores from an LLM judge against the reference answer |

`--k` sets how many passages are retrieved. Smaller is harder, and shows where retrieval breaks. Results are saved to `eval_results.json` after every run. Keep `JUDGE_MODEL` fixed across experiments, otherwise scores can't be compared.

### Results

<!-- Fill in from your own runs. Include the index settings (size, overlap), k, and the model. -->

| Run | k | MRR | nDCG | Coverage |
|---|---|---|---|---|
| baseline | | | | |
| rewrite | | | | |
| rerank | | | | |

## Design decisions

- **Section-aware chunking.** Documents are split at headings first, and each chunk carries its title and section (`Validators > Field validators`), so a passage about "the default" can still be matched to the right page. Fenced code blocks are never split in half.
- **Overlap by paragraph.** Consecutive chunks share whole trailing paragraphs, not arbitrary characters.
- **Answers only from context.** The prompt tells the model to say "I don't know" when the passages don't contain the answer, and to cite the file it used.
- **Rate limits and retries.** Retries honour the server's `retry-after` header, daily quotas stop immediately with a clear error, and eval results are saved as each configuration finishes.
- **Public demo protections.** Per-visitor and daily question limits, a 500-character input cap, and generic error messages (details go to the server log only).

## Files

| File | Purpose |
|---|---|
| `fetch_corpus.py` | downloads the Pydantic docs at a pinned commit and cleans the markup |
| `ingest.py` | section-aware chunking and indexing |
| `rag.py` | retrieval, query rewriting, re-ranking, answering, rate-limit handling |
| `eval.py` | retrieval metrics, LLM judge, saved results |
| `app.py` | Gradio chat UI showing the retrieved passages |
| `throttle.py` | per-visitor and daily limits for the public demo |
| `tests.jsonl` | 62 test questions with keywords and reference answers |
| `examples/helio-bikes/` | a small fictional-company corpus, useful as a quick smoke test |
| `DEPLOY.md` | running the demo on an Oracle Cloud VM |

## Limitations

- Keyword-based retrieval metrics are a proxy. A keyword can appear in a passage that doesn't answer the question.
- The test questions were written from the same documents the system reads, so they are friendlier than real user questions.
- Free-tier LLM quotas limit how much of the evaluation can run in one day.
- The corpus is a fixed snapshot. Newer Pydantic releases change the docs, so the pinned commit is used on purpose.

## License

Code: MIT. The Pydantic documentation is MIT licensed (Copyright Pydantic Services Inc. and contributors); the copy downloaded by `fetch_corpus.py` includes its LICENSE file.
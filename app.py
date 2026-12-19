import inspect
import os

import gradio as gr

import ingest
import rag
from throttle import RateLimiter

MAX_CHARS = 500
# Gradio 5 needs type="messages" for dict-style history, Gradio 6 removed the argument
CHATBOT_KWARGS = {"type": "messages"} if "type" in inspect.signature(gr.Chatbot.__init__).parameters else {}
limiter = RateLimiter(
    per_ip=int(os.getenv("LIMIT_PER_IP_HOUR", "20")),
    per_day=int(os.getenv("LIMIT_PER_DAY", "300")),
)

EXAMPLES = [
    "How do I make a model immutable?",
    "What is the difference between model_validate and model_validate_json?",
    "In what order do before, wrap and after validators run?",
    "What is the default union mode and how does it pick a match?",
    "How do I create a model without running validation?",
    "Why should I create a TypeAdapter only once?",
]


def as_text(content):
    if isinstance(content, str):
        return content
    return " ".join(p.get("text", "") for p in content if isinstance(p, dict))


def client_ip(request):
    """Behind Caddy the real address arrives in X-Forwarded-For (Caddy overwrites any
    value a visitor sends). The daily cap still protects you if the port is exposed directly."""
    if request is None:
        return "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def add_user_message(text, history):
    if not text.strip():
        return "", history
    return "", history + [{"role": "user", "content": text[:MAX_CHARS]}]


def respond(history, use_rewrite, use_rerank, request: gr.Request):
    if not history or history[-1]["role"] != "user":
        return history, ""

    allowed, note = limiter.allow(client_ip(request))
    if not allowed:
        return history + [{"role": "assistant", "content": note}], ""

    clean = [{"role": m["role"], "content": as_text(m["content"])} for m in history]
    question, past = clean[-1]["content"], clean[:-1][-6:]  # cap how much history is sent
    try:
        reply, chunks = rag.answer(question, past, use_rewrite=use_rewrite, use_rerank=use_rerank)
    except Exception as err:
        print(f"answer failed: {err!r}")  # details stay in the server log, not in the chat
        return history + [{"role": "assistant", "content": "Sorry, something went wrong on my side. Please try again in a moment."}], ""

    sources = "\n\n".join(f"**{c['source']}**\n\n{c['text']}" for c in chunks)
    return history + [{"role": "assistant", "content": reply}], sources


def ensure_index():
    try:
        if rag.collection().count() == 0:
            print("index is empty, building it from knowledge-base/")
            ingest.main()
        rag.collection().query(query_texts=["startup check"], n_results=1)  # fails here, not on a visitor's question
    except Exception as err:
        if "enable_truncation" in str(err):
            raise SystemExit(
                "Chroma's built-in embedder doesn't work with tokenizers 1.x.\n"
                'Fix: pip install "tokenizers<1"   then run again.'
            )
        raise


with gr.Blocks(title="Knowledge Worker") as demo:
    gr.Markdown(
        "# Knowledge Worker\n"
        f"A retrieval-augmented assistant answering questions from {rag.CORPUS_NAME} "
        "(MIT licensed, a pinned snapshot). Answers cite their source files, and the panel on the "
        "right shows exactly which text chunks the model was given."
    )
    with gr.Row():
        with gr.Column(scale=3):
            chatbot = gr.Chatbot(height=450, **CHATBOT_KWARGS)
            box = gr.Textbox(placeholder="Ask about Pydantic...", show_label=False)
            gr.Examples(EXAMPLES, inputs=box, label="Try one of these")
            with gr.Row():
                use_rewrite = gr.Checkbox(label="Rewrite query", value=True)
                use_rerank = gr.Checkbox(label="Re-rank chunks")
        with gr.Column(scale=2):
            gr.Markdown("### Retrieved context")
            context = gr.Markdown()

    box.submit(add_user_message, [box, chatbot], [box, chatbot]).then(
        respond, [chatbot, use_rewrite, use_rerank], [chatbot, context]
    )

demo.queue(default_concurrency_limit=4, max_size=20)

if __name__ == "__main__":
    ensure_index()
    demo.launch(
        server_name=os.getenv("HOST", "127.0.0.1"),
        server_port=int(os.getenv("PORT", "7860")),
    )
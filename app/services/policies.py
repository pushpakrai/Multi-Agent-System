"""Retrieve from fictional travel guidance using BM25 and optional embeddings."""
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import re


@lru_cache(maxsize=1)
def documents():
    path = Path(__file__).resolve().parents[1] / "data" / "sample_policies.json"
    return json.loads(path.read_text())


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def bm25(query, texts):
    docs = [tokens(t) for t in texts]
    avg = sum(map(len, docs)) / max(1, len(docs)) or 1
    scores = [0.0] * len(docs)
    for term in set(tokens(query)):
        freq = sum(term in doc for doc in docs)
        idf = math.log(1 + (len(docs)-freq+0.5)/(freq+0.5))
        for i, doc in enumerate(docs):
            count = Counter(doc)[term]
            scores[i] += idf * count * 2.5 / (count + 1.5 * (0.25 + 0.75 * len(doc)/avg))
    return scores


def cosine(a, b):
    if len(a) != len(b):
        raise ValueError("Embedding dimensions differ")
    norm = math.sqrt(sum(x*x for x in a) * sum(x*x for x in b))
    return sum(x*y for x, y in zip(a, b)) / norm if norm else 0.0


@lru_cache(maxsize=1)
def embedding_index():
    from langchain_openai import OpenAIEmbeddings
    embedder = OpenAIEmbeddings(model="text-embedding-3-small")
    return embedder, embedder.embed_documents([d["title"] + " " + d["text"] for d in documents()])


def retrieve(query, semantic=False, limit=2, embed=None):
    corpus = documents()
    texts = [d["title"] + " " + d["text"] for d in corpus]
    lexical = bm25(query, texts)
    ranks = [sorted((i for i, score in enumerate(lexical) if score > 0),
                    key=lambda i: (-lexical[i], i))]
    mode = "bm25"
    if semantic:
        try:
            encoder, vectors = embed() if embed else embedding_index()
            q = encoder.embed_query(query)
            scores = [cosine(q, vector) for vector in vectors]
            ranks.append(sorted((i for i, score in enumerate(scores) if score > 0),
                                key=lambda i: (-scores[i], i)))
            mode = "hybrid-rrf"
        except Exception:
            # Optional semantic retrieval degrades to the lexical index.
            mode = "bm25-fallback"
    fused = {}
    for ranking in ranks:
        for rank, idx in enumerate(ranking, 1):
            fused[idx] = fused.get(idx, 0) + 1 / (60 + rank)
    indices = sorted(fused, key=lambda i: (-fused[i], i))[:limit]
    return [dict(corpus[i]) for i in indices], mode

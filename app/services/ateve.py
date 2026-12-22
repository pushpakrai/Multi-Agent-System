# Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
import os 
import requests


def search(query, domains=None):
    key = os.getenv('ATEVE_API_KEY')
    if not key:
        raise ValueError('Set ATEVE_API_KEY in .env')
    base = os.getenv('ATEVE_BASE_URL', 'https://api.ateve.ai')
    payload = {'query': query, 'max_results': 5, 'content': {'highlights': True, 'text': {'max_characters': 5000}}}
    if domains:
        payload['include_domains'] = domains
    response = requests.post(f'{base.rstrip("/")}/v1/search', json=payload, headers={'Authorization': f'Bearer {key}'}, timeout=(5, 15))
    if not response.ok:
        raise RuntimeError(f'Ateve returned HTTP {response.status_code}; check credentials, access and API version.')
    data = response.json()
    if not isinstance(data.get('results'), list):
        raise ValueError('Unexpected Ateve response: expected results list.')
    return [item for item in data['results'][:5] if isinstance(item, dict)]



def _text(value, limit):
    """Bound untrusted provider fields and tolerate malformed response types."""
    return value[:limit] if isinstance(value, str) else ""


def evidence(results, compact=True):
    blocks = []
    for i, r in enumerate(results[:5], 1):
        if not isinstance(r, dict):
            continue
        highlights = r.get("highlights")
        excerpt = "\n".join(_text(x, 1000) for x in highlights[:10] if isinstance(x, str)) if isinstance(highlights, list) else _text(highlights, 5000)
        snippet = _text(r.get("snippet"), 5000)
        body = (excerpt or snippet) if compact else (_text(r.get("text"), 5000) or snippet or excerpt)
        date = _text(r.get("published_date") or r.get("publishedDate") or r.get("published_at"), 80) or "Not supplied"
        title = _text(r.get("title"), 240) or "Untitled"
        url = _text(r.get("url"), 2048)
        blocks.append(f"[{i}] {title}\nURL: {url}\nPublished: {date}\n{body or 'No excerpt'}")
    return "\n\n".join(blocks)

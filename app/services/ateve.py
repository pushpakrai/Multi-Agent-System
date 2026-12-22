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
    response = requests.post(f'{base.rstrip("/")}/v1/search', json=payload, headers={'Authorization': f'Bearer {key}'}, timeout=60)
    if not response.ok:
        raise RuntimeError(f'Ateve returned HTTP {response.status_code}; check credentials, access and API version.')
    data = response.json()
    if not isinstance(data.get('results'), list):
        raise ValueError('Unexpected Ateve response: expected results list.')
    return [item for item in data['results'] if isinstance(item, dict)]



def evidence(results, compact=True):
    blocks = []
    for i, r in enumerate(results, 1):
        highlights = r.get('highlights') or []
        excerpt = '\n'.join(highlights) if isinstance(highlights, list) else str(highlights)
        body = (excerpt or r.get('snippet')) if compact else (r.get('text') or r.get('snippet') or excerpt)
        date = r.get('published_date') or r.get('publishedDate') or r.get('published_at') or 'Not supplied'
        blocks.append(f'[{i}] {r.get("title", "Untitled")}\nURL: {r.get("url", "")}\nPublished: {date}\n{body or "No excerpt"}')
    return '\n\n'.join(blocks)

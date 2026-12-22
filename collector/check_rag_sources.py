"""Check curated public sources and retain provenance without copying full articles."""
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]


def check_source(record):
    result = {'doc_id': record['doc_id'], 'source_url': record['source_url'],
              'checked_at': datetime.now(timezone.utc).isoformat()}
    try:
        response = requests.get(record['source_url'], timeout=15)
        result.update(http_status=response.status_code, resolved_url=response.url,
                      response_sha256=hashlib.sha256(response.content).hexdigest())
        response.raise_for_status()
        encoding = 'gbk' if 'gp.qq.com' in record['source_url'] else 'utf-8'
        soup = BeautifulSoup(response.content.decode(encoding, errors='replace'), 'html.parser')
        body = soup.select_one('.news_content') if encoding=='gbk' else soup.select_one('article.article-content')
        if body is None:
            result['http_verification'] = 'body_selector_unavailable'
            return result
        text = body.get_text(' ', strip=True)
        full_text = soup.get_text(' ', strip=True)
        result['publisher_seen'] = record['publisher'] in full_text
        result['body_characters'] = len(text)
        result['body_sha256'] = hashlib.sha256(text.encode('utf-8')).hexdigest()
        compact = re.sub(r'\s+', '', text).casefold()
        result['anchor_checks'] = {term: re.sub(r'\s+', '', term).casefold() in compact for term in record['anchors']}
        result['http_verification'] = 'matched' if result['publisher_seen'] and all(result['anchor_checks'].values()) else 'anchor_review_needed'
    except requests.RequestException as error:
        result['http_verification'] = 'fetch_failed'
        result['error_type'] = type(error).__name__
    return result


def main():
    sources = json.loads((ROOT/'collector/rag_curated_sources.json').read_text(encoding='utf-8'))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(check_source, sources))
    output = ROOT/'exports/stage5'
    output.mkdir(parents=True, exist_ok=True)
    (output/'source_checks.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    for result in results:
        print(result['doc_id'], result['http_verification'], result.get('anchor_checks', {}))


if __name__ == '__main__':
    main()

"""Archive the related official pages and inspect their public field labels."""
import concurrent.futures
import json
import re
import sys
import urllib.parse
import urllib.request

from process_collection import ROOT

BASE = 'https://gp.qq.com/act/a20210207match_data/'
PAGES = ['pc_member.html?user_id=60010488', 'pc_club.html', 'schedules.html']


def fetch(path):
    url = urllib.parse.urljoin(BASE, path)
    result = {'url': url}
    try:
        body = urllib.request.urlopen(url, timeout=20).read()
        html = body.decode('utf-8', errors='replace')
        if '\ufffd' in html:
            html = body.decode('gb18030', errors='replace')
        filename = path.split('?')[0]
        (ROOT / 'raw/source' / filename).write_text(html, encoding='utf-8')
        scripts = re.findall(r'<script[^>]+src=[\"\']([^\"\']+)', html)
        result.update(bytes=len(body), scripts=[s for s in scripts if s.startswith('js/')],
                      labels={word: word in html for word in ['出场', '场次', '积分', '赛程', '荣誉', '选手']})
        for script in result['scripts']:
            content = urllib.request.urlopen(urllib.parse.urljoin(url, script), timeout=20).read()
            (ROOT / 'raw/source' / script.split('/')[-1]).write_bytes(content)
    except Exception as error:
        result['error'] = str(error)
    return result


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(fetch, PAGES))
    (ROOT / 'config/related_sources.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(records, ensure_ascii=False, indent=2))

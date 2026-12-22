"""Build the source catalog from an official HTML file and sanitized HAR."""
import json
import sys
from html.parser import HTMLParser
from pathlib import Path

from process_collection import ROOT, write_csv


class MetricParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.dimension = None
        self.category = None
        self.active = None
        self.metrics = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div' and attrs.get('class') == 'navbox':
            self.dimension = attrs.get('data-type')
        if tag == 'ul' and 'data-type' in attrs:
            self.category = attrs['data-type']
        if tag == 'li' and 'data-key' in attrs:
            self.active = {'key': attrs['data-key'], 'name': '',
                           'dimension': self.dimension, 'category': self.category}

    def handle_data(self, data):
        if self.active is not None:
            self.active['name'] += data.strip()

    def handle_endtag(self, tag):
        if tag == 'li' and self.active is not None:
            self.metrics.append(self.active)
            self.active = None


def main():
    html_path = ROOT.parent / 'tmp/pel_player_rank.html'
    html = html_path.read_bytes().decode('gb18030')
    (ROOT / 'raw/source/player_rank.html').write_text(html, encoding='utf-8')
    parser = MetricParser()
    parser.feed(html)
    har = json.loads((ROOT / 'raw/source/initial.har').read_text(encoding='utf-8'))
    records = []
    for entry in har['log']['entries']:
        if entry['request']['url'] == 'https://comm.ams.game.qq.com/ide/':
            response = json.loads(entry['response']['content']['text'])
            records.append({'collected_at': entry['startedDateTime'], 'response': response})
    directory = next(r['response']['jData'] for r in records if r['response'].get('jData', {}).get('leagues'))
    events = directory['leagues']
    for event in events:
        event['target_pel'] = event['league_type'] == 'PEL' and 'PEL' in event['league_id'] and not any(k in event['league_name'] for k in ('杯', '测试', '邀请', '资格'))
    write_csv(ROOT / 'config/events.csv', events, list(events[0]))
    write_csv(ROOT / 'config/metrics.csv', parser.metrics, ['key', 'name', 'dimension', 'category'])
    write_csv(ROOT / 'config/teams.csv', directory['teams'], list(directory['teams'][0]))
    for index, record in enumerate(records):
        (ROOT / f'raw/source/initial_response_{index + 1}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    catalog = {'source_url': 'https://gp.qq.com/act/a20210207match_data/player_rank.html',
               'collected_at': records[0]['collected_at'], 'events': events,
               'teams': directory['teams'], 'metrics': parser.metrics}
    (ROOT / 'config/catalog.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'events': len(events), 'pel_seasons': sum(e['target_pel'] for e in events),
                      'metrics': len(parser.metrics), 'teams': len(directory['teams']),
                      'target_events': [e['league_id'] for e in events if e['target_pel']]}, ensure_ascii=False))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()

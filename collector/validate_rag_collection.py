"""Validate source provenance, identifiers, corpus files and collection handover."""
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from queries import list_events, read_rows


def main():
    output = ROOT/'exports/stage5'
    read_json = lambda name: json.loads((output/name).read_text(encoding='utf-8'))
    def read_csv(name):
        with (output/name).open(encoding='utf-8-sig',newline='') as handle:
            return list(csv.DictReader(handle))

    documents = read_json('documents.json')
    register = read_csv('source_register.csv')
    coverage = read_csv('coverage.csv')
    questions = read_csv('gold_questions.csv')
    links = read_csv('player_links.csv')
    sources = read_json('source_checks.json')
    receipts = {row['doc_id']:row for row in read_json('reader_receipts.json')}
    summary = read_json('collection_summary.json')
    docs = {row['doc_id']:row for row in documents}
    events = {row['event_id'] for row in list_events()}
    players = {row['player_id'] for row in read_rows('SELECT player_id FROM players')}
    official = [row for row in documents if row['source_kind']!='project_methodology']
    checks = {}
    checks['unique_document_ids_and_registered_paths'] = (
        len(docs)==len(documents)==len(register) and
        {row['doc_id'] for row in register}==set(docs) and
        {path.name for path in (ROOT/'data').glob('*.md')}=={Path(row['markdown_path']).name for row in documents})
    checks['unique_official_source_urls'] = len({row['source_url'] for row in official})==len(official)
    checks['official_domains_and_local_methodology_sources'] = (
        all(urlsplit(row['source_url']).hostname in {'www.sina.cn','sina.cn','weibo.com','gp.qq.com'} for row in official) and
        all((ROOT/row['source_path']).is_file() for row in documents if row['source_kind']=='project_methodology'))
    files_valid = True
    metadata_valid = True
    dates_valid = True
    for row in register:
        document = docs[row['doc_id']]
        path = ROOT/document['markdown_path']
        content = path.read_bytes()
        files_valid &= hashlib.sha256(content).hexdigest()==row['markdown_sha256']==document['markdown_sha256']
        text = content.decode('utf-8')
        header = text.split('---',2)[1]
        metadata = dict(line.split(': ',1) for line in header.strip().splitlines())
        metadata = {key:json.loads(value) for key,value in metadata.items()}
        metadata_valid &= (metadata['doc_id']==row['doc_id'] and metadata['source_url']==document['source_url']
                           and metadata['review_status']=='source_checked' and metadata['human_reviewed'] is False)
        files_valid &= all(fact in text for fact in document['facts']) and '\ufffd' not in text
        files_valid &= '## 出处定位' in text and '## 已核对事实' in text
        stamp = datetime.fromisoformat(document['collected_at'])
        dates_valid &= stamp.tzinfo is not None
        if document['published_at']:
            dates_valid &= datetime.fromisoformat(document['published_at']).date()<=stamp.date()
    checks['utf8_markdown_facts_locators_and_file_hashes'] = bool(files_valid)
    checks['frontmatter_matches_register_with_honest_review_status'] = bool(metadata_valid)
    checks['valid_published_and_collected_dates'] = bool(dates_valid)
    checks['known_event_and_player_ids'] = all(set(row['event_ids'])<=events and set(row['player_ids'])<=players for row in documents)
    checks['complete_source_checks_and_reading_receipts'] = {r['doc_id'] for r in sources}=={r['doc_id'] for r in official}
    for source in sources:
        if source['http_verification']=='matched':
            checks['complete_source_checks_and_reading_receipts'] &= (
                source['http_status']==200 and source['publisher_seen'] and all(source['anchor_checks'].values()) and len(source['body_sha256'])==64)
        else:
            receipt = receipts.get(source['doc_id'],{})
            checks['complete_source_checks_and_reading_receipts'] &= (
                receipt.get('facts')==docs[source['doc_id']]['facts'] and receipt.get('source_url')==source['source_url'])
    checks['ambiguous_name_keeps_all_candidates_without_forced_link'] = all(
        len(row['candidate_ids'].split('|'))>=2 and not set(row['candidate_ids'].split('|')) & set(docs[row['doc_id']]['player_ids'])
        for row in links if row['status']=='ambiguous')
    fields = ['detailed_league_rules','basic_rules','schedule','season_final_results','season_awards',
              'weekly_or_match_results','roster','profile','annual_context','supplementary_competition']
    checks['coverage_contains_all_target_seasons_and_valid_references'] = {row['event_id'] for row in coverage}==events
    for row in coverage:
        for field in fields:
            for doc_id in filter(None,row[field].split('|')):
                checks['coverage_contains_all_target_seasons_and_valid_references'] &= doc_id in docs and row['event_id'] in docs[doc_id]['event_ids']
    checks['weekly_and_supplementary_results_do_not_fill_season_final_coverage'] = all(
        not {'pel_text_014','pel_text_018','pel_text_020'} & set(row['season_final_results'].split('|')) for row in coverage)
    summer = next(row for row in coverage if row['event_id']=='2026PEL_S2')
    checks['unpublished_final_rules_and_dates_remain_explicit_gaps'] = '总决赛赛点细则' in summer['gaps'] and '总决赛日期' in summer['gaps']
    checks['30_answer_keys_have_valid_documents_and_no_fabricated_retrieval_scores'] = (
        len(questions)==30 and len({q['question_id'] for q in questions})==30 and
        all(set(q['expected_doc_ids'].split('|'))<=set(docs) and (not q['event_id'] or q['event_id'] in events)
            and q['evaluation_status']=='answer_key_only_not_retrieval_tested' for q in questions))
    checks['summary_matches_actual_collection'] = (summary['total_markdown_documents']==len(documents)
        and summary['official_documents']==len(official)
        and summary['seasons_with_final_results']==sum(bool(row['season_final_results']) for row in coverage)
        and summary['related_seasons']==sum(int(row['document_count'])>0 for row in coverage))
    result = {'status':'passed' if all(checks.values()) else 'failed','checks_count':len(checks),
              'checks':checks,'documents':len(documents),'official_sources':len(official),'gold_questions':len(questions),
              'retrieval_evaluated':False}
    (output/'collection_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    if result['status']!='passed':
        raise SystemExit(1)


if __name__=='__main__':
    main()

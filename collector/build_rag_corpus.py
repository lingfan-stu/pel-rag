"""Publish source-checked fact summaries and coverage for the text collection stage."""
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from queries import find_players, list_events, list_metrics

OUT = ROOT/'exports/stage5'
DATA = ROOT/'data'


def write_csv(path, records):
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def render_document(record):
    metadata = {key: value for key, value in record.items() if key not in ('facts', 'locator', 'anchors', 'scope_note', 'entities')}
    header = '\n'.join(f'{key}: {json.dumps(value, ensure_ascii=False)}' for key, value in metadata.items())
    body = f'---\n{header}\n---\n\n# {record["title"]}\n\n## 已核对事实\n\n'
    body += '\n\n'.join(record['facts'])
    body += f'\n\n## 出处定位\n\n{record["locator"]}\n'
    if record.get('source_url'):
        body += f'\n[查看来源原文]({record["source_url"]})\n'
    else:
        body += f'\n项目来源文件为 `{record["source_path"]}`。\n'
    if record.get('scope_note'):
        body += f'\n## 适用范围\n\n{record["scope_note"]}\n'
    return body


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(exist_ok=True)
    records = json.loads((ROOT/'collector/rag_curated_sources.json').read_text(encoding='utf-8'))
    checks = {row['doc_id']: row for row in json.loads((OUT/'source_checks.json').read_text(encoding='utf-8'))}
    receipts = {row['doc_id']:row for row in json.loads((OUT/'reader_receipts.json').read_text(encoding='utf-8'))}
    events = list_events()
    event_ids = {event['event_id'] for event in events}
    stamp = datetime.now(timezone.utc).isoformat()
    identities = []
    for record in records:
        assert set(record['event_ids']) <= event_ids
        check = checks[record['doc_id']]
        if check['http_verification']!='matched':
            receipt = receipts.get(record['doc_id'])
            if not receipt or receipt['source_url']!=record['source_url'] or receipt['facts']!=record['facts']:
                raise ValueError(f'Missing matching source-reading receipt: {record["doc_id"]}')
        player_ids = []
        for name in record['entities']:
            candidates = find_players(name)
            status = 'unique_alias_match' if len(candidates)==1 else 'ambiguous' if candidates else 'unresolved'
            identities.append({'doc_id':record['doc_id'], 'source_name':name, 'status':status,
                               'candidate_ids':'|'.join(row['player_id'] for row in candidates)})
            if len(candidates)==1:
                player_ids.append(candidates[0]['player_id'])
        record.update(event_id=record['event_ids'][0] if len(record['event_ids'])==1 else None,
                      player_ids=sorted(set(player_ids)), team_ids=[], metric_ids=[],
                      collected_at=check['checked_at'], content_form='fact_summary',
                      review_status='source_checked', reviewer='Codex', human_reviewed=False,
                      verification_method='http_body_and_source_reading' if check['http_verification']=='matched' else 'web_reader_source_reading',
                      source_path=None, version=1, supersedes=None)
    methods = [
        ('project_method_001','总量指标的跨赛季使用口径',['general_kill_num'],
         '本项目保留每季官方公布的总量值。跨季求和前需核对赛事、统计阶段和参赛范围，避免将重叠统计重复相加。'),
        ('project_method_002','场均指标与出场数缺失的处理',['avg_kill_num'],
         '本项目缺少独立核验的出场数，出场数保存为空。跨赛季场均比较按赛季展示；加权生涯场均须先取得可信出场数。由舍入场均反推场次不能作为已核验出场数。'),
        ('project_method_003','KD与比率指标的跨赛季使用口径',['avg_kd'],
         '本项目保存官网公布的赛季比率值。跨季比率需要对应分子、分母及相同统计口径。缺少可信分母时，只比较各季公布值。')]
    metrics = {row['metric_id']:row for row in list_metrics()}
    for doc_id,title,codes,statement in methods:
        record = dict(doc_id=doc_id,title=title,source_url=None,published_at=None,
                      source_kind='project_methodology',publisher='PEL数据库项目',source_path='config/metric_dictionary.csv',
                      event_id=None,event_ids=[],doc_types=['methodology'],stage='项目统计口径',
                      player_ids=[],team_ids=[],metric_ids=codes,collected_at=stamp,content_form='project_methodology',
                      review_status='source_checked',reviewer='Codex',human_reviewed=False,
                      verification_method='local_metric_dictionary',version=1,supersedes=None,
                      facts=[statement]+[f'字典条目 {code} 的单位为 {metrics[code]["normalized_unit"]}，聚合规则为 {metrics[code]["aggregation_rule"]}。' for code in codes],
                      locator='config/metric_dictionary.csv 中的 '+', '.join(codes)+'；出场数缺失另见阶段三验收报告。',
                      scope_note='本条说明描述项目的统计处理口径。')
        records.append(record)
    register = []
    for record in records:
        filename = f'{record["doc_id"]}.md'
        document = render_document(record)
        (DATA/filename).write_bytes(document.encode('utf-8'))
        record['markdown_path'] = f'data/{filename}'
        record['markdown_sha256'] = hashlib.sha256(document.encode('utf-8')).hexdigest()
        register.append({key:record.get(key) for key in ['doc_id','title','publisher','source_kind','source_url','source_path','published_at','collected_at','review_status','reviewer','human_reviewed','verification_method','markdown_path','markdown_sha256']})
        register[-1].update(event_ids='|'.join(record['event_ids']),doc_types='|'.join(record['doc_types']),
                            stage=record['stage'],player_ids='|'.join(record['player_ids']),locator=record['locator'],scope_note=record.get('scope_note',''))
    write_csv(OUT/'source_register.csv',register)
    write_csv(OUT/'player_links.csv',identities)
    coverage = []
    detailed_rules = {'pel_text_001','pel_text_002','pel_text_003'}
    final_results = {'pel_text_007','pel_text_009','pel_text_010','pel_text_011','pel_text_012','pel_text_013','pel_text_015'}
    season_awards = {'pel_text_007','pel_text_008','pel_text_009','pel_text_010','pel_text_011','pel_text_013','pel_text_015'}
    for event in reversed(events):
        relevant = [r for r in records if event['event_id'] in r['event_ids']]
        pick = lambda ids: '|'.join(r['doc_id'] for r in relevant if r['doc_id'] in ids)
        row = dict(event_id=event['event_id'],event_name=event['name'],
                   detailed_league_rules=pick(detailed_rules),
                   basic_rules=pick({'pel_text_004','pel_text_011'}),
                   schedule=pick({'pel_text_001','pel_text_002','pel_text_004','pel_text_012'}),
                   season_final_results=pick(final_results),season_awards=pick(season_awards),
                   weekly_or_match_results=pick({'pel_text_014','pel_text_020'}),
                   roster=pick({'pel_text_016','pel_text_017'}),
                   profile=pick({'pel_text_019'}),
                   annual_context=pick({'pel_text_005','pel_text_006'}),
                   supplementary_competition=pick({'pel_text_018'}))
        row['document_count'] = len(relevant)
        row['gaps'] = '|'.join(label for field,label in [('detailed_league_rules','缺少详细联赛赛制'),('schedule','缺少明确赛程'),('season_final_results','缺少赛季总决赛赛果'),('season_awards','缺少赛季个人奖项')] if not row[field])
        row['rules_scope'] = ('2024年度公告框架' if event['year']==2024 else
                              '常规赛晋级及总决赛框架' if event['event_id']=='2026PEL_S1' else
                              '常规赛周决赛赛点规则及季后赛模式' if event['event_id']=='2026PEL_S2' else
                              '比赛模式说明' if event['event_id']=='2025PEL_S1' else
                              '赛季结构概述' if event['event_id']=='2022PEL_S1' else '')
        row['scope_limits'] = '已找到某类材料仍须按文内阶段与条款范围回答，奖项列仅代表部分个人奖项。'
        if event['event_id']=='2026PEL_S2':
            row['gaps'] = '缺少总决赛赛点细则|当前赛程文未提供总决赛日期'
            row['scope_limits'] += '联赛名单正文仅列俱乐部；已核实的个人阵容仅有天霸。'
        coverage.append(row)
    write_csv(OUT/'coverage.csv',coverage)
    (OUT/'documents.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    summary = dict(official_documents=sum(r['source_kind']!='project_methodology' for r in records),
                   project_methodology_documents=len(methods),total_markdown_documents=len(records),
                   related_seasons=sum(row['document_count']>0 for row in coverage),target_seasons=len(events),
                   seasons_with_detailed_rules=sum(bool(row['detailed_league_rules']) for row in coverage),
                   seasons_with_final_results=sum(bool(row['season_final_results']) for row in coverage),
                   direct_http_body_matches=sum(row['http_verification']=='matched' for row in checks.values()),
                   web_reader_verified_documents=sum(row['verification_method']=='web_reader_source_reading' for row in records),
                   linked_player_ids=len({pid for r in records for pid in r['player_ids']}),
                   ambiguous_names=sorted({r['source_name'] for r in identities if r['status']=='ambiguous'}))
    (OUT/'collection_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()

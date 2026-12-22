"""Functional stage-four checks against collected CSVs and real Streamlit pages."""
import csv
import io
import json
import math
from pathlib import Path
from unittest.mock import patch

import streamlit as st
import pandas as pd
from streamlit.testing.v1 import AppTest

from database import ROOT
import queries
from ui import chart_player_labels


def main():
    checks = []
    with (ROOT/'exports/player_stats_long.csv').open(encoding='utf-8-sig') as handle:
        source = list(csv.DictReader(handle))
    for event in ('2020PEL_S1','2023PEL_S1','2026PEL_S2'):
        for metric in ('general_kill_num','avg_hurt_to_people','avg_kd'):
            expected = {r['source_player_id']:float(r['normalized_value']) for r in source
                        if r['event_key']==event and r['metric_code']==metric}
            result = queries.get_leaderboard(event,metric,limit=1000)
            assert {r['source_player_id'] for r in result}==set(expected)
            assert all(math.isclose(r['value'],expected[r['source_player_id']],rel_tol=1e-10,abs_tol=1e-8) for r in result)
            assert [r['value'] for r in result]==sorted(expected.values(),reverse=True)
            ascending = queries.get_leaderboard(event,metric,limit=1000,ascending=True)
            assert [r['value'] for r in ascending]==sorted(expected.values())
            checks.append(f'CSV/SQL ascending and descending parity {event}/{metric}')
    tied = queries.get_leaderboard('2026PEL_S2','general_knockdown_num',limit=1000)
    by_value = {}
    for row in tied:
        if row['value'] in by_value:
            assert row['filtered_rank']==by_value[row['value']]
        by_value[row['value']]=row['filtered_rank']
    assert queries.get_leaderboard('unknown','avg_kill_num')==[]
    assert queries.get_leaderboard('2026PEL_S2','avg_kill_num',team='unknown')==[]
    try:
        queries.get_leaderboard('2026PEL_S2','value DESC; DROP TABLE players')
        raise AssertionError('Unknown metric should be rejected')
    except ValueError:
        pass
    assert len(queries.find_players('princess'))==2
    assert queries.list_players('definitely_no_such_player')==[]
    selected = ['60010488','60010490']
    comparisons = queries.compare_players(selected,['2026PEL_S1','2026PEL_S2'],['avg_kill_num','avg_hurt_to_people'])
    expected_pairs = {(r['event_key'],r['source_player_id'],r['metric_code']):float(r['normalized_value']) for r in source
                      if r['source_player_id'] in selected and r['event_key'] in ('2026PEL_S1','2026PEL_S2')
                      and r['metric_code'] in ('avg_kill_num','avg_hurt_to_people')}
    assert len(comparisons)==len(expected_pairs)
    assert all(math.isclose(r['value'],expected_pairs[(r['event_id'],r['source_player_id'],r['metric_id'])]) for r in comparisons)
    checks.extend(['equal values keep tied ranks','empty event and team','metric whitelist rejects SQL fragments',
                   'ambiguous nickname keeps both IDs','missing player search','multi-season player comparison source parity'])
    collision = pd.DataFrame(queries.get_leaderboard('2021PEL_S1','avg_kill_num',limit=1000))
    duplicate_names = collision['registered_name'].duplicated(keep=False)
    assert duplicate_names.any()
    collision_labels = chart_player_labels(collision)
    assert collision_labels.is_unique
    assert all(uid in label for uid,label in zip(collision.loc[duplicate_names,'player_id'],collision_labels[duplicate_names]))
    checks.append('same-season identical registered names retain distinct chart IDs')
    app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=45).run()
    assert not app.exception and len(app.get('plotly_chart'))==2
    for page in ['leaderboard','profile','compare','trends','quality']:
        app.switch_page(f'views/{page}.py').run()
        assert not app.exception, [(e.message) for e in app.exception]
        assert len(app.get('plotly_chart'))>=1
        checks.append(f'Streamlit page rendered {page}')
    app.switch_page('views/leaderboard.py').run()
    app.selectbox(key='rank_year').set_value(2020).run()
    app.selectbox(key='rank_event').set_value('2020PEL_S1').run()
    app.selectbox(key='rank_metric').set_value('general_kill_num').run()
    app.selectbox(key='rank_team').set_value('rng').run()
    app.selectbox(key='rank_order').set_value('数值从低到高').run()
    app.selectbox(key='rank_top').set_value(10).run()
    assert not app.exception
    expected = queries.get_leaderboard('2020PEL_S1','general_kill_num','rng',10,True)
    displayed = app.dataframe[0].value
    assert displayed['数值'].tolist()==[r['value'] for r in expected]
    assert displayed['当季注册名'].tolist()==[r['registered_name'] for r in expected]
    assert displayed['官方选手 ID'].tolist()==[r['player_id'] for r in expected]
    captured = []
    original_download = st.download_button

    def capture_download(*args,**kwargs):
        if kwargs.get('key')=='rank_csv':
            captured.append(args[1])
        return original_download(*args,**kwargs)

    with patch.object(st,'download_button',capture_download):
        app.run()
    csv_rows = list(csv.DictReader(io.StringIO(captured[0].decode('utf-8-sig'))))
    assert [float(r['数值']) for r in csv_rows]==displayed['数值'].tolist()
    checks.append('UI year/event/metric/team/order/Top N and downloaded CSV match shared query')
    app.switch_page('views/profile.py').run()
    app.text_input(key='profile_search').set_value('definitely_no_such_player').run()
    assert not app.exception and len(app.info)==1 and len(app.get('plotly_chart'))==0
    checks.append('UI empty profile search')
    app.switch_page('views/compare.py').run()
    app.multiselect(key='compare_players').set_value([selected[0]]).run()
    assert not app.exception and len(app.info)>=1 and len(app.get('plotly_chart'))==0
    app.multiselect(key='compare_players').set_value(selected).run()
    app.multiselect(key='compare_events').set_value(['2026PEL_S1','2026PEL_S2']).run()
    assert not app.exception and len(app.get('plotly_chart'))==4
    app.multiselect(key='compare_events').set_value(['2023PEL_S2']).run()
    assert not app.exception and any('缺少赛季记录' in message.value for message in app.info)
    checks.extend(['UI requires at least two players','UI multiple-season comparison','UI missing player season feedback'])
    app.switch_page('views/trends.py').run()
    app.multiselect(key='trend_players').set_value([]).run()
    assert not app.exception and len(app.get('plotly_chart'))==0
    app.multiselect(key='trend_players').set_value(selected).run()
    app.selectbox(key='trend_metric').set_value('avg_hurt_to_people').run()
    app.multiselect(key='trend_events').set_value(['2026PEL_S2','2020PEL_S1','2023PEL_S1']).run()
    assert not app.exception and len(app.get('plotly_chart'))==3
    checks.extend(['UI empty trends selection','UI trend metric and unordered season selection'])
    app.switch_page('views/quality.py').run()
    app.selectbox(key='quality_status').set_value('success_recovered_related_response').run()
    assert not app.exception and len(app.dataframe[0].value)==1
    checks.append('UI quality status filter')
    report = {'status':'passed','checks_count':len(checks),'checks':checks,
              'reference_events':['2020PEL_S1','2023PEL_S1','2026PEL_S2'],
              'tested_navigation_pages':6}
    out = ROOT/'exports/stage4'
    out.mkdir(parents=True,exist_ok=True)
    (out/'validation_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()

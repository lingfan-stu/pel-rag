"""Acceptance checks for real SQL, local semantic retrieval, logs and chat UI."""
import csv
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import qa
import rag_store
from database import ROOT, DEFAULT_DB, connect
from streamlit.testing.v1 import AppTest


def main():
    checks = []
    with tempfile.TemporaryDirectory(prefix='pel_qa_',dir=ROOT/'exports/stage5') as temporary:
        test_db = Path(temporary)/'qa.db'
        shutil.copyfile(DEFAULT_DB,test_db)
        def ask(question, **kwargs):
            result = qa.answer_question(question,'acceptance',db_path=test_db,**kwargs)
            assert not result['provider_errors'], result['provider_errors']
            return result

        for question,event,metric,team,ascending in [
            ('2026春季赛北京JDG谁的场均伤害最高？','2026PEL_S1','avg_hurt_to_people','lk',False),
            ('2026夏季赛天霸谁的场均淘汰最高？','2026PEL_S2','avg_kill_num','tianba',False),
            ('2020 S1总淘汰前3名是谁？','2020PEL_S1','general_kill_num',None,False),
            ('2023春季赛场均伤害最低的前3名是谁？','2023PEL_S1','avg_hurt_to_people',None,True),
            ('2026春季赛KD最高的前3名是谁？','2026PEL_S1','avg_kd',None,False)]:
            result = ask(question)
            assert result['plan']['action']=='leaderboard'
            expected = qa.queries.get_leaderboard(event,metric,team,1000,ascending)
            expected = [r for r in expected if r['filtered_rank']<=result['plan']['limit']]
            assert [(r['player_id'],r['value']) for r in result['rows']]==[(r['player_id'],r['value']) for r in expected]
            checks.append('SQL parity '+question)
        result = ask('Paraboy和导师的2025、2026年表现有什么变化？')
        assert result['plan']['action']=='compare' and len(result['rows'])==24
        assert {r['event_id'] for r in result['rows']}=={'2025PEL_S1','2025PEL_S2','2026PEL_S1','2026PEL_S2'}
        checks.append('four-season two-player comparison')
        result = ask('伞兵2026春季赛的场均伤害是多少？')
        assert len(result['rows'])==1 and result['rows'][0]['player_id']=='60010488'
        checks.append('Paraboy Chinese alias')
        result = ask('青稚正式比赛的场均击杀是多少')
        assert result['status']=='success' and result['plan']['action']=='history'
        assert result['plan']['players']==['60432810'] and result['plan']['metrics']==['avg_kill_num']
        expected = qa.queries.read_rows('''SELECT event_id,value FROM v_player_stats
            WHERE player_id=? AND metric_id=? ORDER BY event_id''',('60432810','avg_kill_num'))
        assert sorted((r['event_id'],r['value']) for r in result['rows'])==[(r['event_id'],r['value']) for r in expected]
        assert '未指定赛季' in result['answer'] and '暂不计算跨赛季或生涯合并场均' in result['answer']
        checks.append('Qingzhi average kills routes to exact player SQL and preserves season scope')
        for wording in ['场均击杀数','平均每局击杀','场均淘汰']:
            plan = qa.parse_question('青稚2026春季赛的'+wording)
            assert plan['metrics']==['avg_kill_num'] and plan['action']=='history'
        plan = qa.parse_question('青稚2026春季赛场均击杀和总击杀数')
        assert set(plan['metrics'])=={'avg_kill_num','general_kill_num'}
        checks.append('kill metric synonyms keep average and total distinct')
        result = ask('青雉正式比赛的场均击杀是多少')
        assert result['status']=='clarify' and '青稚' in result['answer'] and not result['rows']
        checks.append('unconfirmed name correction asks for clarification')
        result = ask('青稚正式比赛的场均击杀是多少',overrides={'players':['60010009','60010080','60128658','60010486']})
        assert result['status']=='clarify' and '清除查询筛选' in result['answer'] and not result['rows']
        checks.append('conflicting player filters cannot silently replace named player')
        result = ask('场均击杀是多少',overrides={'players':['60432810'],'events':['2026PEL_S1']})
        assert result['plan']['action']=='history' and len(result['rows'])==1
        checks.append('filter-only player statistics choose SQL after applying filters')
        with (ROOT/'exports/stage5/gold_questions.csv').open(encoding='utf-8-sig') as handle:
            gold = list(csv.DictReader(handle))
        retrieval_results = []
        for item in gold:
            if item['question_type'] in {'insufficient_evidence','identity_ambiguity','season_disambiguation'}:
                continue
            result = ask(item['question'])
            expected = set(item['expected_doc_ids'].split('|'))
            actual = {r['doc_id'] for r in result['evidence']}
            hit = bool(expected & actual)
            retrieval_results.append(dict(question_id=item['question_id'],question=item['question'],hit=hit,
                                          expected=sorted(expected),retrieved=sorted(actual)))
        assert all(r['hit'] for r in retrieval_results), [r for r in retrieval_results if not r['hit']]
        checks.append('positive source questions retrieve expected evidence')
        for question,status in [
            ('魏无羡2022春季赛的场均淘汰是多少？','clarify'),
            ('2026年的场均伤害排行榜','clarify'),
            ('春季赛谁获得冠军？','clarify'),
            ('2019年的场均淘汰最高是谁？','unsupported'),
            ('给出所有选手逐局路线和圈运','unsupported'),
            ('2025春季赛谁获得冠军？','insufficient_evidence'),
            ('2026夏季赛总决赛的完整赛点规则是什么？','insufficient_evidence')]:
            result = ask(question)
            assert result['status']==status,(question,result['status'])
            checks.append(status+' '+question)
        result = ask('花花2026春季赛有什么荣誉，场均伤害如何？')
        assert len(result['rows'])==1 and result['evidence'] and {'S1','T1'}<={c['id'] for c in result['citations']}
        checks.append('mixed SQL and player-filtered text')
        result = ask('魏无羡2022春季赛的场均淘汰是多少？',overrides={'players':['60010586']})
        assert result['plan']['players']==['60010586']
        checks.append('explicit player disambiguation')
        result = ask('那2025春季赛呢？',overrides={'context':qa.parse_question('Paraboy2026春季赛场均伤害是多少？')})
        assert result['plan']['players']==['60010488'] and result['plan']['events']==['2025PEL_S1']
        checks.append('follow-up preserves resolved player and metric')
        qa.feedback(result['log_id'],'acceptance','helpful',test_db)
        logs = qa.history('acceptance',test_db)
        assert logs[-1]['feedback']=='helpful' and json.loads(logs[-1]['sql_result'])
        assert qa.history('other_session',test_db)==[]
        checks.append('persistent logs evidence feedback and session isolation')
        try:
            qa.validate_plan({'action':'leaderboard','sql':'DROP TABLE players'})
            raise AssertionError('Arbitrary SQL should be rejected')
        except ValueError:
            checks.append('unknown plan fields rejected')
        plan = qa.parse_question('2026春季赛谁获得冠军？')
        with patch.object(qa,'chat_configured',return_value=True), patch.object(qa,'plan_question',return_value=(plan,'search_knowledge')), patch.object(qa,'cloud_json',return_value={'claims':[{'text':'凭空出现999999分','citations':['T999']}]}):
            result = qa.answer_question('2026春季赛谁获得冠军？','acceptance',use_cloud=True,db_path=test_db)
            assert result['mode']=='local_evidence' and '999999' not in result['answer']
        checks.append('mocked unsupported model citation falls back to evidence')
    index = rag_store.build_index()
    assert index['status']=='unchanged' and index['new_embeddings']==0
    checks.append('idempotent index update')
    fixture = ROOT/'storage/qa_index_validation'
    fixture_data = fixture/'data'
    fixture_data.mkdir(parents=True,exist_ok=True)
    original_root,original_manifest = rag_store.INDEX_ROOT,rag_store.MANIFEST
    try:
        rag_store.INDEX_ROOT = fixture/'chroma'
        rag_store.MANIFEST = fixture/'chroma/active.json'
        rag_store.client.cache_clear()
        for name in ['pel_text_001.md','pel_text_002.md']:
            shutil.copyfile(ROOT/'data'/name,fixture_data/name)
        rag_store.build_index(fixture_data)
        assert rag_store.build_index(fixture_data)['new_embeddings']==0
        changed = fixture_data/'pel_text_002.md'
        changed.write_text(changed.read_text(encoding='utf-8').replace('5月28日','5月29日'),encoding='utf-8')
        assert rag_store.build_index(fixture_data)['new_embeddings']==1
        assert changed.resolve().is_relative_to(fixture.resolve())
        changed.unlink()
        assert rag_store.build_index(fixture_data)['chunks']==1
        active = rag_store.active_manifest()
        assert rag_store.client().get_collection(active['collection'],embedding_function=None).count()==1
        checks.append('isolated index add modify delete and unchanged vector reuse')
        bad = fixture_data/'invalid.md'
        bad.write_text('invalid document',encoding='utf-8')
        before = rag_store.MANIFEST.read_bytes()
        try:
            rag_store.build_index(fixture_data)
            raise AssertionError('Corrupt document should stop publication')
        except ValueError:
            assert rag_store.MANIFEST.read_bytes()==before
        finally:
            bad.unlink()
        checks.append('failed indexing preserves previous active generation')
        (fixture_data/'pel_text_001.md').unlink()
        assert rag_store.build_index(fixture_data)['chunks']==0
        assert rag_store.retrieve('谁获得冠军？')==[]
        checks.append('withdrawing all documents publishes an empty active index')
    finally:
        rag_store.INDEX_ROOT,rag_store.MANIFEST = original_root,original_manifest
        rag_store.client.cache_clear()
    with patch.object(qa,'chat_configured',return_value=False):
        app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
        app.switch_page('views/chat.py').run()
        assert not app.exception
        app.chat_input[0].set_value('2026春季赛北京JDG谁的场均伤害最高？').run()
        assert not app.exception and len(app.dataframe)==1
        app.run()
        assert len(app.chat_message)>=2 and len(app.dataframe)==1
        app.chat_input[0].set_value('Paraboy和导师的2025、2026年表现有什么变化？').run()
        assert not app.exception and len(app.get('plotly_chart'))==3
        app.run()
        assert not app.exception and len(app.get('plotly_chart'))==3
        app.multiselect(key='qa_players').set_value(['60010009','60010080','60128658','60010486']).run()
        app.chat_input[0].set_value('青稚正式比赛的场均击杀是多少').run()
        assert not app.exception and any('选手筛选不一致' in item.value for item in app.markdown)
        next(button for button in app.button if button.label=='清除查询筛选').click().run()
        assert app.multiselect(key='qa_players').value==[]
        app.chat_input[0].set_value('青稚正式比赛的场均击杀是多少').run()
        assert not app.exception
        assert set(app.dataframe[-1].value['官方选手 ID'])=={'60432810'}
    checks.append('normal chat page submit and persisted history rerender')
    checks.append('chat comparison charts survive history rerender')
    checks.append('chat reports conflicting filters, clears them and answers exact original question')
    result = dict(status='passed',checks_count=len(checks),checks=checks,
                  positive_source_questions=len(retrieval_results),hits=sum(r['hit'] for r in retrieval_results),
                  retrieval_results=retrieval_results,cloud_live_tested=False,
                  cloud_unverified_reason='Offline suite; live provider checks recorded separately.')
    (ROOT/'exports/stage5/qa_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:value for key,value in result.items() if key not in {'checks','retrieval_results'}},ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()

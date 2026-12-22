"""Conversational regressions. --live explicitly enables billed provider requests."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import qa
from database import ROOT, DEFAULT_DB


def main():
    live = '--live' in sys.argv
    results = []
    with tempfile.TemporaryDirectory(prefix='conversation_',dir=ROOT/'exports/stage5') as folder:
        db = Path(folder)/'qa.db'
        shutil.copyfile(DEFAULT_DB,db)
        for question,player,event,metric in [
            ('青稚去年夏天每局能打掉几个','60432810','2025PEL_S2','avg_kill_num'),
            ('26春伞兵的输出如何','60010488','2026PEL_S1','avg_hurt_to_people'),
            ('青稚2026春季赛能活多久','60432810','2026PEL_S1','avg_survive_time')]:
            p=qa.parse_question(question)
            assert p['players']==[player] and p['events']==[event] and p['metrics']==[metric],p
        rows=qa.sql_evidence(qa.parse_question('青稚2025和2026的场均淘汰趋势'))
        computed=qa.analyze(rows)
        assert computed[0]['peak_value']==max(r['value'] for r in rows) and computed[0]['change']==round(rows[-1]['value']-rows[0]['value'],6),computed
        assert not qa.analyze([{**r,'quality_flags':'source_all_zero_unverified'} for r in rows])
        for metric,unit in [('命中率','百分点'),('场均生存时间','秒')]:
            items=qa.analyze(qa.sql_evidence(qa.parse_question('青稚2025和2026的'+metric+'趋势')))
            assert items and items[0]['change_unit']==unit
        previous=qa.answer_question('青稚2026春季赛场均淘汰是多少','memory',db_path=db)
        followup=qa.answer_question('那2025春季赛呢','memory',db_path=db)
        assert followup['plan']['players']==['60432810'] and followup['plan']['events']==['2025PEL_S1']
        desired=qa.parse_question('青稚2026春季赛场均淘汰是多少')
        with patch.object(qa,'chat_configured',return_value=True),patch.object(qa,'plan_question',return_value=(desired,'query_stats')),patch.object(qa,'cloud_json',side_effect=ValueError('Invalid model answer')):
            result=qa.answer_question('青稚26春一把能收几个人头','fallback',use_cloud=True,db_path=db)
            assert result['rows'][0]['display_value']=='1.64' and result['mode']=='local_evidence'
        results.append(dict(check='offline synonyms, dates, memory, verified calculations and provider fallback',passed=True))
        if live:
            cases=[
                ('single','青稚去年夏天每局能打掉几个',{'players':['60432810'],'events':['2025PEL_S2'],'metrics':['avg_kill_num']}),
                ('talk','青稚26春一把能收几个人头',{'players':['60432810'],'events':['2026PEL_S1'],'metrics':['avg_kill_num']}),
                ('talk','那夏季呢',{'players':['60432810'],'events':['2026PEL_S2'],'metrics':['avg_kill_num']}),
                ('talk','和伞兵比呢，画个图',{'players':['60432810','60010488'],'events':['2026PEL_S2'],'metrics':['avg_kill_num']}),
                ('trend','青稚这两年收割能力有没有退步，按场均淘汰看',{'players':['60432810'],'metrics':['avg_kill_num']}),
                ('rules','26春常规赛怎么才能进决赛',{'action':'text','events':['2026PEL_S1']}),
                ('unknown','青稚26春助攻了几次',{'action':('clarify','unsupported')}),
                ('peak','青稚最猛的是哪一季',{'players':['60432810']})]
            for session,question,expected in cases:
                result=qa.answer_question(question,session,use_cloud=True,db_path=db)
                p=result['plan']
                ok=all(set(p[k])==set(v) if isinstance(v,list) else p[k] in v if isinstance(v,tuple) else p[k]==v for k,v in expected.items())
                ok=ok and result['tool']!='local_rules' and not result['provider_errors']
                if session=='rules':
                    ok=ok and bool(result['evidence'])
                elif p['action'] not in {'clarify','unsupported'}:
                    ok=ok and bool(result['rows']) and result['mode'] in {'bailian','bailian_tools'}
                if session=='trend':
                    ok=ok and bool(result['analysis'])
                item=dict(question=question,passed=ok,plan=p,tool=result['tool'],mode=result['mode'],errors=result['provider_errors'],diagnostics=result['diagnostics'],answer=result['answer'],analysis=result['analysis'])
                results.append(item)
                print(json.dumps(item,ensure_ascii=True),flush=True)
    report=dict(passed=all(r['passed'] for r in results),live=live,results=results)
    (ROOT/'exports/stage5'/('conversation_live.json' if live else 'conversation_offline.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(passed=report['passed'],live=live,cases=len(results))))
    assert report['passed']


if __name__=='__main__':
    main()

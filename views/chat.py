"""Interactive SQL and RAG question answering with persistent session history."""
import json
import os
import uuid

import pandas as pd
import plotly.express as px
import streamlit as st

import qa
from database import ROOT
from ui import LABELS, UNITS, chart, notes

st.title('PEL 智能问答')
st.caption('查询选手赛季统计、比较表现，或查阅赛制、荣誉与阵容资料。')
if 'chat_session_id' not in st.session_state:
    st.session_state.chat_session_id = uuid.uuid4().hex
session_id = st.session_state.chat_session_id
configured = qa.chat_configured()
def clear_query_filters():
    st.session_state.qa_events = []
    st.session_state.qa_players = []

if st.session_state.get('qa_events') or st.session_state.get('qa_players'):
    st.info('当前启用了查询筛选。若问题涉及其他选手，请先清除或调整筛选。')
    st.button('清除查询筛选',on_click=clear_query_filters)
with st.expander('限定查询范围'):
    st.caption('这里选择的赛事与选手优先于问题文字。')
    events = {e['event_id']:e['name'] for e in qa.queries.list_events()}
    players = {p['player_id']:p['display_name']+' · '+p['player_id'] for p in qa.queries.list_players()}
    selected_events = st.multiselect('赛事',list(events),format_func=events.get,key='qa_events')
    selected_players = st.multiselect('选手',list(players),format_func=players.get,max_selections=4,key='qa_players')
    cloud = st.toggle('使用百炼理解问题与生成回答',value=configured,disabled=not configured,key='qa_cloud')
    st.caption('生成模型 · '+os.getenv('PEL_CHAT_MODEL','qwen4-35b-a3b'))
    if not configured:
        st.info('当前使用本地证据模式。配置项目 .env 中的百炼 API Key 后可启用生成回答。')
    st.caption('会话编号 · '+session_id)
    resume = st.text_input('恢复会话编号',key='qa_resume')
    if st.button('恢复会话') and resume:
        try:
            uuid.UUID(hex=resume)
            st.session_state.chat_session_id = resume
            st.rerun()
        except ValueError:
            st.warning('请输入有效的会话编号。')
    if st.button('开启新会话'):
        st.session_state.chat_session_id = uuid.uuid4().hex
        st.rerun()


def render_details(rows,citations,plan=None):
    if plan and plan.get('reason'):
        st.caption('本次理解 · '+plan['reason'])
    if rows:
        columns = ['event_name','player_id','registered_name','historical_team_name','metric_name','display_value','unit','filtered_rank']
        table = pd.DataFrame(rows)[columns].rename(columns=LABELS)
        table['单位'] = table['单位'].map(lambda value:UNITS.get(value,value))
        table['质量提示'] = [notes(row.get('quality_flags')) for row in rows]
        st.dataframe(table,hide_index=True,width='stretch')
        if plan and plan['action'] in {'history','compare','mixed'} and (len(plan['events'])>1 or len(plan['players'])>1):
            event_order = [e['event_id'] for e in reversed(qa.queries.list_events()) if e['event_id'] in plan['events']]
            for metric,group in pd.DataFrame(rows).groupby('metric_id',sort=False):
                series = []
                for player,values in group.groupby('player_id',sort=False):
                    grid = pd.DataFrame({'event_id':event_order})
                    values = grid.merge(values,on='event_id',how='left')
                    values['赛事'] = values['event_id'].map(events)
                    values['选手'] = players.get(player,player)
                    series.append(values)
                plot = pd.concat(series,ignore_index=True)
                unit = group.iloc[0]['unit']
                title = str(group.iloc[0]['metric_name'])+'（'+UNITS.get(unit,unit)+'）'
                if len(event_order)>1:
                    figure = px.line(plot,x='赛事',y='value',color='选手',markers=True,labels={'value':title})
                    figure.update_traces(connectgaps=False)
                else:
                    figure = px.bar(plot,x='选手',y='value',color='选手',labels={'value':title})
                chart(figure,key='qa_chart_'+str(plan.get('_render_id','current'))+'_'+metric)
        if plan and len(plan['players'])>=2 and len(plan['metrics'])>=3 and len(plan['events'])==1:
            radar = []
            for metric in plan['metrics']:
                population = pd.DataFrame(qa.queries.get_leaderboard(plan['events'][0],metric,limit=1000))
                population = population[population['value'].notna() & ~population['quality_flags'].fillna('').str.contains('source_all_zero_unverified')].copy()
                population['联盟百分位'] = population['value'].rank(pct=True)*100
                for _,row in population[population['player_id'].isin(plan['players'])].iterrows():
                    radar.append({'选手':players.get(row['player_id'],row['player_id']),'指标':row['metric_name'],'联盟百分位':row['联盟百分位'],'原值':row['display_value']})
            if radar:
                st.caption('雷达图按该赛季联盟百分位展示，各指标数值越大百分位越高，不代表综合评分。')
                figure = px.line_polar(pd.DataFrame(radar),r='联盟百分位',theta='指标',color='选手',line_close=True,hover_data=['原值'],range_r=[0,100])
                chart(figure,key='qa_radar_'+str(plan.get('_render_id','current')))
    for citation in citations:
        with st.expander('['+citation['id']+'] '+citation['title']):
            st.write(citation['locator'])
            if citation.get('url'):
                st.link_button('查看来源原文',citation['url'])
            elif citation.get('source_path'):
                st.caption('项目来源 · '+citation['source_path'])


messages = qa.history(session_id)
for message in messages:
    with st.chat_message('user'):
        st.write(message['user_query'])
    with st.chat_message('assistant'):
        st.markdown(message['bot_response'])
        st.caption('回答方式 · '+str(message.get('model_mode') or '历史记录'))
        saved_plan = json.loads(message['query_parameters'] or '{}')
        saved_plan['_render_id'] = message['id']
        render_details(json.loads(message['sql_result'] or '[]'),json.loads(message['citations'] or '[]'),saved_plan)
        choice = st.feedback('thumbs',key='feedback_'+str(message['id']))
        if choice is not None:
            qa.feedback(message['id'],session_id,'helpful' if choice else 'unhelpful')

question = st.chat_input('例如：2026春季赛北京JDG谁的场均伤害最高？',key='qa_input')
if question:
    with st.chat_message('user'):
        st.write(question)
    with st.chat_message('assistant'):
        with st.spinner('正在查询统计与资料证据…'):
            try:
                overrides = {'events':selected_events,'players':selected_players}
                result = qa.answer_question(question,session_id,overrides,use_cloud=cloud)
            except Exception as error:
                st.error('本次处理未完成，错误类型为 '+type(error).__name__+'。请检查索引及模型配置后重试。')
                st.stop()
        st.write_stream(result['answer'][start:start+40] for start in range(0,len(result['answer']),40))
        result['plan']['_render_id'] = result['log_id']
        render_details(result['rows'],result['citations'],result['plan'])
        if result['provider_errors']:
            st.info('部分服务未完成，本次显示可用查询结果与原始资料证据。错误类型为 '+', '.join(result['provider_errors']))
        st.caption('回答方式 · '+result['mode']+'　用时 · '+str(result['latency_ms'])+' ms')
        st.feedback('thumbs',key='feedback_'+str(result['log_id']))

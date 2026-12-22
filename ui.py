"""Streamlit analysis pages backed by the shared read-only query service."""
import itertools
import json

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from database import DEFAULT_DB
import queries

COLORS = ['#087f73','#4669c8','#dd8a29','#b85c91']
UNITS = {'count':'次','count_per_match':'次 / 场','ratio':'比值','percent':'%',
         'seconds':'秒','meters':'米','damage_points':'伤害','damage_points_per_match':'伤害 / 场'}
FLAGS = {'source_all_zero_unverified':'该赛季此指标全零，口径待核验',
         'recovered_related_response':'由相关官方响应补齐',
         'pagination_cross_verified':'分页已交叉核验',
         'percentage_outside_expected_range':'比例超出预期范围'}
LABELS = {'filtered_rank':'筛选内排名','official_rank':'官方名次','calculated_rank_desc':'全赛季数值降序排名',
          'registered_name':'当季注册名','historical_team_name':'当季战队','value':'数值','display_value':'官网显示值',
          'appearances':'出场数','quality_note':'质量提示','source_url':'官方来源','event_name':'赛事',
          'nickname':'当季昵称','player_id':'官方选手 ID','metric_name':'指标','unit':'单位','raw_path':'原始来源文件',
          'collected_at':'采集时间','source_sort':'来源查询指标','display_name':'当前昵称'}


@st.cache_data(ttl=60, show_spinner=False)
def cached_query(name, args, database_stamp):
    return getattr(queries,name)(*args)


def load(name, *args):
    return cached_query(name,args,DEFAULT_DB.stat().st_mtime_ns)


def frame(rows):
    return pd.DataFrame(rows)


def chart_player_labels(data):
    """Distinguish real same-season nickname collisions without merging identities."""
    names = data['registered_name'].astype(str)
    return names.where(~names.duplicated(keep=False), names+' · '+data['player_id'].astype(str))


def chart(figure, key=None):
    figure.update_layout(template='plotly_white',paper_bgcolor='rgba(0,0,0,0)',
                         plot_bgcolor='rgba(0,0,0,0)',font=dict(family='Arial, Microsoft YaHei, sans-serif',color='#253b52'),
                         colorway=COLORS,margin=dict(t=35,b=45,l=35,r=20),legend_title_text='')
    st.plotly_chart(figure,width='stretch',key=key)


def notes(value):
    return '；'.join(FLAGS.get(flag,flag) for flag in json.loads(value or '[]'))


def show_table(data, columns, filename, key):
    if data.empty:
        st.info('当前条件下没有可用记录。')
        return
    visible = data.copy()
    if 'quality_flags' in visible:
        visible['quality_note'] = visible['quality_flags'].map(notes)
    visible = visible[[column for column in columns if column in visible]].rename(columns=LABELS)
    st.dataframe(visible,hide_index=True,width='stretch',
                 column_config={'官方来源':st.column_config.LinkColumn('官方来源',display_text='赛事中心')})
    st.download_button('下载当前结果 CSV',visible.to_csv(index=False).encode('utf-8-sig'),filename,
                       mime='text/csv',key=key)


def catalogs():
    events = load('list_events')
    metrics = {m['metric_id']:m for m in load('list_metrics')}
    return events,metrics


def event_picker(events, key, label='赛事'):
    names = {e['event_id']:e['name'] for e in events}
    return st.selectbox(label,list(names),format_func=names.get,key=key)


def metric_picker(metrics, key, default='avg_kill_num'):
    codes = list(metrics)
    return st.selectbox('统计指标',codes,index=codes.index(default),format_func=lambda code:metrics[code]['name'],key=key)


def player_labels(players):
    return {p['player_id']:f'{p["display_name"]} · {p["player_id"]}' for p in players}


def metric_note(metric):
    st.caption(f'单位 · {UNITS.get(metric["normalized_unit"],metric["normalized_unit"])}　｜　{metric["caveat"]}')


def overview():
    st.title('PEL 历史赛事总览')
    st.caption('从单季表现到生涯轨迹，查看官方已公开的选手统计。')
    events,metrics = catalogs()
    data = load('quality_data')
    players = load('list_players')
    cols = st.columns(4)
    for col,label,value in zip(cols,['联赛赛季','官方选手 ID','可查询指标','统计记录'],
                               [len(events),len(players),len(metrics),sum(r['player_count'] for r in data['coverage'])]):
        col.metric(label,f'{value:,}')
    st.subheader('各赛季参赛选手')
    population = frame(data['populations'])
    chart(px.bar(population,x='event_name',y='player_count',labels={'event_name':'赛事','player_count':'选手数'},
                 color_discrete_sequence=COLORS,text_auto=True))
    st.subheader('最新赛季 · 场均淘汰')
    top = frame(load('get_leaderboard',events[0]['event_id'],'avg_kill_num',None,10))
    top['chart_player'] = chart_player_labels(top)
    chart(px.bar(top.sort_values('value'),x='value',y='chart_player',orientation='h',
                 labels={'value':'场均淘汰','chart_player':''},color_discrete_sequence=COLORS))
    st.caption('2019 年未列入当前官网目录。同名但官方 ID 不同的记录保留为不同身份。')


def leaderboard():
    st.title('赛事排行榜')
    events,metrics = catalogs()
    years = sorted({e['year'] for e in events},reverse=True)
    cols = st.columns([1,2,2])
    with cols[0]:
        year = st.selectbox('年份',['全部']+years,key='rank_year')
    selected_events = events if year=='全部' else [e for e in events if e['year']==year]
    with cols[1]:
        event = event_picker(selected_events,'rank_event')
    with cols[2]:
        metric = metric_picker(metrics,'rank_metric')
    cols = st.columns([2,1,1,1])
    teams = {t['team_id']:t['name'] for t in load('list_teams',event)}
    with cols[0]:
        team = st.selectbox('战队',[None]+list(teams),format_func=lambda t:teams.get(t,'全部战队'),key='rank_team')
    with cols[1]:
        ascending = st.selectbox('排列方式',['数值从高到低','数值从低到高'],key='rank_order')=='数值从低到高'
    with cols[2]:
        top_n = st.selectbox('显示人数',[10,20,50,100,1000],index=1,format_func=lambda n:'全部' if n==1000 else f'Top {n}',key='rank_top')
    with cols[3]:
        st.number_input('最少出场数',min_value=0,value=0,disabled=True,help='当前缺少独立核验的出场数，暂不启用此筛选。')
    metric_note(metrics[metric])
    result = frame(load('get_leaderboard',event,metric,team,top_n,ascending))
    st.caption('筛选内排名按当前战队和排序条件计算，同值并列。官方名次保留来源公布值，补齐记录的官方名次为空。')
    if result.empty:
        st.info('当前条件下没有可用记录。')
        return
    result['chart_player'] = chart_player_labels(result)
    chart(px.bar(result.head(20).iloc[::-1],x='value',y='chart_player',orientation='h',
                 labels={'value':metrics[metric]['name'],'chart_player':''},color_discrete_sequence=COLORS))
    show_table(result,['filtered_rank','official_rank','player_id','registered_name','historical_team_name','value','display_value',
                       'appearances','quality_note','source_url'],f'{event}_{metric}.csv','rank_csv')


def profile():
    st.title('选手档案')
    search = st.text_input('搜索选手 ID、当前或历史昵称',key='profile_search',placeholder='例如 Paraboy、Order 或 60010488')
    players = load('list_players',search)
    if not players:
        st.info('未找到匹配选手，请尝试其他昵称或官方 ID。')
        return
    labels = player_labels(players)
    default = next((i for i,p in enumerate(players) if p['player_id']=='60010488'),0)
    uid = st.selectbox('选择选手',list(labels),index=default,format_func=labels.get,key='profile_player')
    roster = frame(load('player_roster_history',uid))
    st.subheader(labels[uid])
    cols = st.columns(3)
    cols[0].metric('已收录赛季',roster['event_id'].nunique())
    cols[1].metric('历史战队来源 ID',roster['team_id'].nunique())
    cols[2].metric('历史昵称',roster['nickname'].nunique())
    _,metrics = catalogs()
    latest = roster.iloc[-1]['event_id']
    cards = ['avg_kill_num','avg_hurt_to_people','general_kill_num']
    st.caption(f'最近收录赛事 · {roster.iloc[-1]["event_name"]}')
    for col,code in zip(st.columns(3),cards):
        record = next((r for r in load('get_leaderboard',latest,code,None,1000) if r['player_id']==uid),None)
        col.metric(metrics[code]['name'],record['display_value'] if record else '—')
    metric = metric_picker(metrics,'profile_metric')
    metric_note(metrics[metric])
    history = frame(load('get_player_history',uid,metric))
    all_events = list(reversed(load('list_events')))
    grid = frame([{'event_id':e['event_id'],'event_name':e['name']} for e in all_events])
    history_plot = grid.merge(history.drop(columns=['event_name']),on='event_id',how='left')
    fig = px.line(history_plot,x='event_name',y='value',markers=True,labels={'event_name':'赛事','value':metrics[metric]['name']})
    fig.update_traces(connectgaps=False)
    chart(fig)
    st.caption('折线中的空缺表示该官方 ID 在对应赛季缺少记录。')
    history['player_id'] = uid
    show_table(history,['event_name','player_id','registered_name','historical_team_name','value','unit','official_rank','quality_note','source_url'],
               f'player_{uid}_{metric}.csv','profile_csv')
    with st.expander('历史昵称与所属战队',expanded=False):
        st.dataframe(roster[['event_name','nickname','historical_team_name','appearances','appearances_status']].rename(
            columns={**LABELS,'appearances_status':'出场数核验状态'}),hide_index=True,width='stretch')
    st.link_button('查看官方选手资料',f'https://gp.qq.com/act/a20210207match_data/pc_member.html?user_id={uid}')


def comparison():
    st.title('选手对比')
    events,metrics = catalogs()
    players = load('list_players')
    labels = player_labels(players)
    defaults = ['60010488','60010490']
    selected = st.multiselect('选择两至四名选手',list(labels),default=[p for p in defaults if p in labels],
                              format_func=labels.get,max_selections=4,key='compare_players')
    event_names = {e['event_id']:e['name'] for e in events}
    selected_events = st.multiselect('比较赛事',list(event_names),default=[events[0]['event_id']],
                                     format_func=event_names.get,key='compare_events')
    codes = st.multiselect('比较指标',list(metrics),default=['avg_kill_num','avg_hurt_to_people','avg_knockdown_num','avg_survive_time'],
                           format_func=lambda m:metrics[m]['name'],max_selections=6,key='compare_metrics')
    if len(selected)<2 or not selected_events or not codes:
        st.info('请选择至少两名选手、一个赛事和一个指标。')
        return
    result = frame(load('compare_players',tuple(selected),tuple(selected_events),tuple(codes)))
    if result.empty:
        st.info('所选选手在这些赛事中没有对应记录。')
        return
    present = set(zip(result['player_id'],result['event_id']))
    missing = [f'{labels[p]} / {event_names[e]}' for p,e in itertools.product(selected,selected_events) if (p,e) not in present]
    if missing:
        st.info('缺少赛季记录：'+'、'.join(missing))
    result['选手'] = result['player_id'].map(labels)
    for code in codes:
        subset = result[result['metric_id']==code]
        metric = metrics[code]
        st.subheader(metric['name'])
        chart(px.bar(subset,x='event_name',y='value',color='选手',barmode='group',
                     labels={'event_name':'赛事','value':f'{metric["name"]}（{UNITS.get(metric["normalized_unit"],metric["normalized_unit"])}）'},
                     color_discrete_sequence=COLORS))
    if len(selected_events)==1 and len(codes)>=3:
        st.subheader('同赛季数值百分位')
        st.caption('基准为该赛季全体已收录选手。同值采用平均名次，再映射到 0—100；单一样本取 50。各指标战术意义请结合指标字典解读。')
        radar = go.Figure()
        percentile = {}
        eligible_codes = []
        for code in codes:
            population = frame(load('metric_population',selected_events[0],code))
            if population['quality_flags'].str.contains('source_all_zero_unverified').any():
                st.caption(f'{metrics[code]["name"]} 在该赛季全零，未进入雷达图。')
                continue
            valid = population.dropna(subset=['value']).copy()
            if valid['player_id'].duplicated().any():
                st.caption('该指标存在同一选手多战队记录，请使用上方原始数值比较。')
                continue
            valid['percentile'] = (valid['value'].rank(method='average')-1)/(len(valid)-1)*100 if len(valid)>1 else 50
            eligible_codes.append(code)
            percentile[code] = dict(zip(valid['player_id'],valid['percentile']))
        if len(eligible_codes)>=3:
            for uid in selected:
                values = [percentile[code].get(uid) for code in eligible_codes]
                if any(v is None for v in values):
                    continue
                theta = [metrics[code]['name'] for code in eligible_codes]
                radar.add_trace(go.Scatterpolar(r=values+[values[0]],theta=theta+[theta[0]],fill='toself',name=labels[uid]))
            radar.update_layout(polar=dict(radialaxis=dict(visible=True,range=[0,100])))
            chart(radar)
    show_table(result,['event_name','player_id','registered_name','historical_team_name','metric_name','value','unit','quality_note','source_url'],
               'player_comparison.csv','compare_csv')
    st.caption('场均与比率按赛季分别呈现。出场数暂缺独立核验来源。')


def trends():
    st.title('跨赛季趋势')
    events,metrics = catalogs()
    chronological = list(reversed(events))
    names = {e['event_id']:e['name'] for e in chronological}
    players = load('list_players')
    labels = player_labels(players)
    selected = st.multiselect('选择选手',list(labels),default=['60010488','60010490'],format_func=labels.get,max_selections=4,key='trend_players')
    metric = metric_picker(metrics,'trend_metric')
    selected_events = st.multiselect('赛季范围',list(names),default=list(names),format_func=names.get,key='trend_events')
    if not selected or not selected_events:
        st.info('请选择选手和赛季范围。')
        return
    metric_note(metrics[metric])
    rows = [{**r,'player_id':uid} for uid in selected for r in load('get_player_history',uid,metric) if r['event_id'] in selected_events]
    if not rows:
        st.info('当前范围内没有可用记录。')
        return
    result = frame(rows)
    if result.duplicated(['event_id','player_id']).any():
        st.info('存在同赛季多战队记录，以下按历史战队分别展示。')
        result['series'] = result['player_id'].map(labels)+' / '+result['historical_team_name']
    else:
        result['series'] = result['player_id'].map(labels)
    ordered_events = [e for e in names if e in selected_events]
    series_rows = []
    for series,group in result.groupby('series',sort=False):
        base = frame([{'event_id':e,'event_name':names[e]} for e in ordered_events])
        merged = base.merge(group.drop(columns=['event_name']),on='event_id',how='left')
        merged['series'] = series
        series_rows.append(merged)
    plot = pd.concat(series_rows,ignore_index=True)
    fig = px.line(plot,x='event_name',y='value',color='series',markers=True,
                  labels={'event_name':'赛事','value':metrics[metric]['name'],'series':'选手'},color_discrete_sequence=COLORS)
    fig.update_traces(connectgaps=False)
    chart(fig)
    st.caption('空缺赛季保持断点，数值采用同一指标的原始单位换算结果。')
    st.subheader('赛季内选手分布')
    distribution_event = event_picker([e for e in events if e['event_id'] in selected_events],'distribution_event')
    population = frame(load('metric_population',distribution_event,metric))
    if not population.empty:
        left,right = st.columns(2)
        with left:
            chart(px.histogram(population,x='value',nbins=18,labels={'value':metrics[metric]['name']},color_discrete_sequence=COLORS))
        with right:
            chart(px.box(population,y='value',points='all',hover_data=['registered_name','player_id'],
                         labels={'value':metrics[metric]['name']},color_discrete_sequence=COLORS))
    show_table(result,['event_name','player_id','registered_name','historical_team_name','value','unit','official_rank','quality_note','source_url'],
               f'trends_{metric}.csv','trend_csv')


def quality():
    st.title('数据质量与来源')
    data = load('quality_data')
    coverage = frame(data['coverage'])
    findings = frame(data['findings'])
    cols = st.columns(3)
    cols[0].metric('采集组合',len(coverage))
    cols[1].metric('全零指标组合',len(findings[findings['kind']=='source_all_zero']))
    cols[2].metric('负数来源字段',len(findings[findings['kind']=='negative_source_field']))
    st.subheader('赛季 × 指标覆盖')
    states = {'success':1,'success_verified_cross_metric':2,'success_recovered_related_response':3}
    coverage['状态'] = coverage['status'].map(states).fillna(0)
    matrix = coverage.pivot(index='event_name',columns='metric_name',values='状态')
    event_order = coverage.drop_duplicates('event_id')['event_name'].tolist()
    matrix = matrix.reindex(event_order)
    fig = go.Figure(go.Heatmap(z=matrix.values,x=matrix.columns.tolist(),y=matrix.index.tolist(),zmin=0,zmax=3,
                               colorscale=[[0,'#e7edf3'],[.333,'#087f73'],[.667,'#4669c8'],[1,'#dd8a29']],
                               showscale=False,hovertemplate='%{y}<br>%{x}<br>状态编码 %{z}<extra></extra>'))
    fig.update_layout(height=640,xaxis_tickangle=-55,yaxis_autorange='reversed')
    chart(fig)
    st.caption('1 · 正常取得　2 · 跨响应核验　3 · 相关响应补齐　0 · 待处理')
    status_filter = st.selectbox('覆盖状态',['全部']+sorted(coverage['status'].unique()),key='quality_status')
    selected = coverage if status_filter=='全部' else coverage[coverage['status']==status_filter]
    st.dataframe(selected[['event_name','metric_name','status','player_count','note']].rename(
        columns={'event_name':'赛事','metric_name':'指标','status':'核验状态','player_count':'选手数','note':'说明'}),hide_index=True,width='stretch')
    st.download_button('下载覆盖矩阵 CSV',coverage.to_csv(index=False).encode('utf-8-sig'),'data_coverage.csv','text/csv',key='quality_csv')
    with st.expander('查看来源异常与处理记录'):
        st.dataframe(findings.rename(columns={'kind':'类型','event_id':'赛事 ID','metric_id':'指标','detail':'记录','resolution':'处理说明'}),hide_index=True,width='stretch')
    st.subheader('官方来源与更新时间')
    sources = frame(data['sources'])
    st.dataframe(sources[['title','url','collected_at','raw_path']].rename(columns={'title':'来源','url':'官方链接','collected_at':'采集时间（UTC）','raw_path':'原始文件'}),
                 hide_index=True,width='stretch',column_config={'官方链接':st.column_config.LinkColumn('官方链接',display_text='赛事中心')})
    with st.expander('指标字典与跨季统计口径'):
        dictionary = frame(load('list_metrics'))
        st.dataframe(dictionary[['name','normalized_unit','aggregation_rule','caveat']].rename(
            columns={'name':'指标','normalized_unit':'单位','aggregation_rule':'聚合规则','caveat':'统计口径'}),hide_index=True,width='stretch')
    st.caption('已收录官方目录中的 17 个正式联赛赛季。2019 年未覆盖，独立出场数和 8 组同名身份仍待核验。')

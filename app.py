"""Run with .venv/Scripts/python -m streamlit run app.py."""
import streamlit as st
from database import DEFAULT_DB

st.set_page_config(page_title='PEL 赛事数据', page_icon='📊', layout='wide')
from access import require_access
require_access()
st.markdown('''<style>
.block-container {max-width:1500px;padding-top:2rem;padding-bottom:3rem;}
h1,h2,h3 {letter-spacing:-.025em;}
[data-testid="stMetric"] {background:white;border:1px solid #dde6ee;border-radius:12px;padding:16px 20px;}
[data-testid="stDataFrame"] {border-radius:10px;}
[data-testid="stSidebar"] {border-right:1px solid #dde6ee;}
</style>''', unsafe_allow_html=True)
if not DEFAULT_DB.exists():
    st.error('数据库尚未准备好，请先运行 import_stats.py。')
    st.stop()
with st.sidebar:
    st.title('PEL 赛事数据')
    st.caption('选手历史 · 赛季表现 · 数据对比')
navigation = st.navigation([
    st.Page('views/overview.py', title='数据总览', icon=':material/dashboard:', default=True),
    st.Page('views/leaderboard.py', title='赛事排行榜', icon=':material/leaderboard:', url_path='leaderboard'),
    st.Page('views/profile.py', title='选手档案', icon=':material/person:', url_path='profile'),
    st.Page('views/compare.py', title='选手对比', icon=':material/compare_arrows:', url_path='compare'),
    st.Page('views/trends.py', title='跨赛季趋势', icon=':material/show_chart:', url_path='trends'),
    st.Page('views/quality.py', title='数据质量与来源', icon=':material/fact_check:', url_path='quality'),
    st.Page('views/chat.py', title='智能问答', icon=':material/chat:', url_path='chat'),
])
with st.sidebar:
    st.divider()
    st.caption('官方目录覆盖 2020—2026 年')
    st.caption('统计来源：和平精英赛事中心')
navigation.run()

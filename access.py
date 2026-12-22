"""Shared demonstration access gate. Production requires a configured password."""
import hashlib
import hmac
import os

from dotenv import load_dotenv
from database import ROOT


def password_matches(entered, expected):
    return bool(expected) and hmac.compare_digest(hashlib.sha256(entered.encode()).digest(),hashlib.sha256(expected.encode()).digest())


def require_access():
    import streamlit as st
    load_dotenv(ROOT/'.env')
    password = os.getenv('PEL_ACCESS_PASSWORD','')
    production = os.getenv('PEL_DEPLOYMENT','local')=='production'
    if not password and not production:
        return
    if len(password)<12:
        st.error('服务器访问密码尚未配置完成，请联系管理员。')
        st.stop()
    fingerprint = hashlib.sha256(password.encode()).hexdigest()
    if st.session_state.get('pel_access_granted')==fingerprint:
        with st.sidebar:
            if st.button('退出登录'):
                st.session_state.clear()
                st.rerun()
        return

    def check():
        value = st.session_state.pop('pel_access_entry','')
        if password_matches(value,password):
            st.session_state.pel_access_granted = fingerprint
            st.session_state.pop('pel_access_failed',None)
        else:
            st.session_state.pel_access_failed = True

    st.title('PEL 数据平台登录')
    with st.form('pel_access'):
        st.text_input('访问密码',type='password',key='pel_access_entry')
        st.form_submit_button('登录',on_click=check)
    if st.session_state.get('pel_access_granted')==fingerprint:
        st.rerun()
    if st.session_state.get('pel_access_failed'):
        st.error('访问密码不正确。')
    st.stop()

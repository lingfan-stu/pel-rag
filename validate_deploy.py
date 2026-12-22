"""Stage-six deployment checks without cloud access or billed model requests."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from unittest.mock import patch
import zipfile

from database import ROOT
from deploy.data_bundle import verify,restore,allowed
from access import password_matches


def main():
    checks=[]
    bundle=ROOT/'dist/pel-data-stage6.zip'
    manifest=verify(bundle)
    assert not manifest['includes_chat_history']
    assert all(not name.endswith(('.har','.env','.pem')) for name in manifest['files'])
    assert not any(allowed(name) for name in ['../storage/pel.db','/storage/pel.db','storage/../../evil','exports\\..\\.env','C:/storage/pel.db'])
    checks.append('bundle hashes, allowlisted paths and no login capture files')
    from dotenv import dotenv_values
    secrets=[v.encode() for k,v in dotenv_values(ROOT/'.env').items() if v and ('KEY' in k or 'PASSWORD' in k or 'SECRET' in k)]
    with zipfile.ZipFile(bundle) as archive:
        for name in archive.namelist():
            if name.endswith(('.json','.csv','.md')):
                assert not any(secret in archive.read(name) for secret in secrets),name
    checks.append('data archive contains no configured API key or password')
    target=ROOT/'storage'/('stage6_restore_'+uuid.uuid4().hex[:8])
    target.mkdir()
    restore(bundle,target)
    with closing(sqlite3.connect(target/'storage/pel.db')) as conn:
        assert conn.execute('PRAGMA quick_check').fetchone()[0]=='ok'
        assert conn.execute('SELECT count(*) FROM v_player_stats').fetchone()[0]==56910
        assert conn.execute('SELECT count(*) FROM chat_logs').fetchone()[0]==0
    checks.append('portable restore retains 56910 facts and excludes historical chats')
    try:
        restore(bundle,target)
        raise AssertionError('Existing data must not be replaced')
    except FileExistsError:
        checks.append('restore refuses to overwrite existing data')
    candidates=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    for name in candidates:
        if name:
            path=ROOT/name
            if path.is_file():
                assert not any(secret in path.read_bytes() for secret in secrets),name
                destination=target/name
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,destination)
    checks.append('Git code candidates exclude actual credential values')
    result=subprocess.run([sys.executable,str(target/'deploy/preflight.py')],cwd=target,capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)['passed']
    benchmark=subprocess.run([sys.executable,str(target/'deploy/benchmark.py')],cwd=target,capture_output=True,text=True,check=True)
    performance=json.loads(benchmark.stdout.strip().splitlines()[-1])
    checks.append('fresh restored code and portable vectors serve SQL and local semantic retrieval')
    assert password_matches('deployment-test-password','deployment-test-password') and not password_matches('wrong','deployment-test-password')
    from streamlit.testing.v1 import AppTest
    with patch.dict(os.environ,{'PEL_DEPLOYMENT':'production','PEL_ACCESS_PASSWORD':'deployment-test-password'}):
        app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
        assert not app.exception and app.text_input and not app.chat_input
        app.text_input[0].set_value('wrong')
        app.button[0].click().run()
        assert app.error and not app.chat_input
        app.text_input[0].set_value('deployment-test-password')
        app.button[0].click().run()
        assert not app.exception and any(button.label=='退出登录' for button in app.button)
        next(button for button in app.button if button.label=='退出登录').click().run()
        assert app.text_input and not app.exception
    with patch.dict(os.environ,{'PEL_DEPLOYMENT':'production','PEL_ACCESS_PASSWORD':''}):
        app=AppTest.from_file(str(ROOT/'app.py')).run()
        assert app.error and not app.text_input
    checks.append('production login rejects wrong password, accepts correct one, logs out and fails closed without configuration')
    result=dict(passed=True,checks=checks,performance=performance,restore_fixture=target.relative_to(ROOT).as_posix(),ecs_live_tested=False,remote_git_pushed=False)
    destination=ROOT/'exports/stage6/validation.json'
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()

"""Validate deployment without printing credential values."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def inspect(production=False):
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    checks=[]
    def record(name,passed,detail=''):
        checks.append(dict(name=name,passed=bool(passed),detail=detail))
    record('python',sys.version_info>=(3,11),sys.version.split()[0])
    db=ROOT/'storage/pel.db'
    record('database_present',db.is_file())
    if db.is_file():
        with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
            record('sqlite_integrity',conn.execute('PRAGMA quick_check').fetchone()[0]=='ok')
            record('foreign_keys',not conn.execute('PRAGMA foreign_key_check').fetchall())
            count=conn.execute('SELECT count(*) FROM v_player_stats').fetchone()[0]
            record('statistics',count>0,str(count))
    from rag_store import active_manifest,client
    manifest=active_manifest()
    record('vector_collection',client().get_collection(manifest['collection'],embedding_function=None).count()==manifest['chunks'],str(manifest['chunks']))
    record('local_embedding_cache',any((ROOT/'storage/models').rglob('*.onnx')))
    if production:
        record('access_password',len(os.getenv('PEL_ACCESS_PASSWORD',''))>=12)
        record('cookie_secret',len(os.getenv('STREAMLIT_SERVER_COOKIE_SECRET',''))>=32)
        record('production_mode',os.getenv('PEL_DEPLOYMENT')=='production')
    return dict(passed=all(c['passed'] for c in checks),checks=checks,chat_configured=bool(os.getenv('PEL_CHAT_API_KEY') or os.getenv('DASHSCOPE_API_KEY')))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--production',action='store_true')
    args=parser.parse_args()
    try:
        result=inspect(args.production)
    except Exception as error:
        result=dict(passed=False,error=type(error).__name__)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    raise SystemExit(0 if result['passed'] else 1)

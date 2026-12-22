"""Create a local server environment file without printing any secret values."""
import argparse
import json
from pathlib import Path
import secrets
import sys

ROOT=Path(__file__).resolve().parents[1]

if __name__=='__main__':
    from dotenv import dotenv_values
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'.env.server')
    args=parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Server environment already exists; existing passwords are preserved')
    local=dotenv_values(ROOT/'.env')
    values={key:local.get(key) or default for key,default in {
        'PEL_CHAT_API_KEY':'','PEL_CHAT_BASE_URL':'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'PEL_CHAT_MODEL':'qwen4-35b-a3b','PEL_EMBED_MODEL':'BAAI/bge-small-zh-v1.5'}.items()}
    values.update(PEL_DEPLOYMENT='production',PEL_ACCESS_PASSWORD=secrets.token_urlsafe(24),STREAMLIT_SERVER_COOKIE_SECRET=secrets.token_hex(32))
    with args.output.open('x',encoding='utf-8',newline='\n') as handle:
        handle.write(''.join(key+'='+json.dumps(value,ensure_ascii=False)+'\n' for key,value in values.items()))
    try:
        args.output.chmod(0o600)
    except OSError:
        pass
    print(json.dumps(dict(created=args.output.name,chat_configured=bool(values['PEL_CHAT_API_KEY']),secrets_printed=False)))

"""Portable, checksummed data releases and private backups. No .env or HAR files."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda:handle.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def allowed(name):
    p=PurePosixPath(name)
    return (not p.is_absolute() and '..' not in p.parts and '\\' not in name and ':' not in name and
            (name in {'storage/pel.db','index_vectors.json'} or name.startswith(('storage/models/','raw/tasks/','exports/'))))


def create(output,include_history=False):
    from rag_store import active_manifest,client
    output=Path(output).resolve()
    if output.exists():
        raise FileExistsError('Bundle already exists')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pel_bundle_') as temporary:
        stage=Path(temporary)
        db=stage/'pel.db'
        with closing(sqlite3.connect(ROOT/'storage/pel.db')) as src,closing(sqlite3.connect(db)) as dst:
            src.backup(dst)
            if not include_history:
                dst.execute('DELETE FROM chat_logs')
                dst.commit()
                dst.execute('VACUUM')
        manifest=active_manifest()
        values=client().get_collection(manifest['collection'],embedding_function=None).get(include=['documents','metadatas','embeddings'])
        vectors=stage/'index_vectors.json'
        vectors.write_text(json.dumps(dict(manifest=manifest,ids=values['ids'],documents=values['documents'],metadatas=values['metadatas'],embeddings=[v.tolist() for v in values['embeddings']]),ensure_ascii=False),encoding='utf-8')
        if manifest!=active_manifest():
            raise RuntimeError('Index changed while snapshotting')
        files={'storage/pel.db':db,'index_vectors.json':vectors}
        for folder in ['storage/models','raw/tasks']:
            for path in (ROOT/folder).rglob('*'):
                if path.is_file() and '.locks' not in path.parts:
                    if not path.resolve().is_relative_to(ROOT):
                        raise ValueError('External cache link')
                    files[path.relative_to(ROOT).as_posix()]=path
        for path in (ROOT/'exports').glob('*'):
            if path.is_file() and path.suffix in {'.csv','.json'}:
                files[path.relative_to(ROOT).as_posix()]=path
        for pattern in ['stage3/*.csv','stage5/gold_questions.csv']:
            for path in (ROOT/'exports').glob(pattern):
                files[path.relative_to(ROOT).as_posix()]=path
        entries={name:dict(sha256=digest(path),size=path.stat().st_size) for name,path in files.items()}
        info=dict(format=1,includes_chat_history=include_history,files=entries)
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
            for name,path in sorted(files.items()):
                archive.write(path,name)
            archive.writestr('manifest.json',json.dumps(info,ensure_ascii=False,indent=2))
    output.with_suffix(output.suffix+'.sha256').write_text(digest(output)+'  '+output.name+'\n',encoding='ascii')
    return dict(bundle=output.name,bytes=output.stat().st_size,files=len(files),includes_chat_history=include_history)


def verify(bundle):
    bundle=Path(bundle).resolve()
    expected=bundle.with_suffix(bundle.suffix+'.sha256').read_text(encoding='ascii').split()[0]
    if digest(bundle)!=expected:
        raise ValueError('Bundle checksum mismatch')
    with zipfile.ZipFile(bundle) as archive:
        names=archive.namelist()
        info=json.loads(archive.read('manifest.json'))
        if info.get('format')!=1 or len(names)!=len(set(names)) or set(names)!=set(info['files'])|{'manifest.json'}:
            raise ValueError('Invalid bundle manifest')
        for name,item in info['files'].items():
            if not allowed(name):
                raise ValueError('Unsafe member path')
            content=archive.read(name)
            if len(content)!=item['size'] or hashlib.sha256(content).hexdigest()!=item['sha256']:
                raise ValueError('Member checksum mismatch')
    return info


def restore(bundle,target):
    info=verify(bundle)
    target=Path(target).resolve()
    if (target/'storage/pel.db').exists() or ((target/'chroma_db').exists() and any((target/'chroma_db').iterdir())):
        raise FileExistsError('Restore to a fresh target; existing database/index will not be overwritten')
    for name in info['files']:
        if (target/name).exists():
            raise FileExistsError('Existing deployment data')
    target.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pel_restore_',dir=target) as temporary:
        stage=Path(temporary)
        with zipfile.ZipFile(bundle) as archive:
            for name in info['files']:
                path=stage/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(archive.read(name))
        with closing(sqlite3.connect(stage/'storage/pel.db')) as conn:
            if conn.execute('PRAGMA quick_check').fetchone()[0]!='ok' or conn.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Invalid restored database')
        vectors=json.loads((stage/'index_vectors.json').read_text(encoding='utf-8'))
        manifest=vectors['manifest']
        subprocess.run([sys.executable,str(Path(__file__).resolve()),'_vectors',str(stage/'index_vectors.json'),'--target',str(stage/'chroma_db')],check=True,capture_output=True)
        for name in info['files']:
            if name=='index_vectors.json':
                continue
            destination=target/name
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(stage/name,destination)
        shutil.copytree(stage/'chroma_db',target/'chroma_db',dirs_exist_ok=True)
    return dict(restored=True,files=len(info['files']),chunks=manifest['chunks'],includes_chat_history=info['includes_chat_history'])


def rebuild_vectors(path,target):
    import chromadb
    vectors=json.loads(Path(path).read_text(encoding='utf-8'))
    manifest=vectors['manifest']
    client=chromadb.PersistentClient(path=str(target))
    collection=client.create_collection(manifest['collection'],embedding_function=None,metadata={'hnsw:space':'cosine'})
    if vectors['ids']:
        collection.add(ids=vectors['ids'],documents=vectors['documents'],metadatas=vectors['metadatas'],embeddings=vectors['embeddings'])
    if collection.count()!=manifest['chunks']:
        raise ValueError('Vector count mismatch')
    (target/'active.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(rebuilt=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--env-file',type=Path)
    sub=parser.add_subparsers(dest='command',required=True)
    pack=sub.add_parser('create')
    pack.add_argument('bundle',type=Path)
    pack.add_argument('--include-chat-history',action='store_true',help='Private backup only')
    check=sub.add_parser('verify')
    check.add_argument('bundle',type=Path)
    unpack=sub.add_parser('restore')
    unpack.add_argument('bundle',type=Path)
    unpack.add_argument('--target',type=Path,default=ROOT)
    internal=sub.add_parser('_vectors')
    internal.add_argument('bundle',type=Path)
    internal.add_argument('--target',type=Path,required=True)
    args=parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv
        load_dotenv(args.env_file,override=True)
    if args.command=='create':
        result=create(args.bundle,args.include_chat_history)
    elif args.command=='verify':
        info=verify(args.bundle)
        result=dict(verified=True,files=len(info['files']))
    elif args.command=='restore':
        result=restore(args.bundle,args.target)
    else:
        result=rebuild_vectors(args.bundle,args.target)
    print(json.dumps(result,ensure_ascii=True,indent=2))

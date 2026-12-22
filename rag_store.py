"""Local Chinese embeddings, versioned Chroma collections and evidence retrieval."""
import hashlib
import json
import os
import re
import uuid
from functools import lru_cache

import chromadb
import yaml
from dotenv import load_dotenv
from fastembed import TextEmbedding

from database import ROOT

load_dotenv(ROOT/'.env')
INDEX_ROOT = ROOT/'chroma_db'
MANIFEST = INDEX_ROOT/'active.json'
MODEL = os.getenv('PEL_EMBED_MODEL','BAAI/bge-small-zh-v1.5')


@lru_cache(maxsize=1)
def embedder(allow_download=False):
    return TextEmbedding(model_name=MODEL, cache_dir=str(ROOT/'storage/models'), threads=2,
                         local_files_only=not allow_download)


@lru_cache(maxsize=1)
def client():
    INDEX_ROOT.mkdir(exist_ok=True)
    return chromadb.PersistentClient(path=str(INDEX_ROOT))


def active_manifest():
    if not MANIFEST.exists():
        raise RuntimeError('资料索引尚未建立，请运行 ingest.py。')
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    if manifest['model'] != MODEL:
        raise RuntimeError('当前向量模型与索引不一致，请重新运行 ingest.py。')
    return manifest


def document_chunks(path):
    text = path.read_text(encoding='utf-8')
    _,header,body = text.split('---',2)
    meta = yaml.safe_load(header)
    if meta.get('review_status') not in {'source_checked','approved'}:
        return []
    title = meta['title']
    facts = body.split('## 已核对事实',1)[1].split('## 出处定位',1)[0].strip()
    scope = body.split('## 适用范围',1)[1].strip() if '## 适用范围' in body else ''
    locator = body.split('## 出处定位',1)[1].split('\n\n',2)[1].strip()
    metadata = dict(doc_id=meta['doc_id'],title=title,stage=meta['stage'],
                    source_url=meta.get('source_url') or '',source_path=meta.get('source_path') or '',
                    published_at=meta.get('published_at') or '',locator=locator,
                    source_kind=meta['source_kind'],review_status=meta['review_status'])
    for event in meta['event_ids']:
        metadata['event_'+event] = True
    for player in meta['player_ids']:
        metadata['player_'+player] = True
    for kind in meta['doc_types']:
        metadata['kind_'+kind] = True
    metadata['common'] = not meta['event_ids']
    metadata['league'] = '歼灭' not in meta['stage']
    metadata['stage_final'] = '总决赛' in meta['stage'] or meta['stage'] in {'赛季','年度规则','年度规划'}
    # Preserve whole short clauses, keep long clauses below the model's token window.
    pieces = []
    current = ''
    for paragraph in facts.split('\n\n'):
        for start in range(0,len(paragraph),340):
            part = paragraph[start:start+400]
            if current and len(current)+len(part)>400:
                pieces.append(current)
                current = ''
            current += ('\n' if current else '')+part
    if current:
        pieces.append(current)
    chunks = []
    for number,piece in enumerate(pieces):
        content = f'{title}\n{piece}'
        if scope:
            content += '\n适用范围说明：'+scope
        digest = hashlib.sha256((content+json.dumps(metadata,sort_keys=True,ensure_ascii=False)).encode()).hexdigest()
        chunks.append(dict(id=f'{meta["doc_id"]}_{number}_{digest[:16]}',text=content,metadata=metadata))
    return chunks


def build_index(data_dir=None, allow_download=False):
    data_dir = data_dir or ROOT/'data'
    if not data_dir.is_dir():
        raise ValueError('资料目录不存在，保留原索引。')
    chunks = [chunk for path in sorted(data_dir.glob('*.md')) for chunk in document_chunks(path)]
    signature = hashlib.sha256(json.dumps([MODEL,[c['id'] for c in chunks]]).encode()).hexdigest()
    old = json.loads(MANIFEST.read_text(encoding='utf-8')) if MANIFEST.exists() else None
    if old and old['signature']==signature:
        return {**old,'new_embeddings':0,'status':'unchanged'}
    reused = {}
    if old and old['model']==MODEL and old['chunks']:
        previous = client().get_collection(old['collection'],embedding_function=None).get(include=['embeddings'])
        reused = dict(zip(previous['ids'],previous['embeddings']))
    pending = [chunk for chunk in chunks if chunk['id'] not in reused]
    vectors = list(embedder(allow_download).embed([chunk['text'] for chunk in pending])) if pending else []
    embeddings = {**reused,**dict(zip([c['id'] for c in pending],vectors))}
    collection_name = 'pel_'+uuid.uuid4().hex
    collection = client().create_collection(collection_name,embedding_function=None,metadata={'hnsw:space':'cosine'})
    if chunks:
        collection.add(ids=[c['id'] for c in chunks],documents=[c['text'] for c in chunks],
                       metadatas=[c['metadata'] for c in chunks],embeddings=[embeddings[c['id']].tolist() for c in chunks])
    if collection.count()!=len(chunks):
        raise RuntimeError('新索引条数核验失败，保留原活动索引。')
    manifest = dict(collection=collection_name,model=MODEL,signature=signature,chunks=len(chunks),
                    documents=len({c['metadata']['doc_id'] for c in chunks}),dimension=len(embeddings[chunks[0]['id']]) if chunks else 0)
    temporary = MANIFEST.with_name(uuid.uuid4().hex+'.json')
    temporary.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(temporary,MANIFEST)
    return {**manifest,'new_embeddings':len(pending),'status':'published'}


def retrieve(question,events=(),players=(),kinds=(),limit=5):
    manifest = active_manifest()
    collection = client().get_collection(manifest['collection'],embedding_function=None)
    if not collection.count():
        return []
    conditions = []
    conditions.append({'league':'歼灭' not in question})
    if '总决赛' in question and any(word in question for word in ['赛点','规则','赛制']):
        conditions.append({'stage_final':True})
    for prefix,values in [('event_',events),('player_',players),('kind_',kinds)]:
        if values:
            filters = [{prefix+value:True} for value in values]
            conditions.append(filters[0] if len(filters)==1 else {'$or':filters})
    where = conditions[0] if len(conditions)==1 else {'$and':conditions} if conditions else None
    vector = next(embedder().query_embed(question)).tolist()
    result = collection.query(query_embeddings=[vector],where=where,n_results=min(limit,collection.count()),
                              include=['documents','metadatas','distances'])
    evidence = []
    for chunk_id,text,metadata,distance in zip(result['ids'][0],result['documents'][0],result['metadatas'][0],result['distances'][0]):
        if distance<=0.55:
            evidence.append(dict(chunk_id=chunk_id,text=text,distance=float(distance),**metadata))
    return evidence

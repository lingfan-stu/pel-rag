"""Create or incrementally update the active, locally persisted text index."""
import json
import argparse
from rag_store import build_index

if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--download-model',action='store_true')
    args = parser.parse_args()
    print(json.dumps(build_index(allow_download=args.download_model),ensure_ascii=True,indent=2))

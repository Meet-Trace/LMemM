#!/usr/bin/env python3
"""Demonstrate the owner-only assistant packet on disposable synthetic memory.

No app/window reads, model calls, service socket, personal data or installed-app
state. Prints a packet, not a generated answer. Temporary data is removed on exit.
"""
from pathlib import Path
import json
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
import config
from semantic_memory.service import MemoryService


def main():
    with tempfile.TemporaryDirectory(prefix='trace-assistant-demo-') as tmp:
        with config.use_paths(tmp):
            service=MemoryService(Path(tmp)/'project-memory',focus_provider=lambda:None)
            try:
                def owner(method,**params):
                    return service.serve_request(service.owner_capability,method,params)
                project=owner('enroll',ui_project_id='synthetic-demo')
                owner('save_excerpt',project_id=project['project_id'],payload={
                    'request_id':'sqlite-choice','kind':'pasted_excerpt',
                    'text':'We chose SQLite because the project data stays on this Mac.',
                    'title':'Synthetic database decision'})
                packet=owner('get_assistant_context',question='Why did we choose SQLite?',
                    current_text='SQLite storage migration')
                for hit in packet['evidence']:
                    source=owner('resolve_citation',project_id=hit['project_id'],citation_id=hit['citation_id'])
                    assert hit['text'] in source['text'],'Citation did not resolve'
                assert packet['status']=='ready' and packet['evidence'],'Expected synthetic recall'
                print(json.dumps(packet,ensure_ascii=False,indent=2))
            finally:
                service.close()


if __name__=='__main__':main()

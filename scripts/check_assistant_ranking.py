#!/usr/bin/env python3
"""Check synthetic assistant ranking via the real owner service, without an app/model.

Development fixtures, not held-out or real-world accuracy evidence. No personal
data, browser reads, service socket, model installation or answer generation.
"""
from pathlib import Path
import json
import sys
import tempfile
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'src')]


def main():
    import config
    from semantic_memory.service import MemoryService
    with tempfile.TemporaryDirectory(prefix='trace-ranking-check-') as tmp,config.use_paths(tmp):
        service=MemoryService(Path(tmp)/'project-memory',focus_provider=lambda:None)
        try:
            def owner(method,**params):return service.serve_request(service.owner_capability,method,params)
            fixtures=[
                ('storage','Storage decision','SQLite keeps project data on this Mac.'),
                ('backups','Backup decision','For SQLite backups we export a local snapshot every Friday.'),
                ('release','Kestrel release','Kestrel release documentation and changelog.'),
                ('rollback','Rollback plan','Kestrel rollback restores the last release snapshot.'),
                ('finance','Orchid invoice approval','Orchid invoice approval requires a finance review.')]
            for key,title,text in fixtures:
                binding=owner('enroll',ui_project_id=key)
                owner('save_excerpt',project_id=binding['project_id'],payload={
                    'request_id':key,'kind':'pasted_excerpt','title':title,'text':text})
            cases=[('backup-specific','SQLite backups',None,'Backup decision'),
                   ('context-driven','Help me with this','SQLite backups','Backup decision'),
                   ('rollback-specific','Kestrel rollback',None,'Rollback plan'),
                   ('named-title','Orchid invoice approval',None,'Orchid invoice approval'),
                   ('no-match','quasarunicorn987654',None,None)]
            report=[]
            for label,question,context,expected in cases:
                packet=owner('get_assistant_context',question=question,current_text=context,limit=1)
                title=packet['evidence'][0]['title'] if packet['evidence'] else None
                if title!=expected:raise AssertionError(label+': unexpected first source '+repr(title))
                for e in packet['evidence']:
                    detail=owner('resolve_citation',project_id=e['project_id'],citation_id=e['citation_id'])
                    if e['text'] not in detail['text']:raise AssertionError('Citation mismatch')
                report.append(dict(case=label,status='pass',first_source=title,
                    ranking=packet['coverage']['ranking'],candidates=packet['coverage']['candidates_considered']))
            print(json.dumps(dict(kind='synthetic-development-fixtures',real_world_quality_evaluated=False,
                                 model_used=False,checks=report),indent=2))
        finally:service.close()

if __name__=='__main__':main()

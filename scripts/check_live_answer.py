#!/usr/bin/env python3
"""Explicit external-model smoke test using invented evidence only."""
import argparse,json,sys,tempfile,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'src')]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true')
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if not args.live:parser.error('--live is required: this sends invented context to OpenAI through Codex')
    import config
    from semantic_memory.service import MemoryService
    with tempfile.TemporaryDirectory(prefix='trace-live-synthetic-') as tmp,config.use_paths(tmp):
        service=MemoryService(Path(tmp)/'project-memory',focus_provider=lambda:None)
        try:
            def owner(method,**params):return service.serve_request(service.owner_capability,method,params)
            pid=owner('enroll',ui_project_id='Synthetic decision')['project_id']
            owner('save_excerpt',project_id=pid,payload={'request_id':'synthetic-decision',
                'kind':'pasted_excerpt','title':'Synthetic storage decision',
                'text':'We chose SQLite because the project data stays on this Mac. Backups run every Friday.'})
            owner('set_answer_provider',provider_id='codex-chatgpt')
            prepared=owner('prepare_assistant_answer',question='Why did we choose SQLite?')
            op='synthetic-live-service'
            result=owner('start_assistant_answer',preparation_id=prepared['preparation_id'],
                request_id=prepared['request_id'],provider_id='codex-chatgpt',operation_id=op,approved=True)
            deadline=time.monotonic()+140
            while result['status']=='generating' and time.monotonic()<deadline:
                time.sleep(.1);result=owner('get_assistant_answer',operation_id=op)
            if result['status']!='ready':raise RuntimeError('Synthetic model call failed: '+result['status'])
            text='Synthetic reviewed answer: '+ '\n'.join(b['text'] for b in result['blocks'])
            saved=owner('save_assistant_answer_excerpt',operation_id=op,project_id=pid,
                payload=dict(request_id='synthetic-reviewed-answer',kind='pasted_excerpt',text=text))
            packet=owner('get_assistant_context',question='Synthetic reviewed answer SQLite')
            if not any(text in e['text'] for e in packet['evidence']):raise RuntimeError('Saved answer was not retrieved')
            doc=dict(status='pass',data='invented-only',provider='codex-chatgpt',
                path='owner service prepare/start/poll/save/retrieve',result=result,saved=saved,
                saved_answer_retrieved=True)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(doc,indent=2));print(json.dumps(doc,indent=2))
        finally:service.close()

if __name__=='__main__':main()

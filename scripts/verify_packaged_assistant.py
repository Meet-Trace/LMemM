#!/usr/bin/env python3
"""Synthetic packaged assistant qualification; no capture or external model call.

Run through the candidate's --lmemm-worker assistant-check entry. Real Codex
discovery/sign-in is checked; generation uses a labelled injected test provider.
This is backend/IPC qualification, not physical native acceptance.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True,help='New nonexistent synthetic directory')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from scripts.run_retrieval_acceptance import create_test_directory
    from semantic_memory.runtime_environment import standalone_resources
    from semantic_memory.codex_answer_provider import CodexAnswerProvider
    from semantic_memory.service import MemoryService
    from semantic_memory.ipc import PrivateServer,request
    import config
    data=create_test_directory(args.data)
    report=dict(synthetic_only=True,capture=False,live_external_inference=False,
        physical_native_acceptance=False,test_provider_injected=True)
    checks=[];service=server=None

    class FixtureProvider:
        id='codex-chatgpt';location='external'
        def __init__(self):self.calls=0;self.started=threading.Event();self.release=threading.Event();self.release.set()
        def generate(self,prepared,cancelled):
            self.calls+=1;self.started.set()
            while not self.release.is_set() and not cancelled.wait(.01):pass
            return dict(schema_version=1,blocks=[dict(kind='supported',
                text='The synthetic fixture says SQLite keeps this example local.',citations=['S1'])])

    fake=FixtureProvider()
    with config.use_paths(data):
        try:
            resources=standalone_resources()
            assert resources is not None,'Run this check through the copied standalone candidate'
            report['resources']=str(resources)
            report['python_executable']=sys.executable
            os.environ['PATH']='/usr/bin:/bin:/usr/sbin:/sbin'
            # Probes version and ChatGPT auth only; generate() is never called.
            provider=CodexAnswerProvider()
            report['clean_path_codex']=provider.binary
            report['codex_version']=subprocess.run([provider.binary,'--version'],capture_output=True,text=True,timeout=4).stdout.strip()
            checks.append('clean-PATH supported CLI and ChatGPT sign-in')

            def start():
                nonlocal service,server
                service=MemoryService(data/'project-memory',focus_provider=lambda:None,answer_provider_factory=lambda:fake)
                server=PrivateServer(service)
            def stop():
                nonlocal service,server
                if server:server.close();server=None
                if service:service.close();service=None
            def call(method,**params):
                return request(data/'project-memory/service.json',service.owner_capability,method,params,'packaged-qualification')
            def rejected(method,**params):
                try:call(method,**params)
                except ValueError:return
                raise AssertionError('Expected rejection: '+method)
            def wait(operation):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    result=call('get_assistant_answer',operation_id=operation)
                    if result['status']!='generating':return result
                    time.sleep(.02)
                raise AssertionError('Assistant job did not complete')
            def send(prepared,operation,approved=True):
                return dict(preparation_id=prepared['preparation_id'],request_id=prepared['request_id'],
                    provider_id='codex-chatgpt',operation_id=operation,approved=approved)

            start()
            project=call('enroll',ui_project_id='packaged-synthetic')['project_id']
            saved=call('save_excerpt',project_id=project,payload=dict(request_id='fixture',
                kind='pasted_excerpt',title='Synthetic packaged evidence',
                text='SQLite keeps this synthetic project local.'))
            packet=call('get_assistant_context',question='Why SQLite?')
            assert packet['evidence'] and 'SQLite' in packet['evidence'][0]['text']
            assert call('answer_provider_status')['configured'] is False
            prepared=call('prepare_assistant_answer',question='Why SQLite?')
            assert prepared['provider_state']=='unconfigured' and fake.calls==0
            call('set_answer_provider',provider_id='codex-chatgpt')
            assert fake.calls==0
            prepared=call('prepare_assistant_answer',question='Why SQLite?')
            assert prepared['context']['evidence'][0]['text']==packet['evidence'][0]['text']
            assert prepared['provider']['location']=='external'
            rejected('start_assistant_answer',**send(prepared,'unapproved',False))
            tampered=send(prepared,'tampered');tampered['request_id']='answer-'+'0'*64
            rejected('start_assistant_answer',**tampered)
            assert fake.calls==0
            checks.append('retrieve, exact preview, connect sends nothing, reject missing/tampered approval')

            cancelled=call('prepare_assistant_answer',question='Why SQLite?')
            call('cancel_assistant_answer',preparation_id=cancelled['preparation_id'])
            rejected('start_assistant_answer',**send(cancelled,'cancel-before'))
            assert fake.calls==0
            fake.release.clear();fake.started.clear()
            running=call('prepare_assistant_answer',question='Why SQLite?')
            call('start_assistant_answer',**send(running,'cancel-running'))
            assert fake.started.wait(2)
            call('cancel_assistant_answer',preparation_id=running['preparation_id'],operation_id='cancel-running')
            assert wait('cancel-running')['status']=='cancelled'
            fake.release.set()
            # A cancelled worker must actually finish before accepting another job.
            service.answers.jobs['cancel-running'].thread.join(2)
            checks.append('cancel before start and during generation')

            fresh=call('prepare_assistant_answer',question='Why SQLite?')
            call('start_assistant_answer',**send(fresh,'roundtrip'))
            answer=wait('roundtrip');assert answer['status']=='ready' and answer['blocks'][0]['citations']==['S1']
            ref=answer['references'][0]
            detail=call('resolve_citation',project_id=ref['project_id'],citation_id=ref['citation_id'])
            assert detail['text']==packet['evidence'][0]['text']
            call('save_assistant_answer_excerpt',operation_id='roundtrip',project_id=project,
                payload=dict(request_id='reviewed',kind='pasted_excerpt',title='Reviewed synthetic draft',
                    text='Packaged cedarproof: reviewed synthetic draft, explicitly saved.'))
            assert call('get_assistant_context',question='cedarproof')['status']=='ready'
            call('delete_saved_source',source_id=saved['source_id'])
            assert wait('roundtrip')['status']=='stale'
            checks.append('cited answer, source inspect, reviewed save/retrieve, deletion revokes completed answer')
            stop();start()
            assert call('get_assistant_context',question='cedarproof')['status']=='ready'
            checks.append('owned service restart preserves reviewed saved text')
            stop();report['owned_service_shutdown']=True;report['passed']=True
        except Exception as error:
            report['passed']=False;report['error']=str(error)
            raise
        finally:
            fake.release.set()
            if server:server.close()
            if service:service.close()
            report['checks']=checks
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report,indent=2))


if __name__=='__main__':main()

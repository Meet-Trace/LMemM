#!/usr/bin/env python3
"""Synthetic real-IPC controller flow: retrieve → preview → save → retrieve.

No GUI, capture, personal evidence, provider, model install or external network.
"""
import json,sys,tempfile,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'src')]


def main():
    import config
    from semantic_memory.service import MemoryService
    from memory_client import MemoryClient
    from assistant_controller import AssistantController
    with tempfile.TemporaryDirectory(prefix='trace-assistant-roundtrip-') as tmp,config.use_paths(tmp):
        directory=Path(tmp)/'project-memory'
        service=MemoryService(directory,focus_provider=lambda:None)
        try:
            pid=service.serve_request(service.owner_capability,'enroll',{'ui_project_id':'Synthetic notes'})['project_id']
            service.serve_request(service.owner_capability,'save_excerpt',{'project_id':pid,'payload':{
                'request_id':'seed','kind':'pasted_excerpt','text':'SQLite backups are local every Friday.'}})
        finally:service.close()
        client=MemoryClient(directory,headless=True);controller=AssistantController(lambda:client)
        def wait(phase):
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                controller.poll(client.poll())
                if controller.phase==phase:return
                if controller.phase in {'error','stale','save_error'}:raise AssertionError('Unexpected state '+controller.phase)
                time.sleep(.01)
            raise AssertionError('Timed out waiting for '+phase)
        try:
            controller.open();controller.submit('SQLite backups');wait('ready')
            controller.prepare_answer();wait('answer_preview')
            assert controller.preparation['provider_state']=='unconfigured'
            assert controller.preparation['context']['evidence'][0]['text']=='SQLite backups are local every Friday.'
            controller.open_save();wait('save_editing')
            text='Nectar decision: review retrieval sources before choosing an answer backend.'
            assert controller.save_excerpt(pid,text);wait('saved')
            controller.submit('Nectar');wait('ready')
            assert controller.packet['evidence'][0]['text']==text
            print(json.dumps(dict(status='pass',transport='real-local-IPC',
                checks=['retrieve','fresh-preview','explicit-save','retrieve-saved-excerpt'],
                provider='unconfigured',capture=False),indent=2))
        finally:
            controller.close();client.stop()
            if client.process:client.process.wait(timeout=6)

if __name__=='__main__':main()

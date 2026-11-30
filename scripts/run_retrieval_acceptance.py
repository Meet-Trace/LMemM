#!/usr/bin/env python3
"""Interactive native acceptance with real IPC and synthetic disposable memory only.

No Tracker.run(), capture subscriptions, input monitor, model or provider startup.
The optional response hold makes UI cancellation observable without a fake result.
"""
import argparse, json, os, signal, sys, time
from pathlib import Path

def create_test_directory(path):
    """Never open an existing memory tree or follow a final-component symlink."""
    path=Path(path)
    path.mkdir(parents=True,mode=0o700,exist_ok=False)
    return path.resolve(strict=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True);p.add_argument('--data',type=Path,required=True,help='New test directory; must not exist')
    p.add_argument('--response-hold',type=float,default=0)
    args=p.parse_args()
    try:args.data=create_test_directory(args.data)
    except OSError:p.error('--data must name a new private test directory, not existing app data')
    sys.path[:0]=[str(args.repo),str(args.repo/'src')]
    import config
    from semantic_memory.service import MemoryService
    from memory_client import MemoryClient
    import dictation,macos,tracker
    from AppKit import NSAppearance
    report=args.data/'acceptance-state.json'
    with config.use_paths(args.data):
        service=MemoryService(Path(config.paths().semantic_dir),focus_provider=lambda:None)
        fixtures=[]
        try:
            def owner(method,**params):return service.serve_request(service.owner_capability,method,params)
            for ui,title,text in [
                ('acceptance-storage','Storage decision · synthetic',
                 'We chose SQLite because project data stays on this Mac. Next we will test retrieval and sources before choosing an answer provider.'),
                ('acceptance-backups','Backup decision · synthetic',
                 'For SQLite backups, we decided to export a local snapshot every Friday. This is a synthetic test decision.')]:
                binding=owner('enroll',ui_project_id=ui)
                saved=owner('save_excerpt',project_id=binding['project_id'],payload={
                    'request_id':ui,'kind':'pasted_excerpt','title':title,'text':text})
                fixtures.append(dict(binding=binding,saved=saved))
            from datetime import datetime,timezone
            from semantic_memory.contracts import SourceEnvelope,TextSpan
            from semantic_memory.chunks import index_source
            root=args.data/'synthetic-workspace';root.mkdir(exist_ok=True)
            original=root/'redwood-acceptance.txt'
            text='Redwood acceptance plan: inspect this synthetic original file from the Trace source panel.'
            original.write_text(text)
            binding=owner('enroll',ui_project_id='acceptance-original',root=str(root.resolve()))
            result=service.store.ingest(SourceEnvelope('acceptance-original-file',
                datetime.now(timezone.utc).isoformat(),'acceptance','com.microsoft.VSCode',
                str(original.resolve()),str(root.resolve()),True,'observed_screen_text',
                (TextSpan('visible',text),),service.policy.revision),service.policy)
            index_source(service.store,result.source_id)
            fixtures.append(dict(binding=binding,saved=dict(source_id=result.source_id),original=str(original.resolve())))
            # Invented producer-shaped data exercises the bridge without capture.
            from moments import Moment
            from moment_store import MomentStore
            from semantic_memory.live_bridge import write_private_json
            from semantic_memory.assistant_memory_bridge import digest as moment_digest
            started=time.time()-5;visit='acceptance'+str(int(started))+'-1'
            moment=Moment(visit+'.0',visit,0,started,started+65,'redwood-synthetic',
                app='Visual Studio Code',bundle_id='com.microsoft.VSCode',kind='code_file',
                target=str(original.resolve()),ref='Visual Studio Code|code_file|'+str(original.resolve()),
                n_frames=5,digest={'terms':['redwood','acceptance'],'identifiers':['redwood-acceptance.txt'],
                    'lines':[text],'text_hash':'synthetic'})
            MomentStore(directory=str(Path(config.paths().memory_dir)/'moments')).append(moment)
            write_private_json(Path(config.paths().semantic_dir)/'assistant-moment-goals.json',
                {'moments':[{'id':moment.id,'record_digest':moment_digest(moment.to_dict())}], 'models':{'synthetic (purpose)':{
                    'groups':[[0]],'goals':[{'moment_id':moment.id,
                        'goal':'Verify Redwood source inspection before saving the reviewed draft'}]}}})
        finally:service.close()

        app=dictation.start_app()
        app.setAppearance_(NSAppearance.appearanceNamed_('NSAppearanceNameDarkAqua'))
        t=tracker.Tracker(show_widget=False,trail=False)
        actual=MemoryClient(config.paths().semantic_dir,headless=True)
        class Client:
            def __init__(self):self.held=[]
            def request(self,*a):return actual.request(*a)
            def retry(self):return actual.retry()
            def poll(self):
                now=time.monotonic();ready=[]
                for event in actual.poll():
                    if event.get('method')=='get_assistant_context' and args.response_hold:
                        self.held.append((now+args.response_hold,event))
                    else:ready.append(event)
                ready.extend(e for deadline,e in self.held if deadline<=now)
                self.held=[(deadline,e) for deadline,e in self.held if deadline>now]
                return ready
        t.memory_client=Client()
        t.nsapp=app;note_presses=0;stop=False
        def note():
            nonlocal note_presses
            note_presses+=1
        def halt(*_):
            nonlocal stop
            stop=True
        signal.signal(signal.SIGTERM,halt);signal.signal(signal.SIGINT,halt)
        assistant_hotkey=dictation.register_assistant_hotkey(lambda:setattr(t,'assistant_requested',True))
        note_hotkey=dictation.register_hotkey(note)
        t.open_assistant();t.assistant_panel.window.setTitle_('Ask Trace — isolated acceptance test')
        print('READY: synthetic native acceptance; capture OFF; headless real memory IPC; provider initially unconfigured',flush=True)
        last=None;deadline=time.monotonic()+1800
        try:
            while not stop and time.monotonic()<deadline:
                macos.next_event(app,.05)
                if t.assistant_requested:
                    t.assistant_requested=False;t.open_assistant()
                t.poll_memory()
                view=t.assistant_controller.view()
                state=dict(phase=view['phase'],message=view['message'],visible=view['visible'],
                    question=view['question'],source=view['source'],packet=view['packet'],
                    assistant_hotkey=assistant_hotkey,note_hotkey=note_hotkey,note_presses=note_presses,
                    window_visible=bool(t.assistant_panel.window.isVisible()),fixtures=fixtures,
                    capture_enabled=False,provider=view.get('provider'),answer=view.get('answer'),preparation=view.get('preparation'),response_hold=args.response_hold,pid=os.getpid())
                serialized=json.dumps(state,indent=2)
                if serialized!=last:report.write_text(serialized);last=serialized
        finally:
            t.assistant_panel.close();dictation.release_assistant_hotkey();dictation.release_hotkey();actual.stop()
            print('STOPPED: panel closed; test service stopped; test data retained for audit.',flush=True)

if __name__=='__main__':main()

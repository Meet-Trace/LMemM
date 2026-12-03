#!/usr/bin/env python3
"""Render the owned synthetic assistant view, without reading the screen or memory."""
import argparse
from pathlib import Path
import sys
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'src')]
from AppKit import NSApplication,NSAppearance,NSBitmapImageFileTypePNG
from assistant_controller import AssistantController, MESSAGES
from assistant_panel import AssistantPanel

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    app=NSApplication.sharedApplication();app.setActivationPolicy_(1)
    controller=AssistantController(lambda:None)
    panel=AssistantPanel(controller)
    entry=dict(project_id='synthetic',citation_id='synthetic-source',title='Storage decision',
        text='We decided to keep SQLite on this Mac. The retrieval panel should show the exact saved source before we choose an answer provider.',
        origin_type='user_note',at='2026-11-15T10:00:00Z',truncated=False)
    for appearance in ('Aqua','DarkAqua'):
        app.setAppearance_(NSAppearance.appearanceNamed_('NSAppearanceName'+appearance))
        panel.window.setAppearance_(app.appearance())
        for state in ('idle','searching','ready','no_history','error','source','answer_preview','save_editing','save_error','saving','saved','answer_preview_connected','generating','answer','answer_error'):
            controller.open();controller.phase='answer_preview' if state=='answer_preview_connected' else state;controller.message='Review this context before sending it to OpenAI through Codex.' if state=='answer_preview_connected' else MESSAGES[controller.phase]
            controller.question='What did we decide about storage?' if state!='idle' else ''
            panel.question.setStringValue_(controller.question)
            controller.packet=dict(schema_version=1,status='ready',policy_revision=1,evidence=[entry]) if state in ('ready','source','answer_preview','answer_preview_connected','generating','answer','answer_error') else None
            controller.source=entry if state=='source' else None
            controller.preparation=None;controller.save_form=None;controller.answer=None
            if state in ('answer_preview','answer_preview_connected','generating','answer'):
                context=dict(controller.packet,question=controller.question,current_context=None)
                controller.preparation=dict(context=context,provider_state='unconfigured' if state=='answer_preview' else 'ready')
                if state!='answer_preview':
                    controller.preparation.update(provider=dict(id='codex-chatgpt',configured=True,available=True,location='external'),
                        references=[dict(label='S1',project_id='synthetic',citation_id='synthetic-source')],preparation_id='synthetic')
            if state=='answer':
                controller.answer=dict(blocks=[dict(kind='supported',text='SQLite was chosen to keep project data on this Mac.',citations=['S1']),
                    dict(kind='suggestion',text='Try the retrieval flow with a known decision before choosing additional integrations.',citations=[])],
                    references=controller.preparation['references'])
            if state in ('save_editing','save_error','saving'):
                controller.save_form=dict(bindings=[dict(project_id='synthetic',ui_project_id='Launch plan')],
                    project_id='synthetic',text='We chose SQLite so the project data stays on this Mac.')
            controller.version+=1;panel.refresh(force=True)
            panel.window.displayIfNeeded();panel.root.layoutSubtreeIfNeeded();panel.root.displayIfNeeded()
            rect=panel.root.bounds()
            rep=panel.root.bitmapImageRepForCachingDisplayInRect_(rect)
            panel.root.cacheDisplayInRect_toBitmapImageRep_(rect,rep)
            path=args.output/(appearance.lower()+'-'+state+'.png')
            if not rep.representationUsingType_properties_(NSBitmapImageFileTypePNG,{}).writeToFile_atomically_(str(path),True):
                raise RuntimeError('Could not write '+str(path))
            print(path.name,flush=True)
    panel.close()
    print('30 owned synthetic views rendered; no capture, personal data, live service or provider.')

if __name__=='__main__':main()

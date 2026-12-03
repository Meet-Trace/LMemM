"""Native explicit-input retrieval and approved cited-answer panel."""
from datetime import datetime
from pathlib import Path
import objc
from Foundation import NSObject
from AppKit import (NSPanel, NSView, NSApplication, NSColor, NSMakeRect, NSMakeSize,
    NSTextField, NSTextView, NSScrollView, NSButton, NSBezierPath,
    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSBackingStoreBuffered,
    NSFloatingWindowLevel, NSPasteboard, NSWorkspace, NSMenu, NSMenuItem, NSPopUpButton)
import setup_kit as kit
from semantic_memory.assistant_memory_bridge import describe as describe_chain


class _AssistantRoot(NSView):
    def isFlipped(self):return True
    def drawRect_(self,rect):
        NSColor.windowBackgroundColor().setFill()
        NSBezierPath.fillRect_(self.bounds())


class _AssistantCard(NSView):
    def isFlipped(self):return True
    def drawRect_(self,rect):
        kit.card_background().setFill()
        path=NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(),12,12);path.fill()


class _AssistantWindow(NSPanel):
    def canBecomeKeyWindow(self):return True
    def canBecomeMainWindow(self):return False
    def cancelOperation_(self,sender):self.performClose_(sender)


class _AssistantActions(NSObject):
    def initWithOwner_(self,owner):
        self=objc.super(_AssistantActions,self).init();self.owner=owner;return self
    def find_(self,sender):self.owner.find()
    def cancel_(self,sender):self.owner.controller.cancel();self.owner.refresh()
    def controlTextDidChange_(self,note):self.owner.inputs_changed()
    def textDidChange_(self,note):
        if note.object()==self.owner.compose_text:self.owner.draft_changed()
        else:self.owner.inputs_changed()
    def preview_(self,sender):self.owner.controller.prepare_answer();self.owner.refresh()
    def compose_(self,sender):self.owner.controller.open_save();self.owner.refresh()
    def connect_(self,sender):self.owner.controller.connect_provider();self.owner.refresh()
    def generate_(self,sender):self.owner.controller.approve_answer();self.owner.refresh()
    def copyAnswer_(self,sender):self.owner.controller.copy_answer();self.owner.refresh()
    def choose_(self,sender):self.owner.draft_changed()
    def save_(self,sender):self.owner.save_excerpt()
    def windowWillClose_(self,note):self.owner.closed()


def source_title(source):
    return (source.get('title') or
            (Path(source.get('locator') or '').name if not str(source.get('locator') or '').startswith('lmemm-') else '')
            or 'Saved source')[:100]


def source_meta(source):
    kind={'user_note':'Your note','pasted_excerpt':'Saved excerpt','browser_selection':'Saved selection',
          'browser_page':'Saved page','observed_screen_text':'Observed text'}.get(source.get('origin_type'),'Saved source')
    try:date=datetime.fromisoformat(source.get('at','').replace('Z','+00:00')).strftime('%b %d, %Y')
    except (ValueError,TypeError):date=''
    return kind+('  ·  '+date if date else '')+('  ·  Partial snapshot' if source.get('truncated') else '')


def disclosure_text(preparation):
    packet=preparation['context'];parts=['Question',packet.get('question','')]
    current=packet.get('current_context')
    if current:parts+=['','[C0] Context you supplied',current['text']]
    for n,entry in enumerate(packet['evidence'],1):
        parts+=['','[S'+str(n)+'] '+(entry.get('title') or source_title(entry)),source_meta(entry),entry['text']]
        if entry.get('memory_chain'):
            import json
            parts+=['Memory link (purpose is inferred)',json.dumps(entry['memory_chain'],ensure_ascii=False,sort_keys=True)]
    if not packet['evidence']:parts+=['','No saved sources matched. Only your question and supplied context are included.']
    return '\n'.join(parts)


class AssistantPanel:
    WIDTH=760;HEIGHT=760
    def __init__(self,controller,project_names=None):
        self.project_names=project_names or (lambda:{})
        self.expanded_context=False;self._result_height=230
        self.compose_text=self.compose_project=self.compose_save=None
        self.controller=controller;self.shown_version=None;self.syncing=False
        self._ensure_edit_menu()
        self.actions=_AssistantActions.alloc().initWithOwner_(self)
        self.window=_AssistantWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0,0,self.WIDTH,self.HEIGHT),NSWindowStyleMaskTitled|NSWindowStyleMaskClosable,NSBackingStoreBuffered,False)
        self.window.setTitle_('Ask Trace');self.window.setReleasedWhenClosed_(False)
        self.window.setDelegate_(self.actions);self.window.setLevel_(NSFloatingWindowLevel)
        self.window.setCollectionBehavior_(2)
        self.root=_AssistantRoot.alloc().initWithFrame_(NSMakeRect(0,0,self.WIDTH,self.HEIGHT))
        self.window.setContentView_(self.root)
        kit.put_text(self.root,'Ask Trace',28,22,600,30,700,height=42)
        kit.put_text(self.root,'Pick up the thread.',28,67,600,14,color=kit.mute(),height=24)
        kit.put_text(self.root,'What would you like to find?',28,107,650,12,600,color=kit.mute(),height=20)
        self.question=NSTextField.alloc().initWithFrame_(NSMakeRect(28,132,704,36))
        self.question.setPlaceholderString_('What did we decide about the database?')
        self.question.setFont_(kit.font(15));self.question.setDelegate_(self.actions)
        self.question.setTarget_(self.actions);self.question.setAction_('find:')
        self.question.setAccessibilityLabel_('Question');self.root.addSubview_(self.question)
        self.context_group=_AssistantRoot.alloc().initWithFrame_(NSMakeRect(28,183,704,136));self.root.addSubview_(self.context_group)
        kit.put_text(self.context_group,'Add context (optional)',0,0,650,12,600,color=kit.mute(),height=20)
        self.context_scroll=NSScrollView.alloc().initWithFrame_(NSMakeRect(0,24,704,82))
        self.context_scroll.setBorderType_(1);self.context_scroll.setHasVerticalScroller_(True)
        self.context=NSTextView.alloc().initWithFrame_(NSMakeRect(0,0,680,82))
        self.context.setFont_(kit.font(14));self.context.setRichText_(False)
        self.context.setTextContainerInset_(NSMakeSize(7,6));self.context.setDelegate_(self.actions)
        self.context.setVerticallyResizable_(True);self.context.setHorizontallyResizable_(False)
        self.context.setAutoresizingMask_(2);self.context.textContainer().setWidthTracksTextView_(True)
        self.context.setAccessibilityLabel_('Optional context, used for this search and not saved')
        self.context_scroll.setDocumentView_(self.context);self.context_group.addSubview_(self.context_scroll)
        kit.put_text(self.context_group,'Used for this search. Not saved.',0,116,650,12,color=kit.mute(),height=20)
        self.edit_context=kit.button(self.root,'Edit context',590,170,142,20,self._toggle_context,kind='quiet',size=12)
        self.find_button=self._button('Find context',28,333,154,'find:')
        self.find_button.setBezelColor_(kit.accent())
        self.cancel_button=self._button('Cancel',192,333,90,'cancel:')
        self.preview_button=self._button('Review & ask',292,333,154,'preview:')
        self.compose_button=self._button('Save excerpt…',456,333,154,'compose:')
        self.privacy_holder=NSView.alloc().initWithFrame_(NSMakeRect(28,374,704,18));self.root.addSubview_(self.privacy_holder)
        self.section_holder=NSView.alloc().initWithFrame_(NSMakeRect(28,397,704,27));self.root.addSubview_(self.section_holder)
        self.status_holder=NSView.alloc().initWithFrame_(NSMakeRect(28,431,704,43))
        self.root.addSubview_(self.status_holder)
        self.results=NSScrollView.alloc().initWithFrame_(NSMakeRect(28,482,704,230))
        self.results.setHasVerticalScroller_(True);self.results.setDrawsBackground_(False)
        self.results.setBorderType_(0);self.root.addSubview_(self.results)
        kit.put_text(self.root,'Sources are retained snapshots and may be incomplete.',28,728,700,12,color=kit.mute(),height=20)
        self.refresh(force=True)

    def _toggle_context(self):
        self.expanded_context=not self.expanded_context;self.refresh(force=True)

    @staticmethod
    def _ensure_edit_menu():
        """The assistant can be the first window: editing must work before MainWindow."""
        app=NSApplication.sharedApplication()
        bar=app.mainMenu()
        if bar is not None and any(
                str(command.action())=='paste:'
                for item in bar.itemArray() if item.submenu() is not None
                for command in item.submenu().itemArray()):return
        if bar is None or not bar.numberOfItems():
            bar=NSMenu.alloc().initWithTitle_('')
            holder=NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('Trace',None,'')
            holder.setSubmenu_(NSMenu.alloc().initWithTitle_('Trace'));bar.addItem_(holder)
        for title,commands in (
            ('Edit',[('Undo','undo:','z'),('Redo','redo:','Z'),('Cut','cut:','x'),
                     ('Copy','copy:','c'),('Paste','paste:','v'),('Select All','selectAll:','a')]),
            ('Window',[('Close Window','performClose:','w')])):
            holder=NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title,None,'')
            menu=NSMenu.alloc().initWithTitle_(title)
            for label,action,key in commands:
                menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(label,action,key))
            holder.setSubmenu_(menu);bar.addItem_(holder)
        app.setMainMenu_(bar)

    def _button(self,title,x,y,w,action):
        b=NSButton.alloc().initWithFrame_(NSMakeRect(x,y,w,36))
        b.setTitle_(title);b.setBezelStyle_(1);b.setFont_(kit.font(14,600))
        b.setTarget_(self.actions);b.setAction_(action);self.root.addSubview_(b);return b

    def inputs_changed(self):
        if self.syncing:return
        self.controller.set_inputs(str(self.question.stringValue()),str(self.context.string()))
        self.refresh()

    def find(self):
        self.controller.submit(str(self.question.stringValue()),str(self.context.string()))
        self.refresh()

    def show(self):
        self.controller.open();self.refresh(force=True)
        if not self.window.isVisible():self.window.center()
        self.window.makeKeyAndOrderFront_(None);NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.window.makeFirstResponder_(self.question)

    def close(self):
        self.window.orderOut_(None);self.closed()

    def closed(self):
        self.controller.close();self.expanded_context=False;self.syncing=True
        try:self.question.setStringValue_('');self.context.setString_('')
        finally:self.syncing=False
        self.refresh(force=True)

    def refresh(self,force=False):
        view=self.controller.view()
        if not force and view['version']==self.shown_version:return
        self.shown_version=view['version']
        can_compact=bool(view.get('preparation') or view.get('answer') or view.get('save_form') or view.get('source'))
        compact=can_compact and not self.expanded_context
        self.context_group.setHidden_(compact)
        if self.edit_context:
            self.edit_context.setHidden_(not can_compact);self.edit_context.callback=self._toggle_context if not view['busy'] else None
        action_y=193 if compact else 333
        for button in (self.find_button,self.cancel_button,self.preview_button,self.compose_button):
            frame=button.frame();button.setFrameOrigin_((frame.origin.x,action_y))
        self.privacy_holder.setFrameOrigin_((28,234 if compact else 374))
        self.section_holder.setFrameOrigin_((28,257 if compact else 397))
        self.status_holder.setFrameOrigin_((28,291 if compact else 431))
        self._result_height=370 if compact else 230
        self.results.setFrame_(NSMakeRect(28,342 if compact else 482,704,self._result_height))
        composing=view.get('save_form') is not None
        self.find_button.setEnabled_(not view['busy'] and not composing)
        self.cancel_button.setEnabled_((view['busy'] or composing) and view['phase']!='saving')
        self.preview_button.setEnabled_(not view['busy'] and not composing and (view.get('packet') or {}).get('status') in {'ready','no_history'})
        self.compose_button.setEnabled_(not view['busy'] and not composing)
        self.question.setEnabled_(not composing);self.context.setEditable_(not composing)
        self.compose_text=self.compose_project=self.compose_save=None
        for holder in (self.privacy_holder,self.section_holder,self.status_holder):
            for child in list(holder.subviews()):child.removeFromSuperview()
        privacy='Approved context sent to OpenAI through Codex.' if view['phase'] in {'generating','answer'} else 'Retrieval is local. Sending to Codex needs your approval.'
        kit.put_text(self.privacy_holder,privacy,0,0,700,12,color=kit.mute(),height=18)
        heading='Save to memory' if composing else 'Source' if view.get('source') else 'Answer' if view.get('answer') else 'Review context' if view.get('preparation') else 'Saved context'
        kit.put_text(self.section_holder,heading,0,0,700,18,600,height=27)
        kit.put_text(self.status_holder,view['message'],0,0,700,13,color=kit.mute(),height=42)
        source=view['source'];entries=(view.get('packet') or {}).get('evidence',[])
        content=_AssistantRoot.alloc().initWithFrame_(NSMakeRect(0,0,680,self._result_height));self.results.setDocumentView_(content)
        if composing:
            self._render_save(content,view)
        elif view.get('preparation') and not view.get('answer') and not source:
            self._render_preview(content,view['preparation'],view)
        elif source:
            kit.button(content,'Back to matches',0,0,150,30,lambda:self._back(),kind='quiet',size=12)
            kit.button(content,'Copy source',405,0,120,30,
                lambda:self._source(source,'copy'),kind='quiet',size=12)
            if source.get('url') or source.get('can_open_file'):
                kit.button(content,'Open original',535,0,135,30,
                    lambda:self._source(source,'open'),kind='outline',size=12)
            title_h=kit.put_text(content,source_title(source),0,48,670,18,600)
            kit.put_text(content,source_meta(source),0,54+title_h,670,12,color=kit.mute(),height=23)
            y=90+title_h
            text=source['text']
            if source.get('memory_chain'):text+='\n\n'+describe_chain(source['memory_chain'])+'\nMoment file: '+source['memory_chain']['moment_file']+'\nRetained Moment text:\n'+source['memory_chain']['moment_text']
            height=max(100,kit.text_height(text,14,400,660)+25)
            native=NSTextView.alloc().initWithFrame_(NSMakeRect(0,y,670,height))
            native.setEditable_(False);native.setSelectable_(True);native.setRichText_(False)
            native.setFont_(kit.font(14));native.setTextColor_(kit.ink());native.setDrawsBackground_(False)
            native.setString_(text);content.addSubview_(native)
            content.setFrameSize_(NSMakeSize(680,max(self._result_height,y+height+12)))
        elif view.get('answer'):
            self._render_answer(content,view)
        elif entries:
            y=0
            for entry in entries:
                link=describe_chain(entry.get('memory_chain'))
                link_h=kit.text_height(link,12,400,630)+16 if link else 0
                card=_AssistantCard.alloc().initWithFrame_(NSMakeRect(0,y,680,142+link_h));content.addSubview_(card)
                kit.put_text(card,source_title(entry),16,12,470,15,600,height=25,wrap=False)
                kit.put_text(card,source_meta(entry),16,41,630,12,color=kit.mute(),height=22,wrap=False)
                excerpt=' '.join(entry['text'].split())
                excerpt=excerpt if len(excerpt)<=190 else excerpt[:187]+'…'
                kit.put_text(card,excerpt,16,72,630,14,height=60)
                if link:kit.put_text(card,link,16,132,630,12,color=kit.mute(),height=link_h)
                kit.button(card,'Inspect',558,10,105,30,lambda e=entry:self._source(e),kind='quiet',size=12)
                y+=154+link_h
            content.setFrameSize_(NSMakeSize(680,max(self._result_height,y)))
        else:
            headline='What would you like to pick back up?'
            detail='Ask a question, or add a little context to find relevant saved work.'
            if view['busy']:headline='Working on your context…';detail='You can cancel or edit your question at any time.'
            elif view['phase']=='saved':headline='Excerpt saved';detail='Search for a distinctive word to find it again.'
            elif view['phase']=='no_history':headline='A fresh starting point';detail='There are no matching saved sources yet. Try another question or add context.'
            elif view['phase'] in {'error','stale'}:headline='Let’s refresh the context';detail=view['message']
            kit.put_text(content,headline,16,35,640,19,600,height=35)
            kit.put_text(content,detail,16,82,630,14,color=kit.mute(),height=70)
        self.root.setNeedsDisplay_(True)

    def _render_preview(self,content,preparation,view):
        busy=view['busy']
        kit.button(content,'Back to sources',0,0,155,30,self._back,kind='quiet',size=12,enabled=not busy)
        ready=preparation.get('provider_state')=='ready'
        if ready:
            kit.button(content,'Send shown context',440,0,230,32,self._generate,kind='primary',size=13,enabled=not busy and view['phase']=='answer_preview')
            note='To OpenAI through Codex · Codex default model'
        else:
            provider=preparation.get('provider') or {}
            kit.button(content,'Connect Codex',470,0,200,32,self._connect,kind='primary',size=13,
                       enabled=not busy and provider.get('available',True))
            note='Use your existing ChatGPT sign-in. Nothing is sent until you approve.'
        kit.put_text(content,note,0,40,670,12,color=kit.mute(),height=32)
        text=disclosure_text(preparation);height=max(180,kit.text_height(text,14,400,650)+30)
        native=NSTextView.alloc().initWithFrame_(NSMakeRect(0,82,670,height))
        native.setEditable_(False);native.setSelectable_(True);native.setRichText_(False)
        native.setFont_(kit.font(14));native.setTextColor_(kit.ink());native.setDrawsBackground_(False)
        native.setString_(text);content.addSubview_(native);content.setFrameSize_(NSMakeSize(680,height+94))

    def _render_answer(self,content,view):
        kit.button(content,'Copy answer',0,0,145,32,self._copy_answer,kind='quiet',size=12,enabled=not view['busy'])
        kit.button(content,'Save reviewed draft…',155,0,210,32,self._compose,kind='outline',size=12,enabled=not view['busy'])
        labels={'supported':'Based on provided context','inference':'Interpretation','suggestion':'Suggested next step'}
        refs={r['label']:r for r in view['answer']['references']}
        y=48
        for block in view['answer']['blocks']:
            text_h=max(44,kit.text_height(block['text'],14,400,635)+18)
            rows=0;x=16
            for label in block['citations']:
                width=170 if label=='C0' else 58
                if rows==0:rows=1
                if x+width>664:rows+=1;x=16
                x+=width
            height=46+text_h+32*rows+8
            card=_AssistantCard.alloc().initWithFrame_(NSMakeRect(0,y,680,height));content.addSubview_(card)
            kit.put_text(card,labels[block['kind']],16,10,640,12,600,color=kit.mute(),height=23)
            native=NSTextView.alloc().initWithFrame_(NSMakeRect(12,39,650,text_h))
            native.setEditable_(False);native.setSelectable_(True);native.setRichText_(False)
            native.setFont_(kit.font(14));native.setTextColor_(kit.ink());native.setDrawsBackground_(False)
            native.setString_(block['text']);card.addSubview_(native)
            x=16;row=0
            for label in block['citations']:
                ref=refs[label];width=170 if ref['project_id'] is None else 58
                if x+width>664:x=16;row+=1
                if ref['project_id'] is None:
                    kit.put_text(card,'C0 · Your context',x,42+text_h+row*32,170,12,color=kit.mute(),height=24);x+=170
                else:
                    kit.button(card,'['+label+']',x,40+text_h+row*32,52,28,
                        lambda r=ref:self._citation(r),kind='quiet',size=12,enabled=not view['busy']);x+=58
            y+=height+12
        for n,entry in enumerate((view.get('packet') or {}).get('evidence',[]),1):
            kit.put_text(content,'[S'+str(n)+'] '+source_title(entry),0,y,535,13,600,height=26,wrap=False)
            kit.button(content,'Inspect',555,y,115,28,lambda e=entry:self._source(e),kind='quiet',size=12,enabled=not view['busy'])
            y+=40
            link=describe_chain(entry.get('memory_chain'))
            if link:y+=kit.put_text(content,link,0,y,670,12,color=kit.mute())+12
        content.setFrameSize_(NSMakeSize(680,max(self._result_height,y+12)))

    def _connect(self):self.controller.connect_provider();self.refresh()
    def _generate(self):self.controller.approve_answer();self.refresh()
    def _copy_answer(self):self.controller.copy_answer();self.refresh()
    def _compose(self):self.controller.open_save();self.refresh()
    def _citation(self,ref):
        self.controller.source_action(ref['project_id'],ref['citation_id']);self.refresh()

    def _render_save(self,content,view):
        form=view['save_form'];saving=view['phase']=='saving';editable=view['phase'] in {'save_editing','save_error'}
        kit.put_text(content,'Save an excerpt',0,0,650,18,600,height=27)
        kit.put_text(content,'Review this AI draft and choose a project.' if form.get('origin_operation') else 'Review the text and choose an enabled project.',0,29,650,12,color=kit.mute(),height=20)
        self.compose_project=NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0,55,470,30),False)
        titles=['Choose a project…'];names=self.project_names()
        titles.extend(names.get(b['ui_project_id'],b['ui_project_id']) for b in form['bindings'])
        self.compose_project.addItemsWithTitles_(titles)
        selected=next((i+1 for i,b in enumerate(form['bindings']) if b['project_id']==form['project_id']),0)
        self.compose_project.selectItemAtIndex_(selected);self.compose_project.setEnabled_(editable)
        self.compose_project.setTarget_(self.actions);self.compose_project.setAction_('choose:')
        self.compose_project.setAccessibilityLabel_('Save excerpt to project');content.addSubview_(self.compose_project)
        scroll=NSScrollView.alloc().initWithFrame_(NSMakeRect(0,96,670,78))
        scroll.setBorderType_(1);scroll.setHasVerticalScroller_(True)
        self.compose_text=NSTextView.alloc().initWithFrame_(NSMakeRect(0,0,640,78))
        self.compose_text.setFont_(kit.font(14));self.compose_text.setRichText_(False)
        self.compose_text.setVerticallyResizable_(True);self.compose_text.setHorizontallyResizable_(False)
        self.compose_text.setAutoresizingMask_(2);self.compose_text.textContainer().setWidthTracksTextView_(True)
        self.compose_text.setTextContainerInset_(NSMakeSize(7,6));self.compose_text.setString_(form['text'])
        self.compose_text.setDelegate_(self.actions);self.compose_text.setEditable_(editable)
        self.compose_text.setAccessibilityLabel_('Excerpt to save, maximum 8 KB')
        scroll.setDocumentView_(self.compose_text);content.addSubview_(scroll)
        self.compose_save=NSButton.alloc().initWithFrame_(NSMakeRect(0,186,150,32))
        self.compose_save.setTitle_('Save excerpt');self.compose_save.setBezelStyle_(1)
        self.compose_save.setFont_(kit.font(14,600));self.compose_save.setBezelColor_(kit.accent())
        self.compose_save.setTarget_(self.actions);self.compose_save.setAction_('save:')
        content.addSubview_(self.compose_save)
        kit.button(content,'Cancel',164,186,100,32,self._back,kind='quiet',size=12,enabled=not saving)
        self.draft_changed()

    def draft_changed(self):
        if self.compose_text is None or self.compose_project is None:return
        form=self.controller.save_form
        if form is None:return
        index=int(self.compose_project.indexOfSelectedItem())-1
        pid=form['bindings'][index]['project_id'] if 0<=index<len(form['bindings']) else None
        text=str(self.compose_text.string())
        self.controller.update_draft(pid,text)
        try:valid=bool(pid and text.strip() and '\x00' not in text and len(text.encode())<=8192)
        except UnicodeError:valid=False
        if self.compose_save:self.compose_save.setEnabled_(valid and self.controller.phase in {'save_editing','save_error'})

    def save_excerpt(self):
        self.draft_changed();form=self.controller.save_form
        if form:self.controller.save_excerpt(form['project_id'],form['text'])
        self.refresh()

    def _back(self):self.controller.back();self.refresh()
    def _source(self,source,action='inspect'):
        self.controller.source_action(source['project_id'],source['citation_id'],action);self.refresh()


def copy_source(text):
    pb=NSPasteboard.generalPasteboard();pb.clearContents();pb.setString_forType_(text,'public.utf8-plain-text')


def open_original(source):
    from Foundation import NSURL
    if source.get('url'):
        from semantic_memory.policy import origin
        origin(source['url']);url=NSURL.URLWithString_(source['url'])
    elif source.get('can_open_file'):
        from assistant_sources import local_original
        url=NSURL.fileURLWithPath_(str(local_original(source)))
    else:raise ValueError('Original unavailable')
    if not NSWorkspace.sharedWorkspace().openURL_(url):raise ValueError('Original unavailable')

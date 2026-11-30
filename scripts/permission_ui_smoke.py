#!/usr/bin/env python3
"""Render synthetic permission recovery states; never probe/request OS permissions."""
import argparse,sys,tempfile
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'src'),str(Path(__file__).resolve().parents[1]/'tests')]

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    from AppKit import NSApplication,NSAppearance,NSBitmapImageFileTypePNG,NSView,NSBezierPath
    import onboarding,onboarding_ui,setup_kit
    class _PermissionBackground(NSView):
        def drawRect_(self,rect):
            setup_kit.card_background().setFill();NSBezierPath.fillRect_(self.bounds())
    from test_onboarding import FakeSystem
    app=NSApplication.sharedApplication();app.setActivationPolicy_(1)
    with tempfile.TemporaryDirectory() as tmp:
        system=FakeSystem();setup=onboarding.Setup(system,str(Path(tmp)/'onboarding.json'))
        setup.next();setup.set_name('Synthetic');setup.next()
        window=onboarding_ui.SetupWindow(setup)
        background=_PermissionBackground.alloc().initWithFrame_(window.root.bounds())
        window.root.addSubview_positioned_relativeTo_(background,-1,None)
        for label,facts in [('unknown',dict(screen=False,screen_fresh=False,ax=False)),
                            ('restart',dict(screen=False,screen_fresh=True,ax=True)),
                            ('granted',dict(screen=True,screen_fresh=True,ax=True))]:
            system.state.update(facts);setup.refresh()
            for appearance in ('Aqua','DarkAqua'):
                app.setAppearance_(NSAppearance.appearanceNamed_('NSAppearanceName'+appearance))
                window.window.setAppearance_(app.appearance())
                window.window.setContentSize_((480,760));window.resized();window.render();background.setFrame_(window.root.bounds())
                root=window.root;root.layoutSubtreeIfNeeded();root.displayIfNeeded()
                rep=root.bitmapImageRepForCachingDisplayInRect_(root.bounds())
                root.cacheDisplayInRect_toBitmapImageRep_(root.bounds(),rep)
                path=args.output/(appearance.lower()+'-'+label+'.png')
                rep.representationUsingType_properties_(NSBitmapImageFileTypePNG,{}).writeToFile_atomically_(str(path),True)
                print(path.name,flush=True)
        window.close()
    print('Six synthetic permission views; no probes, requests or restart.')

if __name__=='__main__':main()

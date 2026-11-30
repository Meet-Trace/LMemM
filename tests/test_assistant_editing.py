"""The assistant may open before MainWindow installs the app's editing menu."""
import unittest
from AppKit import NSApplication,NSMenu,NSMenuItem
from assistant_panel import AssistantPanel,disclosure_text


class EditingMenuTests(unittest.TestCase):
    def test_disclosure_keeps_full_outbound_title_and_source_text(self):
        title='A'*100+' title suffix included in the model request'
        text='Exact synthetic source body.'
        shown=disclosure_text(dict(context=dict(question='Why?',current_context=None,
            evidence=[dict(title=title,text=text,origin_type='pasted_excerpt',at='2026-11-17')])) )
        self.assertIn(title,shown)
        self.assertIn(text,shown)
    def test_first_panel_has_standard_edit_commands_without_replacing_existing_menu(self):
        app=NSApplication.sharedApplication();prior=app.mainMenu()
        try:
            app.setMainMenu_(None)
            AssistantPanel._ensure_edit_menu()
            bar=app.mainMenu()
            edit=next(item.submenu() for item in bar.itemArray() if item.title()=='Edit')
            commands={item.keyEquivalent():str(item.action()) for item in edit.itemArray()}
            self.assertEqual({k:commands[k] for k in ('a','c','v','x')},
                             {'a':'selectAll:','c':'copy:','v':'paste:','x':'cut:'})
            # The main product menu can already own Settings and Quit targets.
            existing=NSMenu.alloc().initWithTitle_('existing')
            existing.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('Custom',None,''))
            app.setMainMenu_(existing);AssistantPanel._ensure_edit_menu()
            self.assertEqual(app.mainMenu(),existing)
        finally:app.setMainMenu_(prior)

if __name__=='__main__':unittest.main()

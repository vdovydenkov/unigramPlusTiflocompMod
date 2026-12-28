"""Production methods with mock NVDA services, deterministic speech and event queues.

These fixtures never inject native input. See native_api_contract.py for the
separate shipped speech-manager/extension-point contract check.
"""
import ast
import types
import unittest
from unittest.mock import Mock
from test_article import SOURCE, Node, Role, article

for name in ('DOCUMENT', 'EDITABLETEXT', 'LINK', 'WINDOW', 'POPUPMENU', 'DIALOG', 'TOGGLEBUTTON'):
    setattr(Role, name, name.lower())

METHODS = {'__init__', 'terminate', 'readNextMessage', '_readNextMessageNow',
           'script_startContinuousReading', 'event_gainFocusMain',
           'script_logTabDirection', 'script_actionEscapeKey', '_isContinuousReadingFocus', 'event_appModule_loseFocus'}


def script(**kwargs):
    def decorate(func):
        func.gestures = kwargs.get('gestures', [kwargs.get('gesture')])
        return func
    return decorate


class CallbackCommand:
    def __init__(self, callback, name=None):
        self.callback = callback

    def run(self):
        self.callback()


class Timer:
    def __init__(self, delay, func, *args):
        self.delay, self.func, self.args = delay, func, args
        self.stopped = False

    def Stop(self):
        self.stopped = True

    def fire(self):
        # Deliberately allow a queued expiry even after Stop, to exercise tokens.
        self.func(*self.args)


class Base:
    def __init__(self):
        self.productVersion = '1.0'

    def terminate(self):
        self.terminated = True


def load(secure=False, registration_error=False):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8-sig'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'AppModule')
    body = []
    for n in cls.body:
        if isinstance(n, ast.FunctionDef) and (n.name in METHODS or n.name.startswith(('_article', '_stopContinuous', '_observeReading'))):
            body.append(n)
        elif isinstance(n, ast.Assign):
            try:
                ast.literal_eval(n.value)
            except (ValueError, TypeError):
                continue
            body.append(n)
    cls = ast.ClassDef(name='AppModule', bases=[ast.Name(id='Base', ctx=ast.Load())],
                       keywords=[], body=body, decorator_list=[])
    helper = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'getInstantViewList']
    utils = ast.parse(SOURCE.with_name('commonUtils.py').read_text(encoding='utf-8-sig'))
    helper = [n for n in utils.body if isinstance(n, ast.FunctionDef) and n.name == 'UIAid'] + helper
    queued, timers, spoken = [], [], []
    def queue(eventQueue, func, *args, **kwargs):
        queued.append((func, args))
    def later(delay, func, *args):
        timer = Timer(delay, func, *args)
        timers.append(timer)
        return timer
    synth = Mock()
    decider = Mock()
    if registration_error:
        decider.register.side_effect = RuntimeError('Registration failed')
    ns = dict(Base=Base, Role=Role, NVDAObject=Node, script=script, _=lambda s: s,
              api=types.SimpleNamespace(getFocusObject=Mock()),
              conf=types.SimpleNamespace(get=Mock(return_value=False)),
              send=Mock(), sleep=Mock(), play=Mock(), log=Mock(),
              sayAll=types.SimpleNamespace(CURSOR=types.SimpleNamespace(CARET='caret'), SayAllHandler=Mock()),
              queueHandler=types.SimpleNamespace(eventQueue=[], queueFunction=queue),
              core=types.SimpleNamespace(callLater=later),
              synthDriverHandler=types.SimpleNamespace(synthDoneSpeaking=Mock(), getSynth=Mock(return_value=synth)),
              inputCore=types.SimpleNamespace(decide_executeGesture=decider),
              globalVars=types.SimpleNamespace(appArgs=types.SimpleNamespace(secure=secure)),
              isRunningOnSecureDesktop=Mock(return_value=False),
              Chat_update=Mock(active=True), Title_change_tracking=Mock(active=True),
              CacheClass=Mock(), cancelSpeech=Mock(), speak=Mock(side_effect=lambda seq: spoken.append(seq)),
              CallbackCommand=CallbackCommand, lastMessageInTheChat=Mock(return_value=False),
              queued=queued, timers=timers, spoken=spoken,
              braille=types.SimpleNamespace(handler=Mock(), input=types.SimpleNamespace(handler=Mock())),
              vision=types.SimpleNamespace(handler=Mock()))
    for key in ('lastMessageFocus', 'muteMessage', 'chatWasJustEntered', 'chatToSetFocus',
                'messageWasJustForwarded', 'forwardingCanceled', 'accountWasJustSwitched'):
        ns[key] = False
    exec(compile(ast.fix_missing_locations(ast.Module(body=helper + [cls], type_ignores=[])), str(SOURCE), 'exec'), ns)
    return ns


class ContinuousReadingTests(unittest.TestCase):
    def setUp(self):
        self.ns = load()
        self.app = self.ns['AppModule']()
        self.focus = article([Node('First paragraph', Role.STATICTEXT)])
        self.focus.name = self.focus._get_name()
        self.focus.appModule = self.app
        self.ns['api'].getFocusObject.return_value = self.focus
        self.gesture = Mock(identifiers=['kb:tab'], normalizedIdentifiers=['kb:tab'])

    def start(self):
        self.app.script_startContinuousReading(self.gesture)

    def drain(self):
        while self.ns['queued']:
            func, args = self.ns['queued'].pop(0)
            func(*args)

    def complete(self):
        self.ns['spoken'][-1][-1].run()

    def test_ctrl_invalidates_queued_advance_before_nvda_cancel_runs(self):
        self.start()
        self.complete()
        decider = self.ns['inputCore'].decide_executeGesture
        decider.register.assert_called_once_with(self.app._observeReadingGesture)
        self.assertIs(self.app._observeReadingGesture(Mock(normalizedIdentifiers=['kb:control'])), True)
        self.assertFalse(self.app.continuousChatReading)
        self.drain()
        self.ns['send'].assert_not_called()

    def test_restart_rejects_old_paragraph_callback_and_queued_work(self):
        self.start()
        old = self.ns['spoken'][-1][-1]
        old.run()
        self.start()
        old.run()
        self.drain()
        self.ns['send'].assert_not_called()
        self.assertTrue(self.app.continuousChatReading)

    def test_terminate_invalidates_owned_callback(self):
        self.start()
        self.complete()
        self.app.terminate()
        self.drain()
        self.ns['send'].assert_not_called()
        self.ns['inputCore'].decide_executeGesture.unregister.assert_called_once_with(self.app._observeReadingGesture)

    def test_secure_mode_does_not_register_input_observer(self):
        ns = load(secure=True)
        ns['AppModule']()
        ns['inputCore'].decide_executeGesture.register.assert_not_called()

    def test_observer_failure_never_blocks_gesture(self):
        self.start()
        gesture = Mock()
        type(gesture).normalizedIdentifiers = property(lambda self: (_ for _ in ()).throw(RuntimeError('Gone')))
        self.assertIs(self.app._observeReadingGesture(gesture), True)
        self.complete()
        self.drain()
        self.ns['send'].assert_not_called()

    def next_row(self):
        row = Node('Second paragraph', Role.LISTITEM)
        row.appModule = self.app
        row.parent = self.focus.parent
        row.parent.children.append(row)
        self.ns['api'].getFocusObject.return_value = row
        return row

    def test_owned_article_focus_preserves_non_speech_notifications(self):
        self.start()
        self.complete()
        self.drain()
        row = self.next_row()
        nextHandler = Mock()
        self.app.event_gainFocusMain(row, nextHandler)
        self.ns['braille'].handler.handleGainFocus.assert_called_once_with(row)
        self.ns['braille'].input.handler.handleGainFocus.assert_called_once_with(row)
        self.ns['vision'].handler.handleGainFocus.assert_called_once_with(row)
        self.assertEqual([seq[0] for seq in self.ns['spoken']], ['First paragraph', 'Second paragraph'])
        nextHandler.assert_not_called()

    def test_next_focus_is_spoken_once_without_standard_duplicate(self):
        self.start()
        old_callback = self.ns['spoken'][-1][-1]
        self.complete()
        self.drain()
        row = self.next_row()
        nextHandler = Mock()
        self.app.event_gainFocusMain(row, nextHandler)
        self.assertEqual([seq[0] for seq in self.ns['spoken']], ['First paragraph', 'Second paragraph'])
        nextHandler.assert_not_called()
        self.app.event_gainFocusMain(row, nextHandler)
        old_callback.run()
        self.drain()
        self.assertEqual(len(self.ns['spoken']), 2)
        self.assertEqual(self.ns['send'].call_count, 1)
        nextHandler.assert_not_called()

    def test_one_row_waits_for_focus_then_times_out_without_another_arrow(self):
        self.start()
        self.complete()
        self.drain()
        self.assertTrue(self.app.continuousChatReading)
        self.app.readNextMessage()
        self.drain()
        self.assertTrue(self.app.continuousChatReading)
        self.assertEqual(len(self.ns['timers']), 1)
        self.assertLessEqual(self.ns['timers'][0].delay, 3000)
        self.ns['timers'][0].fire()
        self.assertFalse(self.app.continuousChatReading)
        self.complete()
        self.drain()
        self.ns['send'].assert_called_once_with('DownArrow')

    def test_editor_switch_between_callback_and_dispatch_never_receives_arrow(self):
        self.start()
        self.complete()
        editor = Node('Editor', Role.EDITABLETEXT)
        editor.appModule = self.app
        self.ns['api'].getFocusObject.return_value = editor
        self.drain()
        self.ns['send'].assert_not_called()
        self.assertFalse(self.app.continuousChatReading)

    def test_other_window_article_cannot_hijack_advance(self):
        self.start()
        self.complete()
        other = article([Node('Other window', Role.STATICTEXT)])
        other.appModule = self.app
        self.ns['api'].getFocusObject.return_value = other
        self.drain()
        self.ns['send'].assert_not_called()

    def test_synth_switch_invalidates_paragraph_completion(self):
        self.start()
        self.ns['synthDriverHandler'].getSynth.return_value = Mock()
        self.complete()
        self.drain()
        self.ns['send'].assert_not_called()

    def test_movement_timeout_cannot_cancel_new_session(self):
        self.start()
        self.complete()
        self.drain()
        timer = self.ns['timers'][-1]
        self.start()
        timer.fire()
        self.assertTrue(self.app.continuousChatReading)
        self.assertTrue(timer.stopped)

    def test_manual_arrow_stops_before_native_navigation(self):
        self.start()
        self.complete()
        self.assertIs(self.app._observeReadingGesture(Mock(normalizedIdentifiers=['kb:downarrow'])), True)
        self.drain()
        self.ns['send'].assert_not_called()

    def test_escape_still_stops_without_leaving_article(self):
        self.start()
        escape = Mock(normalizedIdentifiers=['kb:escape'])
        self.app._observeReadingGesture(escape)
        self.assertIs(self.app._readingStoppedOnEscape, escape)
        self.app.script_actionEscapeKey(escape)
        escape.send.assert_not_called()
        self.assertFalse(self.app.continuousChatReading)

    def test_duplicate_focus_before_completion_does_not_cancel_or_repeat_speech(self):
        self.start()
        nextHandler = Mock()
        self.app.event_gainFocusMain(self.focus, nextHandler)
        self.assertEqual(len(self.ns['spoken']), 1)
        self.ns['cancelSpeech'].assert_called_once_with()
        nextHandler.assert_not_called()

    def test_focus_speech_cancellation_is_not_user_cancellation(self):
        self.start()
        self.ns['cancelSpeech']()
        self.complete()
        self.drain()
        self.ns['send'].assert_called_once_with('DownArrow')

    def test_registration_failure_disables_automatic_reading(self):
        ns = load(registration_error=True)
        app = ns['AppModule']()
        app.script_startContinuousReading(self.gesture)
        ns['send'].assert_not_called()
        ns['speak'].assert_not_called()
        ns['inputCore'].decide_executeGesture.unregister.assert_called_once_with(app._observeReadingGesture)
        ns['sayAll'].SayAllHandler.readText.assert_called_once_with('caret', startedFromScript=True)

    def test_timer_cleanup_queues_on_input_thread_and_is_generation_specific(self):
        self.start()
        self.complete()
        self.drain()
        timer = self.ns['timers'][-1]
        self.app._observeReadingGesture(self.gesture)
        self.assertFalse(timer.stopped)
        self.start()
        self.drain()
        self.assertTrue(timer.stopped)
        timer.fire()
        self.assertTrue(self.app.continuousChatReading)

    def test_observer_queue_failure_still_returns_true_and_invalidates(self):
        self.start()
        self.complete()
        self.drain()
        self.ns['queueHandler'].queueFunction = Mock(side_effect=RuntimeError('Queue failed'))
        self.assertIs(self.app._observeReadingGesture(self.gesture), True)
        self.assertFalse(self.app.continuousChatReading)
        self.ns['timers'][-1].fire()
        self.assertEqual(self.ns['send'].call_count, 1)

    def test_unload_cleanup_failure_does_not_leave_reading_armed(self):
        self.start()
        self.ns['inputCore'].decide_executeGesture.unregister.side_effect = RuntimeError('Cleanup failed')
        self.app.terminate()
        self.complete()
        self.drain()
        self.ns['send'].assert_not_called()
        self.assertTrue(self.app.terminated)

    def test_chat_keeps_original_start_routing_and_sequence(self):
        row = Node('Message', Role.LISTITEM, aid='Message_item')
        Node(aid='Messages', children=[Node(children=[row])])
        row.appModule = self.app
        self.ns['api'].getFocusObject.return_value = row
        self.start()
        self.assertEqual(self.ns['send'].call_args_list, [(('UpArrow',),), (('DownArrow',),)])
        self.ns['sleep'].assert_called_once_with(0.1)
        self.assertEqual(self.ns['spoken'], [])
        self.app.reachedEndOfChat = False  # Existing native chat gainFocus acknowledgement.
        self.app.readNextMessage(synth=self.ns['synthDriverHandler'].getSynth())
        self.drain()
        self.assertEqual(self.ns['send'].call_count, 3)

    def test_stale_chat_completion_cannot_advance_restarted_article(self):
        self.app._readingSession = object()
        self.app.continuousChatReading = True
        self.app.readNextMessage()
        self.start()
        self.drain()
        self.ns['send'].assert_not_called()

    def test_native_fallback_preserves_caret_say_all(self):
        self.start()
        self.ns['api'].getFocusObject.return_value = Node('Editor', Role.EDITABLETEXT)
        self.start()
        self.ns['sayAll'].SayAllHandler.readText.assert_called_once_with('caret', startedFromScript=True)
        self.complete()
        self.drain()
        self.ns['send'].assert_not_called()

    def test_desktop_and_laptop_bindings_preserved(self):
        self.assertEqual(self.app.script_startContinuousReading.gestures,
                         ['kb(desktop):NVDA+downArrow', 'kb(laptop):NVDA+A'])

    def test_final_validation_rejects_input_during_uia_synth_checks(self):
        self.start()
        self.complete()
        original = self.ns['synthDriverHandler'].getSynth.return_value
        calls = []
        def get_synth():
            calls.append(None)
            if len(calls) == 2:
                self.app._observeReadingGesture(self.gesture)
            return original
        self.ns['synthDriverHandler'].getSynth.side_effect = get_synth
        self.drain()
        self.ns['send'].assert_not_called()

    def test_app_focus_loss_invalidates_callback_even_if_focus_returns(self):
        self.start()
        self.complete()
        self.app.event_appModule_loseFocus()
        self.drain()
        self.ns['send'].assert_not_called()
        self.assertFalse(self.app.continuousChatReading)

    def test_chat_ignores_completion_from_other_synth(self):
        row = Node('Message', Role.LISTITEM, aid='Message_item')
        Node(aid='Messages', children=[Node(children=[row])])
        row.appModule = self.app
        self.ns['api'].getFocusObject.return_value = row
        self.start()
        self.ns['send'].reset_mock()
        self.app.reachedEndOfChat = False
        self.app.readNextMessage(synth=Mock())
        self.drain()
        self.ns['send'].assert_not_called()

    def test_superseded_speech_failure_cannot_stop_replacement_session(self):
        def replace_then_fail(sequence):
            self.ns['speak'].side_effect = None
            self.start()
            raise RuntimeError('Previous speech failed after replacement')
        self.ns['speak'].side_effect = replace_then_fail
        self.start()
        self.assertTrue(self.app.continuousChatReading)
        self.assertIsNotNone(self.app._articleReading)
        self.ns['send'].assert_not_called()

    def test_owned_paragraph_completion_is_the_only_advance_trigger(self):
        self.start()
        self.app.readNextMessage()
        self.drain()
        self.ns['send'].assert_not_called()
        self.assertTrue(self.app.continuousChatReading)
        self.complete()
        self.ns['send'].assert_not_called()
        self.drain()
        self.ns['send'].assert_called_once_with('DownArrow')

    def test_first_row_is_spoken_before_any_navigation(self):
        self.start()
        self.ns['send'].assert_not_called()
        self.ns['sleep'].assert_not_called()
        self.assertEqual(self.ns['spoken'][0][0], 'First paragraph')
        self.assertIsInstance(self.ns['spoken'][0][-1], CallbackCommand)
        self.assertTrue(self.app.continuousChatReading)


if __name__ == '__main__':
    unittest.main()

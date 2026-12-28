"""Optional no-hook contract check against an installed NVDA library.

Run with its ABI-compatible Python and an explicitly supplied isolated bootstrap
which imports the candidate as `candidate` (the bootstrap must not start NVDA).
No live keys, focus changes or audio: the synth and accessibility objects are
fixtures. The speech manager, CallbackCommand, extension points, queue dispatch,
script bindings and wx timer API are the installed implementations.
"""
import argparse
import os
import runpy
import sys
import types
from unittest.mock import Mock, patch


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bootstrap', required=True)
    parser.add_argument('--addon', required=True)
    args = parser.parse_args()
    sys.argv = [args.bootstrap, args.addon]
    boot = runpy.run_path(args.bootstrap)
    candidate = boot['candidate']

    import wx
    import inputCore
    import queueHandler
    import core
    import keyboardHandler
    import config
    import speech.manager as managerModule
    from speech.commands import IndexCommand, LangChangeCommand, CallbackCommand
    from speech.priorities import Spri
    from controlTypes import Role

    class Synth:
        name = 'contractFixture'
        language = 'en'
        supportedCommands = {IndexCommand, LangChangeCommand}

        def __init__(self):
            self.sequences = []

        def speak(self, sequence):
            self.sequences.append(list(sequence))

        def cancel(self):
            pass

    wxApp = wx.App(False)
    synth = Synth()
    manager = managerModule.SpeechManager()
    module = candidate.AppModule(os.getpid(), appName='telegram')
    node = lambda **kw: types.SimpleNamespace(**kw)
    navigation = node(role=Role.TABCONTROL, UIAAutomationId='Navigation', parent=None)
    wrapper = node(parent=navigation, role=Role.GROUPING, UIAAutomationId='')
    host = node(parent=wrapper, role=Role.LIST, UIAAutomationId='ScrollingHost')
    row = node(name='Fixture first paragraph', role=Role.LISTITEM, parent=host, appModule=module)
    focus = Mock(return_value=row)
    send = Mock()

    def drain():
        # Bound dispatch so a regression cannot hang this process.
        for unused in range(10):
            if queueHandler.eventQueue.empty():
                return
            queueHandler.flushQueue(queueHandler.eventQueue)
        check(queueHandler.eventQueue.empty(), 'Event queue did not settle')

    def last_index():
        return next(item.index for item in reversed(synth.sequences[-1]) if isinstance(item, IndexCommand))

    try:
        with patch.object(candidate.api, 'getFocusObject', focus), \
             patch.object(candidate, 'send', send), \
             patch.object(candidate.synthDriverHandler, 'getSynth', return_value=synth), \
             patch.object(managerModule, 'getSynth', return_value=synth), \
             patch.object(candidate, 'speak', side_effect=lambda seq: manager.speak(seq, Spri.NORMAL)), \
             patch.object(candidate, 'cancelSpeech', side_effect=manager.cancel), \
             patch.object(candidate.braille, 'handler') as brailleHandler, \
             patch.object(candidate.braille.input, 'handler') as brailleInputHandler, \
             patch.object(candidate.vision, 'handler') as visionHandler, \
             patch.object(core, 'requestPump'):
            config.conf['keyboard']['keyboardLayout'] = 'desktop'
            gesture = keyboardHandler.KeyboardInputGesture.fromName('NVDA+downArrow')
            check(module.getScript(gesture).__name__ == 'script_startContinuousReading', 'Desktop binding')
            config.conf['keyboard']['keyboardLayout'] = 'laptop'
            gesture = keyboardHandler.KeyboardInputGesture(gesture.modifiers, 0x41, 0, False)
            check(module.getScript(gesture).__name__ == 'script_startContinuousReading', 'Laptop binding')
            module.script_startContinuousReading(None)
            check(not send.called, 'Startup moved before speaking the current paragraph')
            check(any(isinstance(c, CallbackCommand) for c in manager._indexesToCallbacks.values()), 'Callback not owned by native manager')
            index = last_index()
            manager._onSynthDoneSpeaking(synth)
            manager._onSynthIndexReached(Synth(), index)
            drain()
            check(not send.called and module.continuousChatReading, 'Unowned synth event affected article')
            manager._onSynthIndexReached(synth, index)
            drain()
            check(send.call_count == 1, 'Native callback did not advance exactly once')
            timer = module._articleMoveTimer
            check(isinstance(timer, wx.CallLater), 'Not using native wx timer API')
            row2 = node(name='Fixture second paragraph', role=Role.LISTITEM, parent=host, appModule=module)
            focus.return_value = row2
            nextHandler = Mock()
            module.event_gainFocusMain(row2, nextHandler)
            check(not nextHandler.called, 'Duplicate standard focus announcement was not suppressed')
            brailleHandler.handleGainFocus.assert_called_once_with(row2)
            brailleInputHandler.handleGainFocus.assert_called_once_with(row2)
            visionHandler.handleGainFocus.assert_called_once_with(row2)
            check(not timer.IsRunning(), 'Movement timer remained active after focus acknowledgement')
            index2 = last_index()
            # A real modifier gesture is observed before NVDA queues cancelSpeech.
            ctrl = keyboardHandler.KeyboardInputGesture(set(), 0x11, 0, False)
            check(inputCore.decide_executeGesture.decide(gesture=ctrl) is True, 'Observer blocked Ctrl')
            manager._onSynthIndexReached(synth, index2)
            drain()
            check(send.call_count == 1 and not module.continuousChatReading, 'Ctrl allowed stale advance')
            module.script_startContinuousReading(None)
            stale = last_index()
            module.script_startContinuousReading(None)
            manager._onSynthIndexReached(synth, stale)
            drain()
            check(send.call_count == 1 and module.continuousChatReading, 'Stale native index hijacked restarted reading')
            module.terminate()
            check(module._readingSession is None, 'Termination retained reading authority')
            print('PASS: native bindings, manager callback/index ownership, wrong-synth rejection, focus handoff, wx timer cancellation, Ctrl observer and restart invalidation')
    finally:
        if module._readingInputRegistered:
            module.terminate()
        candidate.synthDriverHandler.synthIndexReached.unregister(manager._onSynthIndexReached)
        candidate.synthDriverHandler.synthDoneSpeaking.unregister(manager._onSynthDoneSpeaking)
        wxApp.Destroy()


if __name__ == '__main__':
    main()

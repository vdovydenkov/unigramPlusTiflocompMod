# Instant View regression tests

## Portable tests (standard library only)

The suite contains 44 tests, including the owned-focus non-speech notification regression.

From the repository root:

```sh
python -m unittest discover -s tests -v
python -OO -m unittest discover -s tests -v
```

The `test_*.py` fixtures execute AST-extracted production methods and the
production `UIAid` helper with invented object trees, a deterministic event
queue, mock speech callbacks and mock timers. They do not import the add-on,
register native input hooks, inject keys, access a user profile or require
Unigram. Assertions use `unittest` methods and remain active under `-OO`.

Coverage includes paragraph naming, bounded traversal, first-row startup,
owned paragraph completion, unrelated synth completions, duplicate focus
announcements, Ctrl/manual navigation cancellation, restart/unload ownership,
editor/other-list/synth rejection, input during validation, movement timeout,
observer failures/cleanup, legacy chat routing and native caret fallback.

## Shipped NVDA API contract (optional, isolated)

`native_api_contract.py` requires an ABI-compatible Python and an explicitly
supplied no-hook bootstrap. The bootstrap must initialize only private NVDA
configuration/import paths, import the candidate as the global `candidate`,
and return without starting NVDA, installing hooks or changing live profiles.
It receives the add-on source directory as its sole command-line argument.
Do not use the normal NVDA launcher as a bootstrap.

```sh
<compatible-python> tests/native_api_contract.py --bootstrap <isolated-bootstrap.py> --addon <addon-source-directory>
<compatible-python> -OO tests/native_api_contract.py --bootstrap <isolated-bootstrap.py> --addon <addon-source-directory>
```

This check executes the imported AppModule constructor, native gesture lookup,
the installed `SpeechManager`/`CallbackCommand` indexing and cancellation,
real extension-point decision dispatch, NVDA queue dispatch and native wx timer
creation/cancellation. Accessibility objects and the synth are fixtures;
`send` cannot inject keys. The public speech boundary is connected directly to
the private real manager, so this is not an audible synthesis test or a full
high-level speech preprocessing test. It creates only a private `wx.App`, not
a second NVDA instance, and stops its timer and registrations before exit.

## Reading lifecycle

- Instant View speaks the **current** paragraph with a trailing public
  `speech.commands.CallbackCommand` via `speech.speak`. There is no UpArrow,
  startup sleep, whole-article extraction or separate reader window.
- Only that paragraph's callback may queue a DownArrow. Session identity,
  paragraph identity, phase, current row/text, list, app-module instance and
  synth are revalidated before dispatch. Raw `synthDoneSpeaking` events are
  ignored for articles.
- A verified next article gainFocus speaks its name through a new owned
  sequence and suppresses the duplicate standard focus announcement. Duplicate
  events do not re-speak or advance. Movement waiting is a distinct phase with
  a two-second timeout; an unrelated synth completion cannot cancel that wait.
  Owned focus still updates braille output, braille input and vision using the
  three non-speech notifications in NVDAObject.event_gainFocus (NVDA 2026.3.3).
  The isolated contract checks dispatch to fixture handlers, not physical devices.
- The observational `inputCore.decide_executeGesture` handler always returns
  `True`. It invalidates ownership synchronously before NVDA's queued speech
  cancellation, including Ctrl and manual navigation. It does not subscribe to
  `speechCanceled`, because ordinary focus speech cancellation is not user
  cancellation. App focus loss, restart and termination also invalidate ownership.
- Registration is skipped in secure mode/on the secure desktop; failure to
  register disables automatic input and leaves native caret say-all available.
- Chat startup retains its original Message_item/Messages routing and Up/Down
  sequence. The legacy chat synth-completion mechanism remains separate, with
  queued-session and current-synth checks; this change does not redesign chat
  speech completion. `telegram.py` re-exports `unigram.py`, so ownership uses
  the app-module instance rather than one executable name.

API references reviewed against NVDA 2026.3.3's shipped library and matching
[release source](https://github.com/nvaccess/nvda/tree/release-2026.3.3/source):
`speech/commands.py`, `speech/manager.py`, `speech/speech.py`, `inputCore.py`,
`core.py`, `utils/security.py`, `keyboardHandler.py` and `appModuleHandler.py`.
The production integration uses public speech commands/extension points;
private manager methods are used only by the isolated contract test.

## Native keyboard/speech acceptance still required

Neither fixture suite establishes live Unigram UIA equality, overlay selection,
virtualization, event ordering, or audible output. Verify separately:

- Ordinary Up/Down announce paragraphs, nested list text and links.
- Desktop NVDA+Down and laptop NVDA+A read from the first/current row, including
  a one-row article, and advance in order without duplicated announcements.
- Ctrl, Escape, Tab, manual arrows, closing the article and switching windows
  stop automatic reading; an editor or unrelated window receives no follow-up
  arrow. A stalled move stops safely after the bounded timeout.
- Native chat reading and native caret say-all outside the article still work.

Only currently materialized UIA rows supply paragraph names. A stalled speech
callback (for example with speech disabled) never authorizes movement; the
next observed input invalidates the session.

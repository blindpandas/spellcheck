# Developing Spellcheck 2.0

Spellcheck 2.0 builds on [Blind Pandas ac4631d](https://github.com/blindpandas/spellcheck/tree/ac4631da60a7886418abcaf6d72f6f60ff26a267). Fawaz Abdul Rahman and Musharraf Omer created the original project. See [the changes since 1.1](CHANGELOG.md) and [distribution notices](NOTICE.md).

## Build and test

Use 64-bit Python 3.13 on Windows from the repository root. The runtime package includes the engine, bundled dictionaries, compiled translations and help. Building the package needs no compiler and no access to the dictionary service.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe tools/build.py
```

The build produces spellcheck-2.0.1.nvda-addon and spellcheck.pot. The archive check verifies paths, translated strings and placeholders, offline hashes, the x64 binary and Python syntax. Run with assertions enabled. [NV Access template 32582ba](https://github.com/nvaccess/addonTemplate/tree/32582baff23da77f42f89341ab44aa1092273948) supplies SCons, manifest generation and documentation. Gettext generation uses Babel and polib so the build works without system gettext. After editing translatable text, review and update the four PO catalogs. Keep placeholder names intact.

Optional integration tests require the matching [NVDA release source](https://github.com/nvaccess/nvda/tree/release-2026.3.3) and wxPython. The manifest test uses ConfigObj from an NVDA installation in Program Files. Never run these tests inside NVDA.

```powershell
git clone --depth 1 --branch release-2026.3.3 https://github.com/nvaccess/nvda.git .work/nvda
.venv\Scripts\python.exe -m pip install wxPython==4.2.4
.venv\Scripts\python.exe tests/manifest_check.py
.venv\Scripts\python.exe -X utf8 tests/windows_smoke.py
```

The manifest test extracts the NVDA parser from the checked-out release. The smoke test uses real Windows Edit and RichEdit controls, NVDA's guiHelper, a real wx event loop and the packaged DLL. It simulates the NVDA host, focus, clipboard and modal response. It does not drive the user's active screen reader.

## Architecture and boundaries

* review.py keeps immutable word occurrences and renders approved substitutions from slices of the original string. Indexes are Python offsets. Windows selection offsets are UTF-16 units. Never interchange them.
* __init__.py coordinates one command at a time. A cancellation token belongs to that command even after a lock or restart. The worker transfers the dictionary to the GUI only after a successful scan. The GUI queues its release after any pending suggestion lookup.
* keyboards.py separates the Windows input language from the keyboard handle. GlobalPlugin.spelling_language is shared by the check and report gestures. A settings draft is committed on Apply. The mapping shortcut captures the editor keyboard before opening its chooser.
* spellcheck_ui.py uses the same native list for errors and suggestions. The review keeps its own occurrence index and increments a request number when leaving suggestions. A late reply cannot replace the newly focused row.
* engine.py loads only the packaged x64 DLL and restricts dependency search to System32. The single worker serializes loading, scanning, suggestions and release. A future live checker can reuse word parsing and the provider independently of selection review. There is no typed-character hook in 2.0.
* language_dictionary.py stores trusted pairs under spellcheck_dictionaries/packages/revision/tag. Only fixed catalog paths are requested. HTTPS, no redirects, exact byte limits, SHA-256 checks and a native load check precede a directory rename. Old data and personal .dic and .exc files remain separate. Existing third-party dictionaries are not passed into the native parser unless they match a known pair. No UNC dictionary paths. Never log text, suggestions or personal entries.
* selection.py rejects protected input and checks control, process, foreground, focus, text, range, flags and size before EM_REPLACESEL. This is a whole-selection operation and can alter rich formatting. It requests undo and checks the resulting caret. Windows cannot make cross-process check and replacement atomic. Never retry a write blindly.
* webtext.py reads block boundaries on a private copy of NVDA's IA2 browser text range. Formatting changes and visual wrapping do not trigger breaks. If the optional provider hook fails or the text differs, keep the original range text. Convert line endings to CRLF only for the clipboard.
* Browser paste confirmation uses the existing review window. Never block the NVDA gesture handler on a second modal dialog. Keep the editor profile active and remember the choice only on Paste. Wait for key release and editor focus with scheduled callbacks. Recheck the focused window, editor ID, both IA2 endpoints and selected text before and after copying. Abort on changed clipboard text or unexpected modifiers. If the selection is still unchanged after Ctrl+V, offer manual copy. Never retry a sent paste or report verified success. Windows may retain clipboard history.
* spellcheck_ui.py uses real wx controls. The global plugin handles scripts, profile settings, lock events and cancellation. The language shortcut temporarily overrides profiles. No automatic detection of native checking, continuous checking or automatic correction yet.

## Selection and dictionary checks

1. Select the second of several repeated errors, ignore it and confirm the next surviving error has focus. Return from suggestions with Escape before a slow lookup completes.
2. With a disposable personal list, check that an excluded word cannot be added through either interface. Keep the exclusion file intact.
3. Switch between two identical selections while a check runs. Verify that native replacement requires the original range. Lock and unlock during a scan and verify that no stale speech or dialog appears.
4. With the pinned dictionaries checkout available, run `python -X utf8 tests/catalog_check.py` to verify every source pair and exercise the packaged engine. Set `SPELLCHECK_WORK` to the checkout's parent when it is outside .work.

## Keyboard checks

With default gestures, verify that NVDA+Alt+S cycles Sound Split modes, NVDA+Alt+F7 checks the selection and NVDA+Alt+Shift+S still reports the spelling language.

1. Set the profile to follow the keyboard and clear any temporary language. With English (UK) and a German layout, verify British English by default. Press NVDA+Alt+Shift+K and confirm German. Verify the announcement with NVDA+Alt+Shift+S and run a check with NVDA+Alt+F7.
2. Switch between US, UK, German and Arabic keyboards. Check that the mapped language follows the full input combination. Verify temporary language and fixed profile priority. Save NVDA configuration and restart to check persistence.
3. Check that the layout preference is directly after Spelling language on the main panel and survives an upgrade. With it enabled, test a matching layout and language, a mixed pair, an unsupported layout and an explicit mapping. Verify the spoken source in each case.
4. Open Keyboard language mappings before applying changes. Confirm the automatic rows reflect the pending checkbox. Test cancel and reset. Check the original application's keyboard when Windows uses a different input method per window. Confirm the correct profile is edited with an application trigger.

Keys use the two 16-bit components of the Windows input locale handle. The upper component is a device handle. Automatic inference is limited to recognizable standard layouts with a matching registry entry and supported locale. Variant layouts and IMEs may need explicit mappings. A changed Windows identifier may require reassignment. No keyboard is activated by Spellcheck.

## Review and dictionary manager checks

1. Review a selection with repeated errors in separate sentences. With NVDA object positions enabled and then disabled, check that the title gives the total and focus starts on the first error. Ignore a repeated word and check the new total with NVDA+T.
2. Press Ctrl+Shift+S from errors and suggestions. Verify the original sentence and unchanged focus. Check English and Arabic punctuation, line breaks and partial selections.
3. Choose German temporarily. Press NVDA+Alt+Shift+S before and after restoring the keyboard or profile. Reopen the chooser, press Down to hear German, cancel, save the configuration and restart NVDA. Verify the highlight persists and the temporary override expires.
4. Manage personal words in a disposable profile directory. Check add, duplicate, filter, Delete, cancel and confirm. Check the word again in the same and a different region. Personal words are shared by all profiles in the configuration directory.

## Language announcements

Check NVDA+Alt+Shift+L with a German dictionary, then return to an English keyboard layout. Confirm that the announcement names English and the keyboard. Repeat with a fixed profile language and verify that the profile takes precedence. The keyboard layout is resolved from the focused application when the override ends and again at check time.

## Language picker

The shortcut and Settings share a searchable wx dialog. The settings path also offers Follow keyboard language and confirmed removal. The search uses prefix matching on words in localized names, English names and locale tags. Exact codes take precedence. Download status is computed on a worker and cached by file metadata for display only. Checksums are always verified again before opening a dictionary or removing its downloaded files. The picker makes no network requests.

Check automatic focus in Search, continuous typing, result announcements, Down Arrow, Ctrl+F, Enter and Escape with a live NVDA. Verify the default profile language is unchanged on cancel. For removal tests use a disposable profile. A confirmed removal takes effect immediately across profiles. Verify that only the selected downloaded pair is removed and that personal words, legacy dictionaries and exclusions survive.

## Native dependencies and provenance

The packaged [Hunspell 1.7.6](https://github.com/hunspell/hunspell/tree/15faca15532b34db3106d50f162e5edc2503d6d6) DLL was built with Zig 0.14.1 on Windows x64. tools/build_engine.py enables the Windows UTF-8 path branch under libc++ in a temporary source copy. The build checks the DLL against SHA-256 59fd02d2d3a2634b98486b7d24dde722593ce5caf3f2ac58ea08929fcbd57027. Rebuilding can change binary metadata. After a deliberate rebuild, review the result before updating ENGINE_SHA256 in tools/build.py and this document.

The source ZIP already includes the pinned tree in native-source/hunspell. For a Git checkout, run `git -c core.autocrlf=true clone --depth 1 --branch v1.7.6 https://github.com/hunspell/hunspell.git .work/hunspell` on Windows. The source check includes line endings. Use a disposable working copy for a native rebuild because it replaces the packaged DLL. To use an existing Zig 0.14.1 installation, set SPELLCHECK_ZIG to the full path of zig.exe and skip the compiler installation.

```powershell
python -m pip install --target .work/compiler ziglang==0.14.1
python tools/build_engine.py
```

To regenerate the language catalog and six offline pairs, check out [LibreOffice dictionaries 79195b0](https://github.com/LibreOffice/dictionaries/tree/79195b017e6d70151337856c59e7d13d311d6630) in .work/dictionaries with core.autocrlf=false. Run python tools/catalog.py. Verify language tags, encodings, offline notices, source provenance and native load diagnostics before updating this pin. Of 99 pairs tested, es_UY and ta_IN gave rule-loading warnings and were excluded. The 97 catalog entries are regional variants as well as languages. There are 91 optional downloads. The 17 additional English aliases reuse GB or US. Zulu had no spelling pair. No dictionary license changes are implied.

## Assemble the local release

Run `python tools/release.py` from the repository root with the build dependencies installed and the Hunspell sources available. The script creates an installer, matching source ZIP, release notes and SHA-256 checksums in dist/spellcheck-2.0.1. It tests a freshly extracted source copy and compares both installer hashes before copying the files. It does not publish or install anything.

The optional environment variable SPELLCHECK_WORK sets the parent directory for external nvda, hunspell and dictionaries checkouts. Packaged native sources take precedence over the external checkout.

## Before public distribution

1. Test a separate portable NVDA 2026.3.3 and the oldest supported 2026.1 release, first with a fresh profile and then with a copy of a 1.1 profile. Verify install, restart, reload, disable, uninstall and profile switching. Confirm private files survive.
2. In Notepad and a plain Edit control check leading spaces, blank lines, emoji, Arabic, repeated mistakes, undo and changed focus. Check that native Ctrl+R leaves a non-text clipboard intact. In a browser, use a disposable draft with a typo before a paragraph break, bold text and a blank line. Test declining and accepting Ctrl+R and manually pasting Ctrl+C. Verify the destination and line breaks. In Word and Electron check copy fallback and read-only review. Try an empty selection and a test password field using dummy data.
3. Listen for position, suggestions, Ctrl+Shift+P, backtracking and cancellation. Check braille output, input gestures, scaling and keyboard-only operation. Lock during a check and confirm no stale output. Test slow or interrupted downloads and retry.
4. Confirm the repository URL and compatibility declarations. Publish the matching source ZIP and installer together with the release notes and checksums. See [NOTICE.md](NOTICE.md).
5. Follow the [Store submission guide](https://github.com/nvaccess/addon-datastore/blob/master/docs/submitters/submissionGuide.md) and [community translation setup](https://github.com/nvaccess/addonTemplate/blob/master/docs/l10n/addonAuthors.md). Use the community system for translation review. Do not commit credentials.

Development references include the [NVDA developer guide](https://github.com/nvaccess/nvda/blob/release-2026.3.3/projectDocs/dev/developerGuide/developerGuide.md), [community add-on guide](https://github.com/nvdaaddons/DevGuide/wiki/NVDA-Add-on-Development-Guide), [NVDA security utilities](https://github.com/nvaccess/nvda/blob/release-2026.3.3/source/utils/security.py), [EM_REPLACESEL](https://learn.microsoft.com/en-us/windows/win32/controls/em-replacesel), [hmdqr's fork](https://github.com/hmdqr/spellcheck) and [PR 11](https://github.com/blindpandas/spellcheck/pull/11).


# Spellcheck 2.0.1 for NVDA

Select text in an editor and press **NVDA+Alt+F7**. Spellcheck checks the selection locally and lets you review each spelling error before changing anything. It works even when an editor has no accessible spellchecker.

Spellcheck 2.0 requires NVDA 2026.1 or later on 64-bit Windows (x64). English and Arabic dictionaries are included. You can download dictionaries for other languages directly from Spellcheck.

## Install or upgrade

Open **spellcheck-2.0.1.nvda-addon** with NVDA running, confirm installation and restart NVDA when prompted. If upgrading from an earlier version, keep your NVDA configuration folder. Spellcheck reuses personal word lists and verified dictionaries. It may ask to download a fresh copy of an older dictionary.

## Review a selection

Spellcheck 1.x used a simulated NVDA menu. In version 2.0, errors and suggestions appear in a standard Windows dialog with a visible list and buttons.

1. Select the text you want to check and press **NVDA+Alt+F7**. If Spellcheck finds errors, the window title gives the total and focus moves to the first error.
2. Use **Left Arrow** and **Right Arrow** to move between errors. Press **Ctrl+Shift+S** to hear the surrounding text.
3. Press **Enter** or **Down Arrow** to open the suggestions. Then use **Up Arrow** and **Down Arrow** to browse them. Press **Enter** to accept a suggestion or **Escape** to return to the errors list without choosing one.
4. In either list, press **Ctrl+Shift+P** to have NVDA spell out the current word or suggestion. You can also use NVDA's review cursor to read the current navigator object character by character.
5. To undo a choice before applying it, return to that error and press **Backspace**. You can then choose a different correction or leave the word unchanged.
6. When you finish, press **Ctrl+R** to apply your changes, **Ctrl+C** to copy the corrected text or **Escape** from the errors list to cancel. You can also press **Tab** to move to **Apply**, **Copy** or **Cancel**, then press **Enter**.

### If the word is already correct

The last two options in the suggestions list let you keep the original spelling.

- **Ignore for this session** skips every exact match for that word in this review.
- **Add to dictionary** marks the word for your personal dictionary. Press **Ctrl+R** to save it so Spellcheck recognizes it in future checks.

For example, if Spellcheck flags a correctly spelled surname, choose **Add to dictionary** for the surname and press **Ctrl+R**. If you haven't accepted any corrections, the text in your editor stays exactly as it is.

### Apply or copy

**Apply (Ctrl+R)** saves the words you marked for your personal dictionary. In supported Windows Edit and RichEdit fields, it replaces your selection without changing your clipboard. Check the formatting afterward, especially if your selection included different fonts or styles.

**Copy (Ctrl+C)** copies the corrected text as plain text, including line breaks. Copying leaves the original text unchanged and does not save words to your personal dictionary. To paste manually, check that the original text is still selected, then press **Ctrl+V**.

### Hear the surrounding text

Press **Ctrl+Shift+S** in either list to hear the original sentence containing the error. Spellcheck reads only within your selection, up to 300 characters on each side of the error. It uses punctuation and line breaks to find sentence boundaries, so an abbreviation may shorten what you hear.

## Spellcheck in a browser

Select text in a web editor, press **NVDA+Alt+F7** and review the suggestions as you would in any other application. When you press **Ctrl+R** or choose **Apply**, Spellcheck tries to paste your corrections over the selection because it can't replace the text directly in a browser.

In supported fields, the review window asks you to confirm. Choosing **Paste** replaces your clipboard contents with the corrected plain text and leaves it there after pasting. Press **Escape** or choose **Back to review** to return to your corrections without pasting.

To skip the prompt on future checks, select **Don't ask again in this profile** and choose **Paste**. This applies across websites that use the same NVDA profile. To turn the prompt back on, enable **Ask before pasting corrections in a browser** under **NVDA Settings → Spellcheck**.

Pasting usually worked in our tests, but results varied between websites, even in the same browser. Plain text can lose formatting, links and images, so check the result before sending or posting.

**If pasting is unavailable or the original text hasn't changed**, paste manually. Press **Ctrl+C** in the review window to copy your corrections. If the window closed after you chose **Paste**, the corrections are already on your clipboard. Make sure the original text is still selected, then press **Ctrl+V**.

If you run into a problem, please [tell us about it on GitHub](https://github.com/blindpandas/spellcheck/issues). Include the website, browser, NVDA version and what happened. Leave out private text. Your feedback helps us improve browser support in future updates.

## Spellcheck language

- **NVDA+Alt+Shift+S** reports the current spelling language without changing it.
- **NVDA+Alt+Shift+L** lets you choose a temporary language. Press it again to go back to following your keyboard. If you set a fixed language in NVDA Settings, Spellcheck returns to that language instead. Restarting NVDA also clears the temporary choice.
- **NVDA+Alt+Shift+K** lets you assign a spelling language to the current combination of Windows input language and keyboard layout.

You can change the four shortcuts that start with **NVDA+Alt** under **NVDA Preferences → Input Gestures → Spellcheck**. If the review window is open, finish or cancel the review first.

### Find and download language dictionaries

Type a name or language code at your own pace. For example, **eng** filters English variants, **eng us** finds US English and **de-DE** finds German (Germany). Search accepts localized names and English names where available. After a short pause, NVDA announces the number of matches and the highlighted result.

Press **Down Arrow** to browse results or **Enter** to accept the highlighted result directly. **Ctrl+F** returns to Search and selects your query. Press **Backspace** to clear it. **Escape** cancels.

When you reopen the list with **NVDA+Alt+Shift+L**, your last choice is highlighted. When you open **Spelling language** in NVDA Settings, the list highlights the language set for the current NVDA profile, or **Follow keyboard language** if you use automatic detection.

Downloaded dictionaries appear first, followed by verified older dictionaries, included dictionaries and languages that need a download. On first use, confirm the download if prompted. If a check was interrupted by a download, select your text and run Spellcheck again.

To remove a download, go to **NVDA Settings → Spellcheck → Spelling language**. Select a downloaded dictionary, press **Tab** to reach **Remove downloaded dictionary** and confirm. The download is removed immediately. Your personal words are kept. Older files and included dictionaries cannot be removed here.

### Keyboard detection and profiles

By default, Spellcheck follows the Windows input language. Under **NVDA Settings → Spellcheck**, you can choose a fixed spelling language or leave **Follow keyboard language** selected. You can also turn sounds on or off. NVDA configuration profiles can apply different settings in different applications.

Windows sometimes pairs one input language with a different layout. For example, English (UK) may use a German layout. Enable **Prefer recognized keyboard layouts over input languages** on the main Spellcheck panel to follow the layout. If Spellcheck cannot identify a supported dictionary from the layout, it tries the input language. If both are inconclusive, it asks you to choose.

### Assign a dictionary to one keyboard

1. Switch to the keyboard layout you want to use in your editor and press **NVDA+Alt+Shift+K**.
2. Press **Down Arrow** to hear the highlighted dictionary or search for another one. Press **Enter** to confirm. To remove an assignment, select **Automatic detection** at the top.
3. Press **NVDA+Alt+Shift+S** in your editor to verify the result.

To manage several keyboards, open **NVDA Settings → Spellcheck → Keyboard language mappings**. Press **Enter** on a keyboard to choose its dictionary. **Use automatic detection** clears its mapping. Confirm the dialog and apply Settings.

A temporary language takes priority over a fixed profile language, followed by a keyboard mapping and automatic detection. The keyboard shortcut updates the active NVDA profile immediately. Mappings follow NVDA's configuration saving preferences and leave Windows settings unchanged.

## Personal dictionaries

Open **NVDA Settings → Spellcheck → Manage personal dictionary**. Choose the exact language and region. You can manage words without changing the active spelling language or downloading a dictionary.

- Type part of a word to filter the list. Search ignores case. Press **Down Arrow** to browse or **Ctrl+F** to return to Search.
- Type one whole word of up to 128 characters and activate **Add word**.
- Press **Delete** in the list or activate **Remove word** and confirm. Press **Escape** to close the manager.

Manager changes are saved immediately for all profiles, even if you cancel Settings. They take effect on the next check. Word lists are UTF-8 files in **spellcheck_dictionaries** under the NVDA configuration folder. Existing exclusions in **.exc** files take priority.

## Privacy and limits

Spellcheck checks selected text on your computer. It does not monitor typing or send text or personal words to a server. Optional dictionary downloads contact LibreOffice's repository on GitHub, revealing the requested dictionary and your network address to the host.

Protected fields and locked screens are excluded. Select up to 250,000 characters and review up to 5,000 errors at a time. Use smaller sections for longer documents. For words longer than 128 characters, the review shows and reads the beginning and end with an ellipsis in between. The original text stays intact.

## What's new

### Version 2.0.1

- Press **NVDA+Alt+F7** to check selected text. This frees **NVDA+Alt+S** for NVDA’s Sound Split command. The three language shortcuts are unchanged.

### Version 2.0

- Spellcheck now works with 64-bit NVDA, starting with NVDA 2026.1.
- The new review window shows the total number of errors and lets you use NVDA's review cursor to inspect errors and suggestions.
- Press **Ctrl+Shift+S** to hear an error in context or **Ctrl+Shift+P** to spell out a word or suggestion.
- Correct individual occurrences of a word while preserving the spaces and line breaks around them.
- Find dictionaries by language name or code, see which ones are already available and remove downloaded dictionaries.
- Press **NVDA+Alt+Shift+S** to hear the active spelling language. You can also assign dictionaries to keyboard layouts and choose a different spelling language for each NVDA profile.
- Add, find and remove personal words in NVDA Settings.

## Authors and support

Fawaz Abdul Rahman and Musharraf Omer created Spellcheck. Thanks to the Blind Pandas team, Quin and all our contributors. We especially appreciate hmdqr's work on preserving whitespace and spelling words aloud.

We thank everyone who has translated, reviewed or updated Spellcheck's interface and documentation.

[Report a problem](https://github.com/blindpandas/spellcheck/issues). Include your NVDA version, application and steps to reproduce it. Please leave out private text.

Spellcheck is distributed under the GNU General Public License version 2. The package includes license notices for Hunspell, dictionaries and other components.

<!-- Updated for Spellcheck 2.0.1 on 2026-12-29. -->

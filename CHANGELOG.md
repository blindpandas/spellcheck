# Spellcheck 2.0.1

Select text and press **NVDA+Alt+F7** to check spelling. Spellcheck no longer takes over **NVDA+Alt+S**, so you can use it to cycle through NVDA’s Sound Split modes. Thanks to Joseph for reporting the conflict.

The language shortcuts and review commands are unchanged. You can customize the default shortcuts under **NVDA Preferences → Input Gestures → Spellcheck**.

## Previously in 2.0.0

- A standard Windows dialog replaces the simulated menu from version 1.x. It shows the error count and lets you inspect errors and suggestions with NVDA's review cursor.
- Press **Enter** or **Down Arrow** for suggestions, **Ctrl+Shift+S** to hear the surrounding text and **Ctrl+Shift+P** to spell out a word or suggestion.
- Correct individual occurrences while preserving untouched whitespace and punctuation. Apply in supported editors with **Ctrl+R** or copy corrected text with **Ctrl+C**.
- Recover paragraph breaks in supported browser editors. By default, **Ctrl+R** asks before replacing your clipboard and requesting a plain-text paste. You can turn the prompt off for each NVDA profile. Check the result before sending.
- Search dictionaries by name or code, see which ones are available locally and remove optional downloads. English and Arabic are included.
- Use **NVDA+Alt+Shift+S** to hear the active language, **NVDA+Alt+Shift+L** for a temporary language or **NVDA+Alt+Shift+K** to assign a keyboard. Choose profile defaults and layout detection in NVDA Settings.
- Add, search and remove personal words in Settings. Existing personal dictionaries and exclusion lists are retained.
- Use the interface and help in English, Arabic, Persian, Spanish or Turkish.

## Upgrading

Requires NVDA 2026.1 or later on Windows x64. Open **spellcheck-2.0.1.nvda-addon**, confirm and restart NVDA. Older dictionaries may need to be downloaded again. The add-on asks first. Direct replacement depends on editor support and may change rich formatting. Copying puts plain text on the clipboard and leaves pending personal words unsaved.

## Project history

Fawaz Abdul Rahman and Musharraf Omer created the original Blind Pandas add-on. The 2.0 update replaces the former Enchant integration and simulated menus with a local Hunspell engine and native controls. The 2.0 source changes were prepared on 27 December 2026. The add-on remains under GNU GPL version 2. Third-party notices and the native build instructions accompany the source.

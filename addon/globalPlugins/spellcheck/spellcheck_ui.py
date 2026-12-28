# Copyright (c) 2021 Blind Pandas Team
# Modified for Spellcheck 2.0 on 2026-12-27. GNU GPL version 2. See COPYING.txt.
"""Standard, accessible Windows controls. No fake focus events or keyboard capture."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import addonHandler
import config
import gui
import languageHandler
import NVDAState
import speech
import ui
import wx
from gui import guiHelper
from gui.settingsDialogs import SettingsPanel
from logHandler import log
from nvwave import playWaveFile
from utils.security import post_sessionLockStateChanged

from . import keyboards
from . import language_dictionary as store
from .languages import Choice, choices, normalize, search
from .review import MAX_WORD_LENGTH, normalized, valid_suggestion, words
from .selection import blocked

addonHandler.initTranslation()


def sound(name):
	"""Optional feedback must never prevent an edit or a review from completing."""
	if config.conf["spellcheck"]["sounds"] and not blocked():
		try:
			playWaveFile(str(Path(__file__).parent / "sounds" / (name + ".wav")))
		except (OSError, RuntimeError):
			log.debug("Spellcheck sound unavailable")


def label(tag):
	return f"{languageHandler.getLanguageDescription(tag) or tag} ({tag})"


def dictionary_root():
	return Path(NVDAState.WritePaths.configDir) / "spellcheck_dictionaries"


class SpellcheckSettings(SettingsPanel):
	"""Keep profile edits pending until Apply. Personal words are saved independently."""

	title = _("Spellcheck")

	def makeSettings(self, settingsSizer):
		"""Stage profile preferences separately from immediate personal word and download changes."""
		options = config.conf["spellcheck"]
		helper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		self.language = options["language"] if options["language"] in store.TAGS else ""
		self.lang = helper.addItem(wx.Button(self, label=self.button_label()))
		self.lang.Bind(wx.EVT_BUTTON, self.pick)
		self.mappings = keyboards.parse(options["keyboardMappings"])
		self.prefer_layout = helper.addItem(
			wx.CheckBox(self, label=_("&Prefer recognized keyboard layouts over input languages"))
		)
		self.prefer_layout.SetValue(options["preferLayout"])
		self.keyboards = helper.addItem(wx.Button(self, label=_("&Keyboard language mappings…")))
		self.keyboards.Bind(wx.EVT_BUTTON, self.map_keyboards)
		self.manage = helper.addItem(wx.Button(self, label=_("&Manage personal dictionary…")))
		self.manage.Enable(NVDAState.shouldWriteToDisk() and not blocked())
		self.manage.Bind(wx.EVT_BUTTON, self.manage_words)
		self.confirm_browser = helper.addItem(
			wx.CheckBox(self, label=_("Ask before pasting corrections in a &browser"))
		)
		self.confirm_browser.SetValue(options["confirmBrowserPaste"])
		self.sounds = helper.addItem(
			wx.CheckBox(self, label=_("Play &sounds when opening review and replacing text"))
		)
		self.sounds.SetValue(options["sounds"])

	def button_label(self):
		# Translators: Opens a searchable language list for the active NVDA profile.
		return (
			_("Spelling &language")
			+ " — "
			+ (label(self.language) if self.language else _("Follow keyboard language"))
			+ "…"
		)

	def pick(self, event):
		tag = choose_language(self, self.language, profile=True)
		if tag is not None:
			self.language = tag
			self.lang.SetLabel(self.button_label())
			self.Layout()

	def map_keyboards(self, event):
		"""Preview the unsaved checkbox value and accept only a confirmed mapping draft."""
		if blocked():
			return
		with KeyboardDialog(self, self.mappings, self.prefer_layout.GetValue()) as dialog:
			if gui.displayDialogAsModal(dialog) == wx.ID_OK and not blocked():
				self.mappings = dialog.mappings

	def manage_words(self, event):
		"""Edit the chosen locale independently of downloads and active spelling language."""
		if blocked() or not NVDAState.shouldWriteToDisk():
			return
		tag = choose_language(self, self.language or config.conf["spellcheck"]["lastLanguage"])
		if not tag or blocked() or not NVDAState.shouldWriteToDisk():
			return
		try:
			with PersonalDialog(self, tag, dictionary_root()) as dialog:
				post_sessionLockStateChanged.register(dialog.lock_changed)
				try:
					gui.displayDialogAsModal(dialog)
				finally:
					dialog.stop_announcement()
					post_sessionLockStateChanged.unregister(dialog.lock_changed)
		except (OSError, ValueError):
			ui.message(_("Could not read the dictionary."))

	def onSave(self):
		"""Commit to the profile currently being edited by NVDA."""
		options = config.conf["spellcheck"]
		options["language"] = self.language
		options["keyboardMappings"] = keyboards.serialize(self.mappings)
		options["preferLayout"] = self.prefer_layout.GetValue()
		options["confirmBrowserPaste"] = self.confirm_browser.GetValue()
		options["sounds"] = self.sounds.GetValue()


def keyboard_label(key):
	"""Show both components so two layouts sharing an input language are distinguishable."""
	language = keyboards.locale(key[4:], languageHandler.windowsLCIDToLocaleName)
	name = (languageHandler.getLanguageDescription(language) or language) if language else key[4:]
	layout = keyboards.layout_name(key[:4]) or key[:4]
	return f"{name} — {layout}"


class KeyboardDialog(wx.Dialog):
	"""Edit a draft for the current NVDA settings profile."""

	def __init__(self, parent, mappings, prefer_layout):
		super().__init__(parent, title=_("Keyboard language mappings"))
		self.mappings = mappings.copy()
		self.prefer_layout = prefer_layout
		try:
			self.keys = keyboards.loaded()
		except OSError:
			self.keys = []
		self.loaded = set(self.keys)
		self.keys.extend(sorted(self.mappings.keys() - self.loaded))
		layout = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, sizer=layout)
		help_text = helper.addItem(
			wx.StaticText(
				self,
				label=_(
					"Mappings apply when following the keyboard. Temporary and fixed profile languages take priority."
				),
			)
		)
		help_text.Wrap(self.FromDIP(480))
		self.items = helper.addLabeledControl(_("&Keyboards"), wx.ListBox, size=self.FromDIP((480, 155)))
		self.change = helper.addItem(wx.Button(self, label=_("&Choose spelling language…")))
		self.reset = helper.addItem(wx.Button(self, label=_("&Use automatic detection")))
		self.change.Bind(wx.EVT_BUTTON, self.choose)
		self.reset.Bind(wx.EVT_BUTTON, self.clear)
		self.items.Bind(wx.EVT_LISTBOX, self.selected)
		self.items.Bind(wx.EVT_LISTBOX_DCLICK, self.choose)
		self.Bind(wx.EVT_CHAR_HOOK, self.key)
		layout.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.TOP, self.FromDIP(12))
		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(layout, 1, wx.EXPAND | wx.ALL, self.FromDIP(16))
		self.refresh_rows()
		self.SetSizerAndFit(outer)
		self.CentreOnParent()
		self.items.SetFocus()

	def row(self, key):
		"""Explain the effective automatic choice or a saved exception, including unloaded inputs."""
		tag, source = keyboards.resolve(
			key, self.mappings, self.prefer_layout, languageHandler.windowsLCIDToLocaleName
		)
		parts = [keyboard_label(key)]
		if key not in self.loaded:
			parts.append(_("Not loaded"))
		parts.append(_("Mapped") if source == "mapping" else _("Automatic"))
		parts.append(label(tag) if tag else _("Ask when checking"))
		return " — ".join(parts)

	def refresh_rows(self):
		"""Rebuild descriptions while keeping the same keyboard selected."""
		index = max(0, self.items.GetSelection())
		self.items.Set([self.row(key) for key in self.keys])
		if self.keys:
			self.items.SetSelection(index)
		self.selected()

	def current(self):
		index = self.items.GetSelection()
		return self.keys[index] if index >= 0 else None

	def selected(self, event=None):
		key = self.current()
		self.change.Enable(key in self.loaded)
		self.reset.Enable(key in self.mappings)

	def choose(self, event=None):
		"""Cancel preserves a mapping. The empty automatic choice explicitly removes it."""
		key = self.current()
		if key not in self.loaded or blocked():
			return
		tag = choose_language(self, self.mappings.get(key, ""), keyboard=key)
		if tag is None or blocked():
			return
		if tag:
			self.mappings[key] = tag
			self.refresh_rows()
			self.items.SetFocus()
		else:
			self.clear()

	def clear(self, event=None):
		self.mappings.pop(self.current(), None)
		self.refresh_rows()
		self.items.SetFocus()

	def key(self, event):
		"""Enter on a keyboard edits its mapping instead of accepting the whole dialog."""
		if blocked():
			self.EndModal(wx.ID_CANCEL)
		elif (
			self.items.HasFocus()
			and not event.GetModifiers()
			and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
		):
			self.choose()
		else:
			event.Skip()


class SearchDialog(wx.Dialog):
	"""Announce filtered results after typing pauses, only while search has focus."""

	# Keep the editor's application profile active when the chooser takes focus.
	shouldSuspendConfigProfileTriggers = True
	announcement = None

	def lock_changed(self, isNowLocked):
		if isNowLocked and self.IsModal():
			self.EndModal(wx.ID_CANCEL)

	def stop_announcement(self):
		if self.announcement is not None:
			self.announcement.Stop()
			self.announcement = None

	def announce(self):
		"""Skip pending speech if focus moved to the list or the user closed the dialog."""
		if self and self.IsShown() and self.query.HasFocus() and not blocked():
			first = self.results.GetStringSelection()
			ui.message(self.summary.GetLabel() + (", " + first if first else ""))


class LanguageDialog(SearchDialog):
	"""A real edit control keeps the entire query, regardless of typing speed."""

	def __init__(self, parent, current, root, *, profile=False, keyboard=None):
		super().__init__(
			parent, title=_("Choose Spellcheck Language"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER
		)
		self.root = root
		self.keyboard = keyboard
		if keyboard:
			self.SetTitle(_("Choose Spellcheck Language") + " — " + keyboard_label(keyboard))
			if not current and keyboard[:4] != keyboard[4:]:
				# Offer a recognized alternate layout for confirmation, without applying it.
				suggestion, source = keyboards.resolve(
					keyboard, {}, True, languageHandler.windowsLCIDToLocaleName
				)
				if source == "layout":
					current = suggestion
		self.current = current
		self.profile = profile
		self.matches = []
		self.entries = []
		self.pending = None
		self.status_text = {
			store.Status.DOWNLOADED: _("Downloaded"),
			store.Status.LEGACY: _("Available locally"),
			store.Status.BUNDLED: _("Included"),
			store.Status.DOWNLOAD: _("Download required"),
			store.Status.DAMAGED: _("Reinstall Spellcheck"),
		}
		layout = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, sizer=layout)
		self.query = helper.addLabeledControl(
			_("Search by language or &code"), wx.TextCtrl, size=self.FromDIP((430, -1))
		)
		self.results = helper.addLabeledControl(_("&Languages"), wx.ListBox, size=self.FromDIP((430, 235)))
		self.summary = helper.addItem(wx.StaticText(self, label=_("Checking dictionaries…")))
		self.remove = None
		if self.profile and NVDAState.shouldWriteToDisk():
			self.remove = helper.addItem(wx.Button(self, label=_("&Remove downloaded dictionary…")))
			self.remove.Disable()
			self.remove.Bind(wx.EVT_BUTTON, self.confirm_removal)
		layout.Add(self.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.TOP, self.FromDIP(12))
		self.ok = self.FindWindowById(wx.ID_OK, self)
		self.ok.Disable()
		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(layout, 1, wx.EXPAND | wx.ALL, self.FromDIP(16))
		self.SetSizerAndFit(outer)
		self.CentreOnScreen()
		self.query.Bind(wx.EVT_TEXT, self.filter)
		self.results.Bind(wx.EVT_LISTBOX, self.selected)
		self.results.Bind(wx.EVT_LISTBOX_DCLICK, self.accept)
		self.Bind(wx.EVT_BUTTON, self.accept, id=wx.ID_OK)
		self.Bind(wx.EVT_CHAR_HOOK, self.key)
		self.timer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self.poll, self.timer)
		self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Spellcheck languages")
		self.load()
		self.query.SetFocus()

	def load(self):
		"""Read the catalog on a worker so the user can start typing immediately."""
		self.pending = self.worker.submit(store.inventory, self.root)
		self.timer.Start(35)

	def poll(self, event):
		"""Consume a completed inventory on the GUI thread without blocking the message loop."""
		if blocked():
			self.EndModal(wx.ID_CANCEL)
			return
		if not self.pending.done():
			return
		self.timer.Stop()
		try:
			inventory = self.pending.result()
		except OSError:
			self.summary.SetLabel(_("Could not read the dictionary."))
			ui.message(self.summary.GetLabel())
			return
		self.set_entries(inventory)

	def set_entries(self, inventory):
		"""Only settings and mapping dialogs can return to an automatic language."""
		self.entries = choices(
			languageHandler.getLanguageDescription,
			languageHandler.englishLanguageNameFromNVDALocale,
			inventory,
		)
		if self.profile or self.keyboard:
			name = _("Automatic detection") if self.keyboard else _("Follow keyboard language")
			self.entries.insert(0, Choice("", name, None, tuple(normalize(name))))
		self.filter()

	def close_worker(self):
		"""Stop callbacks before wx destroys the controls, even when inventory is still running."""
		self.timer.Stop()
		self.stop_announcement()
		self.worker.shutdown(wait=False, cancel_futures=True)

	def row(self, entry):
		if entry.status is None:
			return entry.name
		name = entry.name if entry.name == entry.tag else f"{entry.name} ({entry.tag})"
		return name + " — " + self.status_text[entry.status]

	def filter(self, event=None):
		"""Restore the saved highlight only for an empty query. Search results take priority."""
		if not self.entries:
			return
		self.stop_announcement()
		value = self.query.GetValue()
		self.matches = search(self.entries, value)
		self.results.Set([self.row(e) for e in self.matches])
		if self.matches:
			i = 0
			if not value.strip() and self.current:
				i = next((i for i, e in enumerate(self.matches) if e.tag == self.current), 0)
			self.results.SetSelection(i)
			# Translators: Number of entries matching the search field.
			message = _("Matches: {count}").format(count=len(self.matches))
		else:
			message = _("No matching languages")
		self.summary.SetLabel(message)
		self.selected()
		if value or event or self.keyboard:
			self.announcement = wx.CallLater(300, self.announce)

	def selection(self):
		index = self.results.GetSelection()
		return self.matches[index] if 0 <= index < len(self.matches) else None

	def selected(self, event=None):
		"""Allow removal only for a verified download owned by this add-on."""
		entry = self.selection()
		self.ok.Enable(entry is not None and entry.status != store.Status.DAMAGED)
		if self.remove:
			self.remove.Enable(entry is not None and entry.status == store.Status.DOWNLOADED)

	def accept(self, event=None):
		if self.ok.IsEnabled() and self.selection() and not blocked():
			self.EndModal(wx.ID_OK)

	def key(self, event):
		"""Let the edit control collect the full search string before moving to native list navigation."""
		key = event.GetKeyCode()
		mods = event.GetModifiers()
		if blocked():
			self.EndModal(wx.ID_CANCEL)
		elif mods == wx.MOD_CONTROL and key == ord("F"):
			self.query.SetFocus()
			self.query.SelectAll()
		elif mods:
			event.Skip()
		elif key == wx.WXK_DOWN and self.query.HasFocus():
			self.stop_announcement()
			if self.matches:
				self.results.SetFocus()
			else:
				ui.message(self.summary.GetLabel())
		elif key == wx.WXK_UP and self.results.HasFocus() and self.results.GetSelection() == 0:
			self.query.SetFocus()
			self.query.SetInsertionPointEnd()
		elif key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and (
			self.query.HasFocus() or self.results.HasFocus()
		):
			self.accept()
		else:
			event.Skip()

	def confirm_removal(self, event):
		"""Verify the download, then refresh the picker without discarding the user's query."""
		entry = self.selection()
		if (
			not entry
			or entry.status != store.Status.DOWNLOADED
			or blocked()
			or not NVDAState.shouldWriteToDisk()
		):
			return
		# Translators: This operation only removes the downloaded files for one language.
		prompt = _("Remove the {lang} download now? Personal words will be kept.").format(
			lang=label(entry.tag)
		)
		with wx.MessageDialog(
			self, prompt, _("Spellcheck"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION
		) as dialog:
			if dialog.ShowModal() != wx.ID_YES or blocked() or not NVDAState.shouldWriteToDisk():
				return
		try:
			store.remove_download(self.root, entry.tag)
		except (OSError, ValueError):
			ui.message(_("Could not remove the dictionary."))
			return
		self.stop_announcement()
		self.entries = []
		self.matches = []
		self.results.Clear()
		self.selected()
		self.query.SetFocus()
		self.summary.SetLabel(_("Checking dictionaries…"))
		self.load()
		ui.message(_("Dictionary removed."))


def choose_language(parent=None, current=None, *, profile=False, keyboard=None):
	"""Return a tag, an empty string for automatic mode, or None on cancellation."""
	if blocked():
		return None
	with LanguageDialog(parent, current, dictionary_root(), profile=profile, keyboard=keyboard) as dialog:
		post_sessionLockStateChanged.register(dialog.lock_changed)
		try:
			if gui.displayDialogAsModal(dialog) == wx.ID_OK and not blocked():
				return dialog.selection().tag
		finally:
			post_sessionLockStateChanged.unregister(dialog.lock_changed)
			dialog.close_worker()
	return None


class PersonalDialog(SearchDialog):
	"""Edit the selected locale's personal list without installing a dictionary."""

	def __init__(self, parent, tag, root):
		self.tag = tag
		self.path = store.personal(root, tag)
		self.entries = store.read_words(self.path)
		super().__init__(parent, title=_("Personal dictionary") + " — " + label(tag))
		layout = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, sizer=layout)
		helper.addItem(wx.StaticText(self, label=_("Changes are saved immediately for all profiles.")))
		self.query = helper.addLabeledControl(
			_("&Search or type a new word"), wx.TextCtrl, size=self.FromDIP((400, -1))
		)
		self.results = helper.addLabeledControl(_("&Words"), wx.ListBox, size=self.FromDIP((400, 200)))
		self.summary = helper.addItem(wx.StaticText(self))
		self.add_button = helper.addItem(wx.Button(self, label=_("&Add word")))
		self.remove_button = helper.addItem(wx.Button(self, label=_("&Remove word…")))
		helper.addItem(wx.Button(self, wx.ID_CLOSE)).Bind(wx.EVT_BUTTON, self.close_dialog)
		self.query.Bind(wx.EVT_TEXT, self.filter)
		self.add_button.Bind(wx.EVT_BUTTON, self.add)
		self.remove_button.Bind(wx.EVT_BUTTON, self.remove)
		self.Bind(wx.EVT_CHAR_HOOK, self.key)
		self.filter()
		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(layout, 1, wx.EXPAND | wx.ALL, self.FromDIP(16))
		self.SetSizerAndFit(outer)
		self.CentreOnParent()
		self.query.SetFocus()

	def close_dialog(self, event=None):
		if self.IsModal():
			self.EndModal(wx.ID_CANCEL)

	def filter(self, event=None):
		"""Match without case distinctions but retain original spelling for exact deletion."""
		self.stop_announcement()
		query = normalized(self.query.GetValue().strip())
		key = query.casefold()
		matches = sorted({w for w in self.entries if w and key in normalized(w).casefold()}, key=str.casefold)
		self.results.Set(matches)
		if matches:
			self.results.SetSelection(next((i for i, w in enumerate(matches) if normalized(w) == query), 0))
		self.remove_button.Enable(bool(matches))
		self.add_button.Enable(bool(query))
		self.summary.SetLabel(_("Matches: {count}").format(count=len(matches)))
		if event is not None:
			self.announcement = wx.CallLater(300, self.announce)

	def add(self, event=None):
		"""Accept only a single token the spelling engine can encounter during review."""
		self.stop_announcement()
		if blocked() or not NVDAState.shouldWriteToDisk():
			return
		word = normalized(self.query.GetValue().strip())
		token = next(words(word), None) if len(word) <= MAX_WORD_LENGTH else None
		if not token or token.text != word:
			ui.message(_("Enter one word of up to 128 characters."))
			self.query.SetFocus()
			return
		try:
			added = store.save_words(self.path.parent, self.tag, {word})
			self.entries = store.read_words(self.path)
		except store.ExcludedWord:
			ui.message(_("This word is on the exclusion list."))
			return
		except (OSError, ValueError):
			ui.message(_("Personal words could not be saved."))
			return
		self.filter()
		self.query.SetFocus()
		self.query.SelectAll()
		ui.message(_("Added to personal dictionary") if added else _("Word already in personal dictionary"))

	def remove(self, event=None):
		"""Confirm the exact word and preserve a nearby list position after removal."""
		if blocked() or not NVDAState.shouldWriteToDisk() or self.results.GetSelection() == wx.NOT_FOUND:
			return
		word = self.results.GetStringSelection()
		index = self.results.GetSelection()
		prompt = _("Remove {word} from the personal dictionary?").format(word=word)
		with wx.MessageDialog(
			self, prompt, _("Personal dictionary"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION
		) as dialog:
			if dialog.ShowModal() != wx.ID_YES or blocked() or not NVDAState.shouldWriteToDisk():
				return
		try:
			store.remove_word(self.path.parent, self.tag, word)
			self.entries = store.read_words(self.path)
		except (OSError, ValueError):
			ui.message(_("Personal words could not be saved."))
			return
		self.filter()
		if self.results.GetCount():
			self.results.SetSelection(min(index, self.results.GetCount() - 1))
			self.results.SetFocus()
		else:
			self.query.SetFocus()
			self.query.SelectAll()
		ui.message(_("Word removed."))

	def key(self, event):
		"""Delete removes a word only in the list. In search it remains a normal editing key."""
		key = event.GetKeyCode()
		mods = event.GetModifiers()
		if blocked() or (not mods and key == wx.WXK_ESCAPE):
			self.close_dialog()
		elif mods == wx.MOD_CONTROL and key == ord("F"):
			self.query.SetFocus()
			self.query.SelectAll()
		elif not mods and key == wx.WXK_DOWN and self.query.HasFocus():
			self.stop_announcement()
			if self.results.GetCount():
				self.results.SetFocus()
			else:
				ui.message(self.summary.GetLabel())
		elif not mods and key == wx.WXK_DELETE and self.results.HasFocus():
			self.remove()
		else:
			event.Skip()


def review_title(count, tag):
	# The window title is announced on entry without interrupting the focused list item.
	title = (
		_("One spelling error in the selected text")
		if count == 1
		else _("{count} spelling errors in the selected text").format(count=count)
	)
	return title + " — " + label(tag)


class ReviewDialog(wx.Dialog):
	"""One native list switches between errors and suggestions without moving NVDA focus."""

	# Keep the editor's NVDA profile active while reviewing and remembering a choice.
	shouldSuspendConfigProfileTriggers = True

	def __init__(self, review, tag, suggest, can_replace, *, browser=False):
		super().__init__(
			None,
			title=review_title(len(review.errors), tag),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		self.review = review
		self.tag = tag
		self.suggest = suggest
		self.can_replace = can_replace
		self.browser = browser
		self.confirming = False
		self.ask_before_paste = browser and config.conf["spellcheck"]["confirmBrowserPaste"]
		self.index = 0
		self.suggestions = None
		self.request = 0
		self.result = None
		layout = wx.BoxSizer(wx.VERTICAL)
		self.review_layout = layout
		helper = guiHelper.BoxSizerHelper(self, sizer=layout)
		self.heading = wx.StaticText(self, label=_("Spelling Errors"))
		layout.Add(self.heading, 0, wx.BOTTOM, self.FromDIP(6))
		self.items = wx.ListBox(
			self,
			choices=[self.description(w) for w in review.errors],
			size=self.FromDIP((430, 180)),
		)
		layout.Add(self.items, 1, wx.EXPAND | wx.BOTTOM, self.FromDIP(8))
		self.items.Bind(wx.EVT_LISTBOX, self.selected)
		self.items.Bind(wx.EVT_LISTBOX_DCLICK, self.accept)
		hint = helper.addItem(
			wx.StaticText(
				self,
				label=_(
					"Left and Right review errors. Enter or Down opens suggestions. Ctrl+Shift+P spells the word. Ctrl+Shift+S reads the sentence."
				),
			)
		)
		hint.Wrap(self.FromDIP(430))
		buttons = wx.BoxSizer(wx.HORIZONTAL)
		for title, callback in (
			(_("Suggestions"), self.accept),
			(_("Copy (Ctrl+C)"), self.copy),
			(_("Apply (Ctrl+R)"), self.apply),
		):
			button = wx.Button(self, label=title)
			button.Bind(wx.EVT_BUTTON, callback)
			if callback == self.apply:
				self.apply_button = button
			buttons.Add(button, 0, wx.RIGHT, self.FromDIP(6))
		buttons.Add(wx.Button(self, wx.ID_CANCEL))
		layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.TOP, self.FromDIP(12))
		outer = wx.BoxSizer(wx.VERTICAL)
		outer.Add(layout, 1, wx.EXPAND | wx.ALL, self.FromDIP(16))
		if self.ask_before_paste:
			self.make_confirmation(outer)
		self.SetSizerAndFit(outer)
		self.CentreOnScreen()
		self.Bind(wx.EVT_CHAR_HOOK, self.key)
		self.items.SetSelection(0)
		self.items.SetFocus()

	def make_confirmation(self, outer):
		"""Switch controls in place. A modal prompt inside an NVDA script can stall its event pump."""
		self.prompt = _(
			"Paste the corrected text into the browser? This replaces your clipboard and may remove formatting."
		)
		self.confirm_layout = wx.BoxSizer(wx.VERTICAL)
		warning = wx.StaticText(self, label=self.prompt)
		warning.Wrap(self.FromDIP(420))
		self.confirm_layout.Add(warning, 0, wx.EXPAND | wx.BOTTOM, self.FromDIP(16))
		self.remember = wx.CheckBox(self, label=_("&Don't ask again in this profile"))
		self.remember.Enable(NVDAState.shouldWriteToDisk())
		self.confirm_layout.Add(self.remember, 0, wx.BOTTOM, self.FromDIP(16))
		buttons = wx.BoxSizer(wx.HORIZONTAL)
		self.paste_button = wx.Button(self, label=_("&Paste"))
		self.paste_button.Bind(wx.EVT_BUTTON, self.confirm_paste)
		self.back_button = wx.Button(self, label=_("&Back to review"))
		self.back_button.Bind(wx.EVT_BUTTON, self.back_to_review)
		buttons.Add(self.paste_button, 0, wx.RIGHT, self.FromDIP(6))
		buttons.Add(self.back_button)
		self.confirm_layout.Add(buttons, 0, wx.ALIGN_RIGHT)
		outer.Add(self.confirm_layout, 1, wx.EXPAND | wx.ALL, self.FromDIP(16))
		self.confirm_layout.ShowItems(False)

	def announce_confirmation(self):
		# Let the button receive focus before speaking the warning.
		if self and self.confirming and not self.result and not blocked():
			ui.message(self.prompt)

	def back_to_review(self, event=None):
		if not self.confirming or self.result or blocked():
			return
		self.confirming = False
		self.remember.SetValue(False)
		self.confirm_layout.ShowItems(False)
		self.review_layout.ShowItems(True)
		self.Layout()
		self.items.SetFocus()

	def confirm_paste(self, event=None):
		if not self.confirming or self.result or blocked():
			return
		if self.remember.GetValue() and NVDAState.shouldWriteToDisk():
			config.conf["spellcheck"]["confirmBrowserPaste"] = False
		self.result = "apply"
		self.EndModal(wx.ID_OK)

	@property
	def word(self):
		"""Keep the error occurrence stable while the same list displays suggestions."""
		return self.review.errors[self.index]

	def selected(self, event):
		"""A suggestion index must never replace the underlying error index."""
		if self.suggestions is None and self.items.GetSelection() >= 0:
			self.index = self.items.GetSelection()

	def description(self, w):
		"""Expose pending changes in the accessible text of each native list item."""
		if w in self.review.changes:
			return w.preview + ", " + _("accepted: {suggestion}").format(suggestion=self.review.changes[w])
		if w in self.review.additions:
			return w.preview + ", " + _("Add to dictionary")
		return w.preview

	def show_errors(self):
		# Invalidate outstanding suggestions when Escape returns to the errors list.
		self.request += 1
		self.suggestions = None
		self.heading.SetLabel(_("Spelling Errors"))
		self.items.SetName(_("Spelling Errors"))
		self.items.Set([self.description(w) for w in self.review.errors])
		self.items.SetSelection(self.index)
		self.items.SetFocus()
		ui.message(self.description(self.word))

	def show_suggestions(self, request, options):
		"""Only the latest request may update the list after asynchronous lookup."""
		if request != self.request or self.confirming or blocked():
			return
		if options is None:
			self.show_errors()
			ui.message(_("Suggestions unavailable"))
			return
		options = [item for item in options if valid_suggestion(item)]
		self.suggestions = options
		choices = options + [_("Ignore for this session"), _("Add to dictionary")]
		self.heading.SetLabel(_("Suggestions") + " — " + self.word.text[:50])
		self.items.SetName(_("Suggestions"))
		self.items.Set(choices)
		self.items.SetSelection(0)
		self.items.SetFocus()
		ui.message((_("Suggestions") if options else _("No suggestions")) + ", " + choices[0])

	def accept(self, event=None):
		"""Open suggestions or interpret their final two rows as Ignore and Add."""
		if self.confirming or self.result or blocked():
			return
		if self.suggestions is None:
			self.request += 1
			self.suggestions = []
			self.items.Set([_("Checking spelling…")])
			self.items.SetSelection(0)
			self.suggest(self.request, self.word.text)
			return
		i = self.items.GetSelection()
		if i < 0 or self.items.GetCount() < 2:
			return
		if i < len(self.suggestions):
			self.review.replace(self.word, self.suggestions[i])
		elif i == len(self.suggestions):
			next_index = self.review.ignore(self.word)
			if next_index is None:
				self.EndModal(wx.ID_CANCEL)
				ui.message(_("No misspellings"))
				return
			self.index = next_index
			self.SetTitle(review_title(len(self.review.errors), self.tag))
		else:
			if len(self.word.text) > MAX_WORD_LENGTH:
				ui.message(_("Word too long to save"))
				return
			if normalized(self.word.text) in self.review.excluded:
				ui.message(_("This word is on the exclusion list."))
				return
			self.review.add(self.word)
		self.show_errors()

	def read_context(self):
		"""Speak the original sentence without losing the highlighted suggestion."""
		if not blocked():
			ui.message(self.review.context(self.word))

	def spell(self):
		if not blocked():
			speech.speakSpelling(
				self.word.preview if self.suggestions is None else self.items.GetStringSelection()
			)

	def copy(self, event=None):
		if not self.confirming and not self.result and not blocked():
			self.result = "copy"
			self.EndModal(wx.ID_OK)

	def apply(self, event=None):
		"""Keep the review open if the editor cannot accept a direct replacement."""
		if self.confirming or self.result or blocked():
			return
		if self.review.changes and self.ask_before_paste:
			if self.suggestions is not None and self.items.GetCount() == 1:
				# A pending lookup must not move focus into the hidden list.
				self.show_errors()
			self.confirming = True
			self.review_layout.ShowItems(False)
			self.confirm_layout.ShowItems(True)
			self.Layout()
			self.back_button.SetFocus()
			wx.CallAfter(self.announce_confirmation)
			return
		if self.review.changes and not (self.can_replace or self.browser):
			ui.message(
				_("Automatic replacement is unavailable here. Press Ctrl+C to copy and paste manually.")
			)
			return
		self.result = "apply"
		self.EndModal(wx.ID_OK)

	def key(self, event):
		"""Preserve the original arrow gestures while leaving normal button navigation to wx."""
		key = event.GetKeyCode()
		mods = event.GetModifiers()
		if blocked():
			self.EndModal(wx.ID_CANCEL)
		elif self.confirming:
			if not mods and key == wx.WXK_ESCAPE:
				self.back_to_review()
			elif not mods and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
				if wx.Window.FindFocus() == self.paste_button:
					self.confirm_paste()
				else:
					self.back_to_review()
			elif not (mods == wx.MOD_CONTROL and key == ord("R")):
				event.Skip()
		elif (
			not mods
			and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
			and wx.Window.FindFocus() == self.apply_button
		):
			self.apply()
		elif mods == wx.MOD_CONTROL and key == ord("C"):
			self.copy()
		elif mods == wx.MOD_CONTROL and key == ord("R"):
			self.apply()
		elif mods == wx.MOD_CONTROL | wx.MOD_SHIFT and key == ord("P"):
			self.spell()
		elif mods == wx.MOD_CONTROL | wx.MOD_SHIFT and key == ord("S"):
			self.read_context()
		elif mods or wx.Window.FindFocus() != self.items:
			event.Skip()
		elif key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
			self.accept()
		elif self.suggestions is not None:
			if key == wx.WXK_ESCAPE or (key == wx.WXK_UP and self.items.GetSelection() == 0):
				self.show_errors()
			else:
				event.Skip()
		elif key in (wx.WXK_LEFT, wx.WXK_RIGHT):
			self.index = max(
				0, min(self.index + (1 if key == wx.WXK_RIGHT else -1), len(self.review.errors) - 1)
			)
			self.items.SetSelection(self.index)
			ui.message(self.description(self.word))
		elif key == wx.WXK_DOWN:
			self.accept()
		elif key == wx.WXK_BACK:
			self.review.clear(self.word)
			self.show_errors()
		else:
			event.Skip()

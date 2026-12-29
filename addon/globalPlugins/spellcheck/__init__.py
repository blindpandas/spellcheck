# Copyright (c) 2021 Blind Pandas Team
# Modified for Spellcheck 2.0 on 2026-12-27. GNU GPL version 2. See COPYING.txt.
"""Manual Spellcheck commands and NVDA lifecycle."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import addonHandler
import api
import config
import globalPluginHandler
import globalVars
import gui
import languageHandler
import NVDAState
import ui
import winUser
import wx
from gui.message import MessageDialog
from gui.settingsDialogs import NVDASettingsDialog
from logHandler import log
from NVDAObjects import NVDAObject
from scriptHandler import script
from utils.security import post_sessionLockStateChanged

from . import keyboards
from . import language_dictionary as store
from .engine import Dictionary, validate
from .review import Review, normalized
from .selection import Selection, blocked
from .spellcheck_ui import ReviewDialog, SpellcheckSettings, choose_language, dictionary_root, label, sound
from .webtext import clipboard_text

addonHandler.initTranslation()
CATEGORY = _("Spellcheck")


def keyboard_id(obj):
	"""Read the focused app's input profile before opening any NVDA windows."""
	thread = getattr(obj, "windowThreadID", None)
	if not thread:
		return None
	try:
		return keyboards.identifier(winUser.getKeyboardLayout(thread))
	except (OSError, RuntimeError, ValueError):
		return None


def language_name(tag):
	# Keep locale codes in the picker, but don't repeat them in spoken confirmations.
	return languageHandler.getLanguageDescription(tag) or tag


class ReviewKeys(NVDAObject):
	"""Expose the review commands to Input Gestures only within our list."""

	def _invoke(self, method):
		"""Ignore stale overlay objects when focus has already left the review."""
		control = wx.Window.FindFocus()
		dialog = control.GetParent() if control else None
		if isinstance(dialog, ReviewDialog) and control == dialog.items and not blocked():
			getattr(dialog, method)()

	@script(
		gesture="kb:control+c", category=CATEGORY, description=_("Copies the corrected text to the clipboard")
	)
	def script_copy_corrected_text(self, gesture):
		self._invoke("copy")

	@script(
		gesture="kb:control+r",
		category=CATEGORY,
		description=_("Replaces the text in the edit field with the corrected text"),
	)
	def script_replace_text(self, gesture):
		self._invoke("apply")

	@script(
		gesture="kb:control+shift+p",
		category=CATEGORY,
		description=_("Spell the current error or suggestion"),
	)
	def script_spell(self, gesture):
		self._invoke("spell")

	@script(
		gesture="kb:control+shift+s",
		category=CATEGORY,
		description=_("Read the sentence containing the current spelling error"),
	)
	def script_read_context(self, gesture):
		self._invoke("read_context")


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Coordinate one command at a time. Editor access and dialogs stay on the GUI thread."""

	def __init__(self):
		super().__init__()
		self.dialog = None
		self.busy = False
		self.closed = False
		self.override = None
		self.cancel = Event()
		self.dictionary = None
		self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Spellcheck")
		self.root = dictionary_root()
		config.conf.spec["spellcheck"] = {
			"language": "string(default='')",
			"lastLanguage": "string(default='')",
			"keyboardMappings": "string(default='')",
			"preferLayout": "boolean(default=False)",
			"confirmBrowserPaste": "boolean(default=True)",
			"sounds": "boolean(default=True)",
		}
		NVDASettingsDialog.categoryClasses.append(SpellcheckSettings)
		post_sessionLockStateChanged.register(self.lock_changed)

	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		"""Expose review gestures only on our own list, never on a list in the editor."""
		if (
			getattr(self, "dialog", None)
			and obj.processID == globalVars.appPid
			and getattr(obj, "windowHandle", None) == self.dialog.items.GetHandle()
		):
			clsList.insert(0, ReviewKeys)

	def lock_changed(self, isNowLocked):
		if isNowLocked:
			self.stop()

	def stop(self):
		"""Invalidate pending callbacks before dismissing the review on lock or unload."""
		self.cancel.set()
		if self.dialog and self.dialog.IsModal():
			self.dialog.EndModal(wx.ID_CANCEL)
		self.release()
		self.busy = False

	def release(self):
		"""Queue destruction behind any in-flight call using the same native handle."""
		if self.dictionary is not None:
			self.worker.submit(self.dictionary.close)
			self.dictionary = None

	def terminate(self):
		"""Unregister host callbacks before cancelling work. Do not wait on network I/O here."""
		self.closed = True
		post_sessionLockStateChanged.unregister(self.lock_changed)
		if SpellcheckSettings in NVDASettingsDialog.categoryClasses:
			NVDASettingsDialog.categoryClasses.remove(SpellcheckSettings)
		self.stop()
		self.worker.shutdown(wait=False)
		super().terminate()

	def start(self):
		"""Reject overlapping gestures and allocate a fresh token for this operation."""
		if self.closed or blocked():
			return False
		if self.busy:
			ui.message(_("Spellcheck is already active"))
			return False
		self.busy = True
		self.cancel = Event()
		return True

	def later(self, fn, *args, delay=0):
		"""Defer GUI work until the gesture returns, retaining this command's cancellation token."""
		token = self.cancel

		def run():
			if self.closed or token.is_set():
				return
			if blocked():
				self.stop()
				return
			try:
				fn(*args)
			except Exception as e:  # noqa: BLE001 - contain host callbacks without logging selected text
				log.error("Spellcheck action failed (%s)", type(e).__name__)
				self.stop()
				ui.message(_("Spellcheck could not complete this action."))

		if delay:
			wx.CallLater(delay, run)
		else:
			wx.CallAfter(run)

	def submit(self, work, done):
		"""Serialize native work. A cancelled scan must release its result even without a dialog."""
		token = self.cancel

		def job():
			"""Worker side. Pass exception types only, since exception text can include user data."""
			if token.is_set():
				return
			try:
				result = work()
			except Exception as e:  # noqa: BLE001 - contain host callbacks without logging selected text
				log.warning("Spellcheck worker failed (%s)", type(e).__name__)
				result = type(e)
			if not token.is_set() and not self.closed:
				wx.CallAfter(deliver, result)
			elif isinstance(result, tuple):
				result[0].close()

		def deliver(result):
			"""GUI side. Cancelled results may arrive after a new command has started."""
			if self.closed or token.is_set() or blocked():
				if isinstance(result, tuple):
					result[0].close()
				if not self.closed and token is self.cancel:
					self.stop()
				return
			try:
				done(result)
			except Exception as e:  # noqa: BLE001 - contain host callbacks without logging selected text
				log.error("Spellcheck callback failed (%s)", type(e).__name__)
				self.stop()
				ui.message(_("Spellcheck could not complete this action."))

		self.worker.submit(job)

	@script(
		gesture="kb:nvda+alt+shift+l",
		category=CATEGORY,
		description=_("Choose a temporary spellcheck language or return to the profile or keyboard language"),
	)
	def script_toggle_user_chosen_spellcheck_language(self, gesture):
		if self.start():
			self.later(self.toggle)

	@script(
		gesture="kb:nvda+alt+shift+s",
		category=CATEGORY,
		description=_("Report the current spelling language"),
	)
	def script_report_language(self, gesture):
		if not self.closed and not blocked():
			ui.message(self.language_status())

	def spelling_language(self, obj):
		"""Use the same precedence for reporting and checking, including per-profile mappings."""
		if self.override:
			return self.override, "temporary"
		options = config.conf["spellcheck"]
		language = store.resolve(options["language"])
		if language:
			return language, "profile"
		return keyboards.resolve(
			keyboard_id(obj),
			keyboards.parse(options["keyboardMappings"]),
			options["preferLayout"],
			languageHandler.windowsLCIDToLocaleName,
		)

	def language_status(self):
		# A review retains its own dictionary even if the keyboard or profile has changed.
		if self.dialog:
			return label(self.dialog.tag)
		tag, source = self.spelling_language(api.getFocusObject())
		if not tag:
			return _("Following keyboard language. Spellcheck will ask you to choose a language.")
		message = {
			"temporary": _("Using temporary language. {lang}."),
			"profile": _("Using profile language. {lang}."),
			"mapping": _("Using keyboard mapping. {lang}."),
			"layout": _("Following keyboard layout. {lang}."),
			"input": _("Following keyboard language. {lang}."),
		}
		return message[source].format(lang=language_name(tag))

	@script(
		gesture="kb:nvda+alt+shift+k",
		category=CATEGORY,
		description=_("Associate the current keyboard with a spelling language"),
	)
	def script_map_keyboard(self, gesture):
		if self.start():
			# Capture the editor's keyboard before NVDA's own dialog takes focus.
			self.later(self.map_keyboard, keyboard_id(api.getFocusObject()))

	def map_keyboard(self, key):
		"""Save a mapping for the captured input without changing the temporary language."""
		if not key:
			self.finish(_("Could not identify the current keyboard."))
			return
		options = config.conf["spellcheck"]
		mappings = keyboards.parse(options["keyboardMappings"])
		tag = choose_language(current=mappings.get(key, ""), keyboard=key)
		if tag is None or self.cancel.is_set() or blocked():
			self.busy = False
			return
		if tag:
			mappings[key] = tag
			message = _("Keyboard mapped to {lang}.").format(lang=language_name(tag))
		else:
			mappings.pop(key, None)
			message = _("This keyboard now uses automatic detection.")
		options["keyboardMappings"] = keyboards.serialize(mappings)
		if self.override or store.resolve(options["language"]):
			message += " " + _("The temporary or profile language takes priority.")
		self.finish(message)

	def choose_for_check(self):
		"""Remember the choice in the editor's profile before a download can outlive that profile."""
		options = config.conf["spellcheck"]
		tag = choose_language(current=options["lastLanguage"])
		if not tag or blocked() or self.cancel.is_set():
			return None
		if NVDAState.shouldWriteToDisk():
			options["lastLanguage"] = tag
		return tag

	def toggle(self):
		"""A second invocation restores the profile without forgetting the chooser highlight."""
		if self.override:
			self.override = None
			self.finish(self.language_status())
			return
		tag = self.choose_for_check()
		if tag:
			self.prepare(tag, None)
		else:
			self.busy = False

	@script(
		gesture="kb:nvda+alt+f7",
		category=CATEGORY,
		description=_("Checks spelling errors for the selected text using the current input language"),
	)
	def script_spellcheck_text(self, gesture):
		if self.start():
			self.later(self.check)

	def check(self):
		"""Capture once. An ambiguous locale prompts for this selection only."""
		try:
			selection = Selection.capture()
		except LookupError:
			self.finish(_("No text is selected"))
			return
		except OverflowError:
			self.finish(_("Select a smaller section of text."))
			return
		except (OSError, ValueError, RuntimeError, NotImplementedError, AttributeError):
			self.finish(_("Spellchecking is not supported here"))
			return
		tag, _source = self.spelling_language(selection.obj)
		if not tag:
			tag = self.choose_for_check()
		if not tag or blocked() or self.cancel.is_set():
			self.busy = False
			return
		self.prepare(tag, selection)

	def finish(self, message):
		"""End the operation before speaking so a new gesture can start immediately."""
		self.release()
		self.busy = False
		if not blocked():
			ui.message(message)

	def prepare(self, tag, selection):
		"""Verify file hashes off the GUI thread even if the chooser cached their status."""
		self.submit(lambda: store.installed(self.root, tag), lambda path: self.ready(tag, selection, path))

	def ready(self, tag, selection, path):
		"""A missing selection means the user requested a temporary language, not a scan."""
		if path is None:
			if not NVDAState.shouldWriteToDisk():
				self.finish(_("Cannot download dictionaries in this mode."))
				return
			if store.location(self.root, tag) == store.OFFLINE:
				self.finish(_("Bundled dictionary damaged. Reinstall Spellcheck."))
				return
			# Translators: A dictionary is downloaded only with consent.
			if (
				MessageDialog.confirm(
					_("Download the {lang} dictionary from LibreOffice on GitHub?").format(lang=label(tag)),
					_("Download Language Dictionary"),
				)
				!= wx.ID_OK
				or self.cancel.is_set()
				or blocked()
			):
				self.busy = False
				return
			ui.message(_("Downloading Dictionary For Language {lang}").format(lang=label(tag)))
			token = self.cancel
			# Retain only the kind of request, never the editor or its text, during network I/O.
			temporary = selection is None
			self.submit(
				lambda: store.install(self.root, tag, token.is_set, validate),
				lambda result: self.downloaded(tag, temporary, result),
			)
		elif not isinstance(path, Path):
			self.finish(_("Could not read the dictionary."))
		elif selection is None:
			self.set_override(tag)
		else:
			token = self.cancel

			def scan():
				"""Keep a successful engine alive for suggestions and close it on every failed scan."""
				dictionary = Dictionary(path, self.root, tag)
				try:
					return dictionary, Review(selection.text, dictionary, token.is_set)
				except Exception:
					dictionary.close()
					raise

			if len(selection.text) > 10000:
				ui.message(_("Checking spelling…"))
			self.submit(scan, lambda result: self.review(tag, selection, result))

	def set_override(self, tag, *, downloaded=False):
		self.override = tag
		# Translators: The user explicitly chose a temporary language.
		message = _("Spellcheck language set to {lang}.").format(lang=language_name(tag))
		if downloaded:
			message = _("Dictionary downloaded.") + " " + message
		self.finish(message)

	def downloaded(self, tag, temporary, result):
		"""Never reuse a selection after a network request. The editor may have changed."""
		if result is not None:
			self.finish(_("Download failed. Check your connection and try again."))
		elif temporary:
			self.set_override(tag, downloaded=True)
		else:
			self.finish(_("Dictionary downloaded. Select the text and run Spellcheck again."))

	def suggest(self, request, word):
		"""Tie the result to both the dialog instance and its numbered request."""
		dictionary = self.dictionary
		dialog = self.dialog

		def done(result):
			if dialog and dialog is self.dialog:
				dialog.show_suggestions(request, result if isinstance(result, list) else None)

		self.submit(lambda: dictionary.suggest(normalized(word)), done)

	def review(self, tag, selection, result):
		"""Take ownership of the engine and discard stale selections before opening the list."""
		if not isinstance(result, tuple):
			self.finish(
				_("Select a smaller section of text.")
				if result is OverflowError
				else _("Could not check the text.")
			)
			return
		self.dictionary, review = result
		if not selection.current():
			self.finish(_("The selection changed. Run Spellcheck again."))
			return
		if not review.errors:
			self.finish(_("No spelling mistakes"))
			return
		self.show_review(tag, selection, review)

	def show_review(self, tag, selection, review):
		"""Keep decisions for a failed copy. Apply only after the editor regains focus."""
		with ReviewDialog(
			review, tag, self.suggest, bool(selection.native), browser=bool(selection.browser)
		) as dialog:
			self.dialog = dialog
			try:
				sound("menu_open")
				status = gui.displayDialogAsModal(dialog)
			finally:
				self.dialog = None
			action = dialog.result
		if self.closed or self.cancel.is_set() or blocked() or status != wx.ID_OK or not action:
			self.busy = False
			self.release()
			return
		if action == "copy":
			payload = clipboard_text(review.render())
			try:
				copied = api.copyToClip(payload)
			except (OSError, RuntimeError):
				copied = False
			if copied:
				self.finish(_("Corrected text copied"))
			else:
				ui.message(_("Copy failed. Try again."))
				self.later(self.show_review, tag, selection, review)
		elif action == "apply":
			self.later(self.apply, tag, selection, review, 0, delay=80)

	def apply(self, tag, selection, review, attempt):
		# Poll before sending anything. Never block NVDA waiting for key release or focus.
		if review.changes:
			if (
				winUser.getForegroundWindow() != selection.foreground
				or api.getFocusObject() != selection.obj
				or (selection.browser and not selection.browser_ready())
			):
				if attempt < (15 if selection.browser else 5):
					self.later(self.apply, tag, selection, review, attempt + 1, delay=60)
					return
				if selection.browser:
					self.manual_copy(tag, selection, review, "focus or key release timed out")
					return
				self.finish(_("The selection changed. Run Spellcheck again."))
				return
			if selection.browser:
				text = review.render()
				try:
					sent = selection.paste(text)
				except Exception:  # noqa: BLE001 - a paste gesture may have partially completed
					self.manual_copy(tag, selection, review, "paste status unknown", uncertain=True)
					return
				if not sent:
					self.manual_copy(tag, selection, review, "selection or clipboard verification failed")
				else:
					self.later(self.after_paste, tag, selection, review, delay=500)
				return
			if not selection.replace(review.render()):
				self.finish(_("Could not verify replacement. Check the original text."))
				return
			sound("text_replace")
		self.complete_review(tag, review)

	def after_paste(self, tag, selection, review):
		"""Some sites consume Ctrl+V without changing the selection. Offer copy, never a second paste."""
		try:
			unchanged = selection.current()
			changed_in_editor = not unchanged and selection.browser_focused()
		except Exception:  # noqa: BLE001 - a successful paste can destroy the original IA2 range
			unchanged = changed_in_editor = False
		if unchanged:
			self.manual_copy(tag, selection, review, "original selection unchanged after paste")
			return
		# Use the same profile sound as native Apply. A site can still modify pasted text.
		if changed_in_editor:
			sound("text_replace")
		self.complete_review(tag, review, _("Paste requested. Check the text in the browser."))

	def complete_review(self, tag, review, status=""):
		"""Save pending words once the requested editor action has finished."""
		if review.additions:
			if not NVDAState.shouldWriteToDisk():
				self.finish(_("Personal words could not be saved in this mode."))
				return
			try:
				store.save_words(self.root, tag, review.personal_words())
			except store.ExcludedWord:
				self.finish(_("This word is on the exclusion list."))
				return
			except (OSError, ValueError):
				self.finish(_("Personal words could not be saved."))
				return
			self.finish((status + " " + _("Added to personal dictionary")).strip())
		else:
			self.finish(status or (_("Text replaced") if review.changes else _("No changes")))

	def manual_copy(self, tag, selection, review, reason, *, uncertain=False):
		"""Retain the choices but disable paste for the rest of this review."""
		# Only fixed reason strings. Never include the page, field, selection or clipboard.
		log.info("Spellcheck browser paste unavailable (%s)", reason)
		selection.browser = None
		ui.message(
			_("Could not verify replacement. Check the original text.")
			if uncertain
			else _("Could not paste. Press Ctrl+C to copy and paste manually.")
		)
		self.later(self.show_review, tag, selection, review)

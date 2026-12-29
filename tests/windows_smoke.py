"""Run against the built archive in a standalone process. No changes to a running NVDA.
Requires wxPython and a checkout of the matching nvaccess/nvda under .work/nvda.
The NVDA host is simulated. wx, guiHelper, Hunspell and Windows edit messages are real.
"""

import ctypes as c
import logging
import os
import sys
import tempfile
import time
import types
import weakref
import zipfile
from ctypes import wintypes as w
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import wx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buildVars import addon_info


def module(name, **kwargs):
	obj = types.ModuleType(name)
	sys.modules[name] = obj
	vars(obj).update(kwargs)
	return obj


class Config(dict):
	def __init__(self, **kw):
		super().__init__(**kw)
		self.spec = {}


def exercise(root):
	with zipfile.ZipFile(f"spellcheck-{addon_info['addon_version']}.nvda-addon") as archive:
		archive.extractall(root)
	sys.path.insert(0, str(root / "globalPlugins"))
	app = wx.App(False)
	frame = wx.Frame(None)
	edit = wx.TextCtrl(frame, style=wx.TE_MULTILINE)
	handle = edit.GetHandle()
	u = c.WinDLL("user32")
	u.SendMessageTimeoutW.argtypes = [
		w.HWND,
		w.UINT,
		w.WPARAM,
		w.LPARAM,
		w.UINT,
		w.UINT,
		c.POINTER(c.c_size_t),
	]
	u.SendMessageTimeoutW.restype = w.LPARAM
	u.SendMessageTimeout = u.SendMessageTimeoutW
	u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
	u.GetWindowLongW.argtypes = [w.HWND, c.c_int]
	u.GetWindowLongW.restype = w.LONG
	buf = c.create_unicode_buffer(256)
	u.GetClassNameW(handle, buf, len(buf))
	print("Editor", buf.value, flush=True)
	obj = NS(
		isProtected=False,
		isBelowLockScreen=False,
		processID=os.getpid(),
		windowHandle=handle,
		states={1},
		makeTextInfo=lambda pos: NS(text=edit.GetStringSelection()),
		windowThreadID=1,
	)
	module("api", getFocusObject=lambda: obj)
	module("controlTypes", State=NS(EDITABLE=1, READONLY=2))
	module("globalVars", appPid=os.getpid(), appArgs=NS(secure=False))
	module("textInfos", POSITION_SELECTION="selection")
	module(
		"winUser",
		getClassName=lambda h: buf.value,
		getWindowThreadProcessID=lambda h: (os.getpid(), 0),
		getGUIThreadInfo=lambda thread: NS(hwndFocus=handle),
		getForegroundWindow=lambda: handle,
		getWindowStyle=lambda h: u.GetWindowLongW(h, -16),  # GWL_STYLE
		getKeyboardLayout=lambda t: 1033,
	)
	module("winBindings", user32=u)
	module("NVDAObjects", NVDAObject=object)
	module("NVDAObjects.behaviors", EditableTextBase=str)
	module(
		"utils.security",
		isRunningOnSecureDesktop=lambda: False,
		post_sessionLockStateChanged=NS(register=lambda f: None, unregister=lambda f: None),
	)
	module("winAPI.sessionTracking", isLockScreenModeActive=lambda: False)
	module("NVDAState", WritePaths=NS(configDir=root), shouldWriteToDisk=lambda: True)
	module("globalPluginHandler", GlobalPlugin=type("Plugin", (), {"terminate": lambda self: None}))
	module("scriptHandler", script=lambda **kw: lambda f: f)
	module("gui", __path__=[str((Path(os.getenv("SPELLCHECK_WORK", ".work")) / "nvda/source/gui").resolve())])
	module("gui.settingsDialogs", NVDASettingsDialog=NS(categoryClasses=[]), SettingsPanel=wx.Panel)
	module("gui.message", MessageDialog=object)
	module(
		"languageHandler",
		getLanguageDescription=lambda tag: tag,
		englishLanguageNameFromNVDALocale=lambda tag: "English" if tag.startswith("en_") else tag,
		windowsLCIDToLocaleName=lambda n: "en_US",
	)
	module("addonHandler", initTranslation=lambda: sys._getframe(1).f_globals.update({"_": str}))
	module("nvwave", playWaveFile=lambda name: None)
	module("logHandler", log=logging.getLogger("test"))
	module(
		"config",
		conf=Config(
			spellcheck={
				"sounds": False,
				"language": "",
				"lastLanguage": "",
				"keyboardMappings": "",
				"preferLayout": False,
				"confirmBrowserPaste": True,
			}
		),
	)
	messages = []
	module("ui", message=messages.append)
	module("speech", speakSpelling=messages.append)

	import spellcheck as plugin
	from spellcheck import language_dictionary as store
	from spellcheck.engine import Dictionary
	from spellcheck.review import Review
	from spellcheck.selection import Selection
	from spellcheck.spellcheck_ui import (
		KeyboardDialog,
		LanguageDialog,
		PersonalDialog,
		ReviewDialog,
		SpellcheckSettings,
	)

	def load_picker(dialog):
		dialog.pending.result(timeout=5)
		dialog.poll(None)

	with LanguageDialog(None, None, root) as dialog:
		try:
			# Typing may start before the worker has finished checking local files.
			for char in "eng":
				dialog.query.WriteText(char)
			load_picker(dialog)
			with patch.object(dialog, "IsModal", return_value=True), patch.object(dialog, "EndModal") as end:
				dialog.lock_changed(False)
				end.assert_not_called()
				dialog.lock_changed(True)
				end.assert_called_once_with(wx.ID_CANCEL)
			assert dialog.query.GetValue() == "eng" and len(dialog.matches) == 22
			assert all(entry.tag.startswith("en_") for entry in dialog.matches)
			assert all(entry.tag not in store.REGIONS for entry in dialog.matches[:5])
			assert dialog.remove is None
			dialog.query.SetValue("EN-us")
			assert dialog.selection().tag == "en_US"
			assert "Included" in dialog.results.GetStringSelection()
			# Simulate focus without showing windows on the user's desktop.
			with (
				patch.object(dialog.query, "HasFocus", return_value=True),
				patch.object(dialog.results, "SetFocus") as enter_list,
			):
				dialog.key(NS(GetKeyCode=lambda: wx.WXK_DOWN, GetModifiers=lambda: 0))
				enter_list.assert_called_once()
				with patch.object(dialog, "EndModal") as accept:
					dialog.key(NS(GetKeyCode=lambda: wx.WXK_RETURN, GetModifiers=lambda: 0))
					accept.assert_called_once_with(wx.ID_OK)
			dialog.query.SetValue("no-such-language")
			assert not dialog.ok.IsEnabled() and dialog.selection() is None
			dialog.query.SetValue("")
			assert len(dialog.matches) == 114 and dialog.ok.IsEnabled()
		finally:
			dialog.close_worker()

	with LanguageDialog(frame, "en_GB", root, profile=True) as dialog:
		try:
			load_picker(dialog)
			assert len(dialog.matches) == 115 and dialog.selection().tag == "en_GB"
			assert not dialog.remove.IsEnabled()
			dialog.query.SetValue("fr-fr")
			assert "Download required" in dialog.results.GetStringSelection()
			assert not dialog.remove.IsEnabled()
			dialog.query.SetValue("keyboard")
			assert dialog.selection().tag == ""
			with patch.dict(store.PAIRS, {"fr_FR": store.PAIRS["en_US"]}):
				folder = store.location(root, "fr_FR")
				folder.mkdir(parents=True)
				for ext in ("aff", "dic"):
					(folder / f"fr_FR.{ext}").write_bytes((store.OFFLINE / f"en_US.{ext}").read_bytes())
				dialog.query.SetValue("fr-fr")
				dialog.load()
				load_picker(dialog)
				assert dialog.remove.IsEnabled() and "Downloaded" in dialog.results.GetStringSelection()
				with patch.object(wx, "MessageDialog") as confirm:
					response = confirm.return_value.__enter__.return_value
					response.ShowModal.return_value = wx.ID_NO
					dialog.confirm_removal(None)
					assert store.installed(root, "fr_FR") is not None
					response.ShowModal.return_value = wx.ID_YES
					dialog.confirm_removal(None)
					load_picker(dialog)
					assert not dialog.remove.IsEnabled()
					assert "Download required" in dialog.results.GetStringSelection()
		finally:
			dialog.close_worker()
	print("Shortcut and settings language picker passed", flush=True)

	with PersonalDialog(frame, "en_US", root / "personal") as manager:
		assert not manager.remove_button.IsEnabled()
		manager.query.SetValue("Two words")
		manager.add()
		assert not manager.path.exists()
		with patch.object(plugin.NVDAState, "shouldWriteToDisk", return_value=False):
			manager.query.SetValue("Zorppp")
			manager.add()
			assert not manager.path.exists()
		manager.add()
		manager.add()
		assert "already" in messages[-1]
		manager.query.SetValue("Other")
		manager.add()
		manager.query.SetValue("oRP")
		assert manager.results.GetStrings() == ["Zorppp"]
		with patch.object(wx, "MessageDialog") as confirm:
			answer = confirm.return_value.__enter__.return_value
			answer.ShowModal.return_value = wx.ID_NO
			manager.remove()
			assert len(store.read_words(manager.path)) == 2
			answer.ShowModal.return_value = wx.ID_YES
			manager.remove()
			assert store.read_words(manager.path) == ["Other"]
			assert not manager.remove_button.IsEnabled()
		manager.query.SetValue("")
		assert manager.results.GetStrings() == ["Other"]
	print(
		"Personal word search, add, duplicate, confirmation, removal and read-only checks passed", flush=True
	)

	def select():
		edit.SetValue("  freind 🙂\n")
		edit.SetSelection(-1, -1)
		return Selection.capture()

	def check_read_only():
		"""Exercise the actual ES_READONLY bit even when the host still reports editable."""
		from spellcheck import selection as editor

		edit.SetValue("My freind is here.")
		edit.SetSelection(3, 9)
		before = Selection.capture()
		assert before.native == (3, 9)
		edit.SetEditable(False)
		try:
			assert plugin.winUser.getWindowStyle(handle) & editor.ES_READONLY
			assert edit.GetStringSelection() == "freind"
			with patch.object(editor, "send", wraps=editor.send) as send:
				assert not before.current() and not before.replace("friend")
				edit.SetSelection(0, 2)
				edit.SetSelection(3, 9)
				locked = Selection.capture()
				assert locked.text == "freind" and locked.current()
				assert not locked.native and not locked.browser
				assert not locked.replace("friend") and not locked.paste("friend")
				assert all(call.args[1] != editor.EM_REPLACESEL for call in send.call_args_list)
				assert edit.GetValue() == "My freind is here."
		finally:
			edit.SetEditable(True)
		assert not locked.replace("friend")
		assert Selection.capture().replace("friend")
		assert edit.GetValue() == "My friend is here."
		print(buf.value, "read-only at capture and during review passed", flush=True)

	check_read_only()
	# An editor can process another change during our synchronous length queries,
	# even if the new selection occupies the exact same offsets.
	from spellcheck import selection as editor

	edit.SetValue("freind")
	edit.SetSelection(0, 6)
	stale = Selection.capture()
	real_send = editor.send

	def change_during_query(hwnd, message, *args):
		result = real_send(hwnd, message, *args)
		if message == editor.EM_GETLIMITTEXT:
			edit.SetValue("second")
			edit.SetSelection(0, 6)
		return result

	with patch.object(editor, "send", change_during_query):
		assert not stale.replace("friend") and edit.GetValue() == "second"
	selection = select()
	assert selection.native and selection.current()
	with (
		patch.object(plugin.winUser, "getWindowStyle", return_value=0x20),
		patch.object(obj, "makeTextInfo") as read,
	):
		assert not selection.current()
		read.assert_not_called()
	edit.SetValue("freind freind")
	edit.SetSelection(0, 6)
	repeated = Selection.capture()
	edit.SetSelection(7, 13)
	assert not repeated.current() and not repeated.replace("friend")
	assert edit.GetValue() == "freind freind"
	selection = select()
	edit.SetSelection(0, 2)
	assert not selection.replace("Unsafe")
	assert edit.GetValue() == "  freind 🙂\n"
	selection = select()
	obj.states.add(2)
	assert not selection.replace("Unsafe")
	obj.states.remove(2)
	obj.isProtected = True
	try:
		Selection.capture()
	except PermissionError:
		pass
	else:
		raise AssertionError("Protected text read")
	obj.isProtected = False
	selection = select()
	assert selection.replace("  friend 🙂\r\n")
	assert edit.GetValue() == "  friend 🙂\n", repr(edit.GetValue())
	edit.Undo()
	assert edit.GetValue() == "  freind 🙂\n"
	obj.isBelowLockScreen = True
	assert not selection.current()
	obj.isBelowLockScreen = False
	plugin.globalVars.appArgs.secure = True
	assert not selection.current()
	plugin.globalVars.appArgs.secure = False
	plain = edit
	edit = wx.TextCtrl(frame, style=wx.TE_MULTILINE | wx.TE_RICH2)
	handle = obj.windowHandle = edit.GetHandle()
	u.GetClassNameW(handle, buf, len(buf))
	print("Editor", buf.value, flush=True)
	check_read_only()
	rich = select()
	assert rich.native and rich.replace("  friend 🙂\r\n")
	assert edit.GetValue() == "  friend 🙂\n", ascii(edit.GetValue())
	edit.Undo()
	assert edit.GetValue() == "  freind 🙂\n"
	edit = plain
	handle = obj.windowHandle = edit.GetHandle()
	u.GetClassNameW(handle, buf, len(buf))
	print("Selection checks and undo passed", flush=True)
	engine = Dictionary(store.installed(root, "en_US"))
	# Issue 6: selecting a whole line including Enter must keep the final blank line.
	edit.SetValue("freind\n")
	edit.SetSelection(-1, -1)
	line = Selection.capture()
	correction = Review(line.text, engine)
	correction.replace(correction.errors[0], "friend")
	assert line.replace(correction.render())
	assert edit.GetValue() == "friend\n"
	engine.excluded.add("freind")
	with ReviewDialog(Review("freind", engine), "en_US", lambda *args: None, True) as sample:
		sample.accept()
		sample.show_suggestions(sample.request, [])
		sample.items.SetSelection(1)
		sample.accept()
		assert not sample.review.additions and messages[-1] == "This word is on the exclusion list."
	engine.excluded.clear()
	long_review = Review("x" * 20000, engine)
	with ReviewDialog(long_review, "en_US", lambda *args: None, True) as sample:
		sample.spell()
		assert messages[-1] == sample.items.GetStringSelection() == sample.word.preview
		assert len(messages[-1]) == 129
		sample.accept()
		sample.show_suggestions(sample.request, ["", "one\ntwo", "valid"])
		assert sample.suggestions == ["valid"] and sample.items.GetCount() == 3
	web_review = Review("freind", engine)
	web_review.replace(web_review.errors[0], "friend")
	options = plugin.config.conf["spellcheck"]
	enter = NS(GetKeyCode=lambda: wx.WXK_RETURN, GetModifiers=lambda: 0)
	escape = NS(GetKeyCode=lambda: wx.WXK_ESCAPE, GetModifiers=lambda: 0)
	with (
		ReviewDialog(web_review, "en_US", None, False, browser=True) as sample,
		patch.object(wx, "MessageDialog", side_effect=AssertionError("Nested prompt")),
		patch.object(wx.Dialog, "ShowModal", side_effect=AssertionError("Nested modal")),
		patch.object(sample, "EndModal") as end,
		patch.object(wx.Window, "FindFocus", return_value=sample.items) as focus,
	):
		assert sample.shouldSuspendConfigProfileTriggers and not sample.paste_button.IsShown()
		# NVDA invokes this script inside its non-reentrant core pump.
		plugin.ReviewKeys().script_replace_text(None)
		assert sample.confirming and sample.remember.IsShown() and not sample.items.IsShown()
		sample.remember.SetValue(True)
		sample.apply()
		sample.copy()
		sample.key(escape)
		end.assert_not_called()
		assert not sample.confirming and not sample.remember.GetValue() and sample.items.IsShown()
		assert options["confirmBrowserPaste"]
		assert not sample.result and web_review.render() == "friend"
		# Tab to Apply then press Enter. Back must preserve edits.
		focus.return_value = sample.apply_button
		plugin.ReviewKeys().script_replace_text(None)
		assert not sample.confirming  # Ignore delayed gestures belonging to the list.
		sample.key(enter)
		assert sample.confirming
		focus.return_value = sample.back_button
		sample.key(enter)
		assert not sample.confirming and not sample.result
		# Button click and keyboard activation use the same path.
		sample.apply_button.Command(wx.CommandEvent(wx.EVT_BUTTON.typeId, sample.apply_button.GetId()))
		assert sample.confirming
		sample.remember.SetValue(True)
		focus.return_value = sample.paste_button
		sample.key(enter)
		sample.confirm_paste()
		end.assert_called_once_with(wx.ID_OK)
		assert sample.result == "apply" and not options["confirmBrowserPaste"]
	with (
		ReviewDialog(web_review, "en_US", None, False, browser=True) as sample,
		patch.object(sample, "EndModal") as end,
	):
		sample.key(NS(GetKeyCode=lambda: ord("R"), GetModifiers=lambda: wx.MOD_CONTROL))
		end.assert_called_once_with(wx.ID_OK)
		assert sample.result == "apply" and not sample.confirming
	print("Browser shortcut, Apply button, inline confirmation, cancel and opt-out passed", flush=True)
	review = Review("freind teh", engine)
	with ReviewDialog(Review("freind. teh!", engine), "en_US", lambda *args: None, True) as sample:
		assert sample.GetTitle().startswith("2 spelling errors in the selected text")
		assert sample.items.GetSelection() == 0
		# A slow lookup returning after Escape must not reopen an old list.
		sample.accept()
		stale_request = sample.request
		sample.show_errors()
		sample.show_suggestions(stale_request, ["stale"])
		assert sample.suggestions is None and sample.items.GetStringSelection() == "freind"
		sample.key(NS(GetKeyCode=lambda: ord("S"), GetModifiers=lambda: wx.MOD_CONTROL | wx.MOD_SHIFT))
		assert messages[-1] == "freind."
		sample.accept()
		sample.show_suggestions(sample.request, ["friend"])
		with patch.object(wx.Window, "FindFocus", return_value=sample.items):
			plugin.ReviewKeys().script_spell(None)
			assert messages[-1] == "friend"
		sample.read_context()
		assert messages[-1] == "freind." and sample.items.GetStringSelection() == "friend"
		sample.items.SetSelection(1)
		sample.accept()
		assert sample.GetTitle().startswith("One spelling error in the selected text")
		sample.read_context()
		assert messages[-1] == "teh!"
		count = len(messages)
		plugin.globalVars.appArgs.secure = True
		sample.read_context()
		assert len(messages) == count
		plugin.globalVars.appArgs.secure = False
	print("Context, suggestion focus, total and singular title checks passed", flush=True)
	with ReviewDialog(
		review, "en_US", lambda n, w: dialog.show_suggestions(n, engine.suggest(w)), True
	) as dialog:
		dialog.accept()
		dialog.spell()
		assert messages[-1] == "friend"
		dialog.accept()
		assert review.render() == "friend teh"
		dialog.items.SetSelection(1)
		dialog.selected(None)
		dialog.accept()
		dialog.items.SetSelection(dialog.items.GetCount() - 1)
		dialog.accept()
		assert review.personal_words() == {"teh"}
	engine.close()
	panel = SpellcheckSettings(frame)
	panel.makeSettings(wx.BoxSizer(wx.VERTICAL))
	assert not panel.confirm_browser.GetValue()
	panel.confirm_browser.SetValue(True)
	assert not options["confirmBrowserPaste"]
	panel.onSave()
	assert options["confirmBrowserPaste"]
	plugin_instance = plugin.GlobalPlugin()

	# A slow browser gets time to restore focus. Never resend when a page ignores Ctrl+V.
	browser = NS(
		obj=obj,
		foreground=handle,
		browser=(handle,),
		browser_ready=Mock(side_effect=[False, True]),
		browser_focused=Mock(return_value=True),
		paste=Mock(return_value=True),
		current=Mock(return_value=True),
	)
	with (
		patch.object(plugin_instance, "later") as later,
		patch.dict(options, sounds=True),
		patch.object(plugin.spellcheck_ui, "playWaveFile") as play,
	):
		plugin_instance.apply("en_US", browser, web_review, 0)
		browser.paste.assert_not_called()
		later.assert_called_once_with(plugin_instance.apply, "en_US", browser, web_review, 1, delay=60)
		plugin_instance.apply("en_US", browser, web_review, 1)
		later.assert_called_with(plugin_instance.after_paste, "en_US", browser, web_review, delay=500)
		plugin_instance.after_paste("en_US", browser, web_review)
		assert not browser.browser and web_review.render() == "friend"
		later.assert_called_with(plugin_instance.show_review, "en_US", browser, web_review)
		browser.paste.assert_called_once_with("friend")
		play.assert_not_called()
		browser.browser = (handle,)
		browser.current.return_value = False
		later.reset_mock()
		with patch.object(plugin_instance, "finish") as finish:
			plugin_instance.after_paste("en_US", browser, web_review)
			finish.assert_called_once_with("Paste requested. Check the text in the browser.")
			play.assert_called_once()
			wave = Path(play.call_args.args[0])
			assert wave.name == "text_replace.wav" and wave.is_file()
			play.reset_mock()
			with patch.dict(options, sounds=False):
				plugin_instance.after_paste("en_US", browser, web_review)
			browser.browser_focused.return_value = False
			plugin_instance.after_paste("en_US", browser, web_review)
			browser.current.side_effect = RuntimeError("stale range")
			plugin_instance.after_paste("en_US", browser, web_review)
			play.assert_not_called()
		later.assert_not_called()
		browser.browser_ready.side_effect = None
		browser.browser_ready.return_value = False
		browser.paste.reset_mock()
		plugin_instance.apply("en_US", browser, web_review, 15)
		browser.paste.assert_not_called()
		assert not browser.browser
		play.assert_not_called()
		later.assert_called_once_with(plugin_instance.show_review, "en_US", browser, web_review)
		later.reset_mock()
		browser.browser = (handle,)
		browser.browser_ready.return_value = True
		browser.paste.side_effect = RuntimeError("interrupted gesture")
		plugin_instance.apply("en_US", browser, web_review, 0)
		browser.paste.assert_called_once_with("friend")
		later.assert_called_once_with(plugin_instance.show_review, "en_US", browser, web_review)
		assert not browser.browser and web_review.render() == "friend"
		assert "verify replacement" in messages[-1]
		play.assert_not_called()

	def manage_action(dialog):
		if isinstance(dialog, LanguageDialog):
			load_picker(dialog)
			assert not dialog.profile and dialog.remove is None
			dialog.query.SetValue("fr-fr")
			assert dialog.selection().tag == "fr_FR"
			return wx.ID_OK
		assert isinstance(dialog, PersonalDialog) and dialog.tag == "fr_FR"
		dialog.query.SetValue("Exemple")
		dialog.add()
		return wx.ID_CANCEL

	plugin.gui.displayDialogAsModal = manage_action
	panel.manage_words(None)
	assert store.read_words(store.personal(plugin_instance.root, "fr_FR")) == ["Exemple"]
	assert panel.language == "" and plugin_instance.override is None
	assert store.installed(plugin_instance.root, "fr_FR") is None

	# A download must not hold the old selection or write the highlight into another profile.
	with (
		patch.object(plugin, "MessageDialog", NS(confirm=lambda *args: wx.ID_OK)),
		patch.object(plugin_instance, "submit") as submit,
	):
		original = Selection(obj, "example", handle, handle, None)
		ref = weakref.ref(original)
		plugin_instance.ready("de_DE", original, None)
		del original
		assert ref() is None
		submit.call_args.args[1](None)
		assert "Select the text" in messages[-1] and plugin_instance.override is None

	# Manual choices should sound identical whether the dictionary was already available or just installed.
	names = {"de_DE": "German (Germany)", "en_US": "English (United States)", "ar": "Arabic"}
	with patch.object(plugin.languageHandler, "getLanguageDescription", side_effect=names.get):
		manual = "Spellcheck language set to German (Germany)."
		with (
			patch.object(plugin, "choose_language", return_value="de_DE"),
			patch.object(plugin_instance, "prepare") as prepare,
		):
			plugin_instance.toggle()
			prepare.assert_called_once_with("de_DE", None)
			assert options["lastLanguage"] == "de_DE"
		plugin_instance.ready("de_DE", None, root)
		assert plugin_instance.override == "de_DE" and messages[-1] == manual
		assert plugin.config.conf["spellcheck"]["lastLanguage"] == "de_DE"
		plugin_instance.script_report_language(None)
		assert messages[-1] == "Using temporary language. German (Germany)."
		assert plugin_instance.override == "de_DE" and not plugin_instance.busy
		with patch.object(plugin.winUser, "getKeyboardLayout", return_value=0x04090409) as layout:
			plugin_instance.toggle()
			layout.assert_called_once_with(obj.windowThreadID)
			assert plugin_instance.override is None
			assert messages[-1] == "Following keyboard language. English (United States)."

		def check_last(dialog):
			load_picker(dialog)
			assert dialog.selection().tag == "de_DE" and len(dialog.matches) == 114
			dialog.query.SetValue("eng")
			assert dialog.selection().tag.startswith("en_")
			dialog.query.SetValue("")
			assert dialog.selection().tag == "de_DE"
			return wx.ID_CANCEL

		plugin.gui.displayDialogAsModal = check_last
		plugin_instance.toggle()
		assert plugin_instance.override is None
		plugin_instance.script_report_language(None)
		assert messages[-1] == "Following keyboard language. English (United States)."
		with patch.dict(options, lastLanguage="en_US"):
			plugin_instance.downloaded("de_DE", True, None)
			assert options["lastLanguage"] == "en_US"
		assert plugin_instance.override == "de_DE" and messages[-1] == "Dictionary downloaded. " + manual
		plugin.config.conf["spellcheck"]["language"] = "ar"
		with patch.object(plugin.winUser, "getKeyboardLayout") as layout:
			plugin_instance.toggle()
			layout.assert_not_called()
			assert messages[-1] == "Using profile language. Arabic."
			plugin_instance.script_report_language(None)
			assert messages[-1] == "Using profile language. Arabic."
			layout.assert_not_called()
		plugin.config.conf["spellcheck"]["language"] = ""
		plugin_instance.ready("de_DE", None, root)
		with patch.object(plugin.winUser, "getKeyboardLayout", return_value=0):
			plugin_instance.toggle()
			assert (
				messages[-1] == "Following keyboard language. Spellcheck will ask you to choose a language."
			)
		plugin_instance.downloaded("de_DE", True, OSError)
		assert plugin_instance.override is None and not plugin_instance.busy
		assert messages[-1].startswith("Download failed")
	print("Manual, downloaded, keyboard, profile and unavailable language announcements passed", flush=True)

	options = plugin.config.conf["spellcheck"]
	locales = {0x0409: "en_US", 0x0809: "en_GB", 0x0407: "de_DE", 0x3C01: "ar_BH", 0x0401: "ar_SA"}
	with patch.object(plugin.languageHandler, "windowsLCIDToLocaleName", side_effect=locales.get):
		with KeyboardDialog(frame, {}, True) as keyboard_dialog:
			print("Loaded Windows inputs:", keyboard_dialog.items.GetStrings(), flush=True)
			if "04070809" in keyboard_dialog.keys:
				assert "de_DE" in keyboard_dialog.row("04070809")

		def accept_german(dialog):
			load_picker(dialog)
			assert dialog.keyboard == "04070809" and dialog.selection().tag == "de_DE"
			assert dialog.matches[0].tag == "" and "en_GB" in dialog.GetTitle()
			return wx.ID_OK

		plugin.gui.displayDialogAsModal = accept_german
		with patch.object(plugin.winUser, "getKeyboardLayout", return_value=0x04070809) as active:
			assert plugin_instance.spelling_language(obj) == ("en_GB", "input")
			with patch.object(plugin_instance, "later", side_effect=lambda f, *args: f(*args)):
				plugin_instance.script_map_keyboard(None)
			assert options["keyboardMappings"] == "04070809:de_DE" and not plugin_instance.busy
			assert plugin_instance.override is None
			assert plugin_instance.language_status() == "Using keyboard mapping. de_DE."
			select()
			with patch.object(plugin_instance, "prepare") as prepare:
				plugin_instance.check()
				assert prepare.call_args.args[0] == "de_DE"
			options["language"] = "ar"
			assert plugin_instance.spelling_language(obj) == ("ar", "profile")
			plugin_instance.override = "en_US"
			assert plugin_instance.spelling_language(obj) == ("en_US", "temporary")
			plugin_instance.override = None
			options["language"] = ""
			active.return_value = 0x08090809
			assert plugin_instance.spelling_language(obj) == ("en_GB", "input")
			active.return_value = 0x04013C01
			assert plugin_instance.spelling_language(obj) == ("ar", "input")
			active.return_value = 0x04090409
			assert plugin_instance.spelling_language(obj) == ("en_US", "input")
			active.return_value = 0x04070809
			plugin.gui.displayDialogAsModal = lambda d: wx.ID_CANCEL
			plugin_instance.map_keyboard("04070809")
			assert options["keyboardMappings"] == "04070809:de_DE"
			with patch.object(plugin, "choose_language", return_value=""):
				plugin_instance.map_keyboard("04070809")
			assert options["keyboardMappings"] == ""
			options["preferLayout"] = True
			assert plugin_instance.language_status() == "Following keyboard layout. de_DE."
			active.return_value = 0x04090409
			assert plugin_instance.language_status() == "Following keyboard layout. en_US."
			active.return_value = 0x04013C01
			assert plugin_instance.language_status() == "Following keyboard layout. ar."
			active.return_value = 0xF0010809
			assert plugin_instance.language_status() == "Following keyboard language. en_GB."
			options["preferLayout"] = False
		with patch.object(plugin.keyboards, "loaded", return_value=["04070809", "04090409"]):
			assert panel.prefer_layout.GetParent() == panel and not panel.prefer_layout.GetValue()
			panel.prefer_layout.SetValue(True)

			def cancel_mapping(dialog):
				assert not any(isinstance(c, wx.CheckBox) for c in dialog.GetChildren())
				assert "de_DE" in dialog.items.GetStringSelection()
				dialog.mappings["04070809"] = "en_CA"
				return wx.ID_CANCEL

			plugin.gui.displayDialogAsModal = cancel_mapping
			panel.map_keyboards(None)
			assert not panel.mappings and panel.prefer_layout.GetValue()
			assert not options["preferLayout"]
			panel.onSave()
			assert options["preferLayout"]
			reopened = SpellcheckSettings(frame)
			reopened.makeSettings(wx.BoxSizer(wx.VERTICAL))
			assert reopened.prefer_layout.GetValue()
			reopened.Destroy()
			panel.prefer_layout.SetValue(False)

			def configure(dialog):
				if isinstance(dialog, LanguageDialog):
					return accept_german(dialog)
				assert dialog.current() == "04070809" and not dialog.reset.IsEnabled()
				assert "en_GB (en_GB)" in dialog.items.GetStringSelection()
				dialog.choose()
				assert dialog.reset.IsEnabled() and dialog.mappings == {"04070809": "de_DE"}
				dialog.clear()
				assert not dialog.mappings
				dialog.choose()
				return wx.ID_OK

			plugin.gui.displayDialogAsModal = configure
			panel.map_keyboards(None)
			assert options["keyboardMappings"] == ""
			panel.onSave()
			assert options["keyboardMappings"] == "04070809:de_DE"
			assert not options["preferLayout"]
			panel.mappings = {}
			panel.onSave()
		print(
			"Keyboard command, mapping settings, selection check, reset, priority and automatic detection passed",
			flush=True,
		)

	def review_action(dialog):
		assert dialog.word.text == "freind"
		with patch.object(plugin.winUser, "getKeyboardLayout", return_value=0) as layout:
			plugin_instance.script_report_language(None)
			layout.assert_not_called()
			assert "en_US" in messages[-1]
		dialog.review.replace(dialog.word, "friend")
		dialog.result = "apply"
		return wx.ID_OK

	plugin.gui.displayDialogAsModal = review_action
	select()
	plugin_instance.script_spellcheck_text(None)
	deadline = time.monotonic() + 8

	def poll():
		if not plugin_instance.busy or time.monotonic() > deadline:
			app.ExitMainLoop()
		else:
			wx.CallLater(20, poll)

	wx.CallAfter(poll)
	app.MainLoop()
	assert edit.GetValue() == "  friend 🙂\n", ascii((messages, edit.GetValue()))
	assert not plugin_instance.busy
	# Simulate a clipboard failure. Retain the choices but never type or save words.
	copied = []

	def copy_action(dialog):
		with (
			patch.object(wx.Window, "FindFocus", return_value=dialog.items),
			patch.object(dialog, "EndModal") as end,
		):
			plugin.ReviewKeys().script_copy_corrected_text(None)
			end.assert_called_once_with(wx.ID_OK)
			assert dialog.result == "copy"
		return wx.ID_OK

	plugin.gui.displayDialogAsModal = copy_action
	plugin.api.copyToClip = lambda s: copied.append(s) or False
	retry = []
	plugin_instance.later = lambda *args: retry.append(args)
	plugin_instance.show_review("en_US", selection, review)
	assert copied == ["friend teh"] and len(retry) == 1
	with patch.object(plugin.api, "copyToClip", side_effect=OSError("busy")):
		plugin_instance.show_review("en_US", selection, review)
		assert len(retry) == 2 and retry[-1][-1] is review
	assert not (plugin_instance.root / "en_US.dic").exists()
	plugin.api.copyToClip = lambda s: True
	plugin_instance.show_review("en_US", selection, review)
	assert not (plugin_instance.root / "en_US.dic").exists()
	assert edit.GetValue() == "  friend 🙂\n"
	plugin_instance.lock_changed(True)
	assert plugin_instance.cancel.is_set()
	# Deliver an old result after an unlock and a new command. Close only the old handle.
	assert plugin_instance.start()
	closed = []
	delivered = []
	pending = []
	with patch.object(wx, "CallAfter", side_effect=lambda *args: pending.append(args)):
		plugin_instance.submit(lambda: (NS(close=lambda: closed.append(True)), review), delivered.append)
		plugin_instance.worker.submit(lambda: None).result(timeout=5)
	plugin_instance.lock_changed(True)
	assert plugin_instance.start()
	callback, result = pending.pop()
	callback(result)
	assert closed == [True] and not delivered and plugin_instance.busy
	plugin_instance.terminate()
	assert not plugin.NVDASettingsDialog.categoryClasses
	frame.Destroy()
	app.Yield()
	print("Review, spelling aloud, settings, worker, apply and unload passed", flush=True)


if __name__ == "__main__":
	with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
		exercise(Path(tmp) / "اختبار")

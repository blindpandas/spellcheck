"""Use fake Windows, IA2 and keyboard objects. Never send input or use the real clipboard."""

import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch


class PasteTests(unittest.TestCase):
	def setUp(self):
		path = Path(__file__).resolve().parents[1] / "addon/globalPlugins/spellcheck"
		package = types.ModuleType("test_plugin")
		package.__path__ = [str(path)]
		self.info = NS(
			text="freind\nagain",
			isCollapsed=False,
			_startObj=NS(IA2UniqueID=-22),
			_endObj=NS(IA2UniqueID=-23),
			_start=NS(_startOffset=0),
			_end=NS(_endOffset=5),
		)
		self.obj = NS(
			isProtected=False,
			isBelowLockScreen=False,
			hasFocus=True,
			states={1},
			IA2UniqueID=-10,
			processID=3,
			windowHandle=7,
			appModule=NS(appName="msedge"),
			makeTextInfo=Mock(return_value=self.info),
		)
		self.gui = NS(hwndFocus=7)
		self.api = NS(
			getFocusObject=Mock(return_value=self.obj),
			copyToClip=Mock(return_value=True),
			getClipData=Mock(return_value="friend\r\nagain"),
		)
		self.win = NS(
			getClassName=lambda hwnd: "Chrome_RenderWidgetHostHWND",
			getForegroundWindow=Mock(return_value=4),
			getAncestor=lambda hwnd, kind: 4,
			GA_ROOT=2,
			getWindowThreadProcessID=lambda hwnd: (3, 5),
			getGUIThreadInfo=lambda thread: self.gui,
			getAsyncKeyState=Mock(return_value=0),
			VK_SHIFT=16,
			VK_MENU=18,
			VK_CONTROL=17,
			VK_RETURN=13,
			VK_SPACE=32,
			VK_LWIN=91,
			VK_RWIN=92,
		)
		self.gesture = Mock()
		modules = {
			"test_plugin": package,
			"api": self.api,
			"winUser": self.win,
			"globalVars": NS(appArgs=NS(secure=False)),
			"textInfos": NS(POSITION_SELECTION="selection"),
			"controlTypes": NS(State=NS(EDITABLE=1, READONLY=2)),
			"NVDAObjects.behaviors": NS(EditableTextBase=str),
			"NVDAObjects.IAccessible.ia2TextMozilla": NS(MozillaCompoundTextInfo=NS),
			"utils.security": NS(isRunningOnSecureDesktop=lambda: False),
			"winAPI.sessionTracking": NS(isLockScreenModeActive=lambda: False),
			"winBindings": NS(user32=None),
			"keyboardHandler": NS(KeyboardInputGesture=self.gesture),
		}
		self.enterContext(patch.dict(sys.modules, modules))
		from test_plugin.selection import Selection

		self.selection = Selection.capture()
		self.assertTrue(self.selection.browser)
		self.assertFalse(self.selection.native)

	def test_paste_once(self):
		self.assertTrue(self.selection.paste("friend\nagain"))
		self.api.copyToClip.assert_called_once_with("friend\r\nagain")
		self.gesture.assert_called_once_with([(17, False)], 86, 0, False)
		self.gesture.return_value.send.assert_called_once_with()

	def test_wait_for_apply_keys_without_touching_clipboard(self):
		for held in [17, ord("R"), 13, 32, 18, ord("V")]:
			self.win.getAsyncKeyState.side_effect = lambda key, held=held: 0x8000 if key == held else 0
			self.assertFalse(self.selection.browser_ready())
			self.assertFalse(self.selection.paste("friend\nagain"))
		self.api.copyToClip.assert_not_called()
		self.gesture.return_value.send.assert_not_called()
		self.win.getAsyncKeyState.side_effect = None
		self.assertTrue(self.selection.browser_ready())

	def test_no_clipboard_for_changed_or_protected_selection(self):
		for target, key, value in (
			(self.info._start, "_startOffset", 2),
			(self.info._endObj, "IA2UniqueID", -31),
			(self.info, "text", "changed"),
			(self.info, "isCollapsed", True),
			(self.obj, "IA2UniqueID", -11),
			(self.obj, "hasFocus", False),
			(self.obj, "states", {1, 2}),
			(self.obj, "isProtected", True),
			(self.obj, "isBelowLockScreen", True),
			(self.gui, "hwndFocus", 4),
			(self.win.getForegroundWindow, "return_value", 77),
		):
			with self.subTest(key=key), patch.object(target, key, value):
				self.assertFalse(self.selection.paste("friend\nagain"))
		self.api.copyToClip.assert_not_called()
		self.gesture.return_value.send.assert_not_called()

	def test_no_gesture_on_clipboard_or_focus_race(self):
		self.api.copyToClip.return_value = False
		self.assertFalse(self.selection.paste("friend\nagain"))
		self.api.copyToClip.return_value = True
		self.api.getClipData.return_value = "changed"
		self.assertFalse(self.selection.paste("friend\nagain"))
		self.api.getClipData.return_value = "friend\r\nagain"
		self.win.getAsyncKeyState.return_value = 0x8000
		self.assertFalse(self.selection.paste("friend\nagain"))
		self.win.getAsyncKeyState.return_value = 0
		self.api.copyToClip.side_effect = lambda text: setattr(self.obj, "hasFocus", False) or True
		self.assertFalse(self.selection.paste("friend\nagain"))
		self.gesture.return_value.send.assert_not_called()

	def test_same_window_different_field_after_clipboard_read(self):
		def read_clipboard():
			self.obj.IA2UniqueID = -30
			return "friend\r\nagain"

		self.api.getClipData.side_effect = read_clipboard
		self.assertFalse(self.selection.paste("friend\nagain"))
		self.gesture.return_value.send.assert_not_called()

	def test_unsupported_editor_manual_copy_only(self):
		self.obj.appModule.appName = "other"
		selection = type(self.selection).capture()
		self.assertIsNone(selection.browser)
		self.assertFalse(selection.paste("friend\nagain"))
		self.api.copyToClip.assert_not_called()

	def test_read_only_browser_field(self):
		# Even if an editable state remains, read-only takes precedence.
		self.obj.states = {1, 2}
		selection = type(self.selection).capture()
		self.assertIsNone(selection.browser)
		self.assertFalse(selection.paste("friend\nagain"))
		self.api.copyToClip.assert_not_called()
		self.gesture.return_value.send.assert_not_called()
		self.obj.states = {2}
		self.obj.makeTextInfo.reset_mock()
		with self.assertRaises(PermissionError):
			type(self.selection).capture()
		self.obj.makeTextInfo.assert_not_called()

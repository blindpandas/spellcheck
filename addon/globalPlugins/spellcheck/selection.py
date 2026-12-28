# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Capture editable text and guard writes against focus or selection drift."""

import ctypes
from dataclasses import dataclass

import api
import controlTypes
import globalVars
import textInfos
import winUser
from NVDAObjects.behaviors import EditableTextBase
from utils.security import isRunningOnSecureDesktop
from winAPI.sessionTracking import isLockScreenModeActive
from winBindings import user32

from .webtext import MAX_SELECTION_LENGTH, clipboard_text, selected_text

EDIT_CLASSES = {"edit", "richedit", "richedit20w", "richedit50w", "richeditd2d", "richeditd2dpt"}
EM_GETSEL, EM_REPLACESEL, EM_GETLIMITTEXT = 0xB0, 0xC2, 0xD5
ES_PASSWORD, ES_READONLY = 0x20, 0x800


def blocked():
	"""Check again on delayed callbacks because Windows can lock during a review."""
	return globalVars.appArgs.secure or isRunningOnSecureDesktop() or isLockScreenModeActive()


def allowed(obj):
	"""Reject protected objects before asking any text provider for a selection."""
	return (
		not blocked()
		and obj is not None
		and not obj.isProtected
		and not obj.isBelowLockScreen
		and (isinstance(obj, EditableTextBase) or controlTypes.State.EDITABLE in obj.states)
	)


def send(hwnd, message, w=0, l=0):
	result = ctypes.c_size_t()
	# Abort if hung or destroyed. No keyboard injection or clipboard round trip.
	if not user32.SendMessageTimeout(hwnd, message, w, l, 0x22, 500, ctypes.byref(result)):
		raise OSError("Unresponsive editor")
	return result.value


def offsets(hwnd):
	"""Read both 32-bit outputs. The packed return value truncates large offsets."""
	start, end = ctypes.c_uint32(), ctypes.c_uint32()
	send(hwnd, EM_GETSEL, ctypes.addressof(start), ctypes.addressof(end))
	return start.value, end.value


def native_range(obj):
	"""Allow direct replacement only in a focused, writable Windows edit control."""
	hwnd = obj.windowHandle
	if (
		winUser.getClassName(hwnd).lower() not in EDIT_CLASSES
		or winUser.getGUIThreadInfo(0).hwndFocus != hwnd
		or winUser.getWindowThreadProcessID(hwnd)[0] != obj.processID
		or winUser.getWindowStyle(hwnd) & (ES_READONLY | ES_PASSWORD)
		or controlTypes.State.READONLY in obj.states
	):
		return None
	start, end = offsets(hwnd)
	return (start, end) if end > start else None


def browser_range(obj, info):
	"""Identify a focused browser field and both IA2 endpoints, including repeated text."""
	try:
		if obj.appModule.appName not in {"msedge", "chrome", "firefox", "brave", "vivaldi", "opera"}:
			return None
		from NVDAObjects.IAccessible.ia2TextMozilla import MozillaCompoundTextInfo

		if (
			not isinstance(info, MozillaCompoundTextInfo)
			or info.isCollapsed
			or not obj.hasFocus
			or controlTypes.State.EDITABLE not in obj.states
			or controlTypes.State.READONLY in obj.states
			or not obj.IA2UniqueID
		):
			return None
		hwnd = obj.windowHandle
		foreground = winUser.getForegroundWindow()
		focus = winUser.getGUIThreadInfo(0).hwndFocus
		if (
			not foreground
			or not focus
			or focus not in (hwnd, foreground)
			or winUser.getAncestor(hwnd, winUser.GA_ROOT) != foreground
			or winUser.getWindowThreadProcessID(hwnd)[0] != obj.processID
		):
			return None
		# Compound ranges can begin and end in different paragraphs. Never
		# compare text alone or try to restore a selection that has moved.
		start = (info._startObj.IA2UniqueID, info._start._startOffset)
		end = (info._endObj.IA2UniqueID, info._end._endOffset)
		if not start[0] or not end[0] or min(start[1], end[1]) < 0 or start == end:
			return None
		return focus, obj.IA2UniqueID, start, end
	except Exception:  # noqa: BLE001 - optional IA2 metadata, fall back to manual copy
		return None


@dataclass
class Selection:
	"""Snapshot of the editor and exact text. Native offsets use UTF-16 code units."""

	obj: object
	text: str
	window: int
	foreground: int
	native: tuple | None
	browser: tuple | None = None

	@classmethod
	def capture(cls):
		"""Retain original whitespace. Uncertain native ranges still allow review and copy."""
		obj = api.getFocusObject()
		if not allowed(obj):
			raise PermissionError
		hwnd = obj.windowHandle
		if winUser.getClassName(hwnd).lower() in EDIT_CLASSES and winUser.getWindowStyle(hwnd) & ES_PASSWORD:
			raise PermissionError
		info = obj.makeTextInfo(textInfos.POSITION_SELECTION)
		text = selected_text(info)
		if not text or not text.strip():
			raise LookupError
		if len(text) > MAX_SELECTION_LENGTH:
			raise OverflowError
		if "\0" in text:
			raise ValueError
		try:
			native = native_range(obj)
			if native:
				# Reject a truncated TextInfo. Windows may expose CRLF as a single offset.
				units = len(text.encode("utf-16-le")) // 2
				newlines = text.count("\n") - text.count("\r\n")
				if native[1] - native[0] not in {units, units + newlines, units - text.count("\r\n")}:
					native = None
		except OSError:
			native = None
		browser = None if native else browser_range(obj, info)
		return cls(obj, text, hwnd, winUser.getForegroundWindow(), native, browser)

	def focused_editor(self):
		"""Return only the original, still accessible editor."""
		obj = api.getFocusObject()
		if (
			not allowed(obj)
			or self.foreground != winUser.getForegroundWindow()
			or self.window != obj.windowHandle
			or self.obj != obj
			or self.obj.processID != obj.processID
		):
			return None
		# A control can enable password mode without changing its window handle.
		if (
			winUser.getClassName(self.window).lower() in EDIT_CLASSES
			and winUser.getWindowStyle(self.window) & ES_PASSWORD
		):
			return None
		return obj

	def current(self):
		"""Recheck privacy and identity before reading the selected text again."""
		obj = self.focused_editor()
		if obj is None:
			return False
		# Identical words at different positions are different selections.
		if self.native and native_range(obj) != self.native:
			return False
		info = obj.makeTextInfo(textInfos.POSITION_SELECTION)
		if self.browser and self.browser != browser_range(obj, info):
			return False
		return self.text == selected_text(info)

	def browser_focused(self):
		"""A change of focus can also make the original selection disappear."""
		obj = self.focused_editor()
		return (
			self.browser is not None
			and obj is not None
			and obj.hasFocus
			and obj.IA2UniqueID == self.browser[1]
			and controlTypes.State.EDITABLE in obj.states
			and controlTypes.State.READONLY not in obj.states
			and winUser.getGUIThreadInfo(0).hwndFocus == self.browser[0]
		)

	def browser_ready(self):
		"""Allow the review keys to come up and browser focus to settle before any clipboard write."""
		keys = (
			winUser.VK_CONTROL,
			winUser.VK_SHIFT,
			winUser.VK_MENU,
			winUser.VK_LWIN,
			winUser.VK_RWIN,
			winUser.VK_RETURN,
			winUser.VK_SPACE,
			ord("R"),
			ord("V"),
		)
		return self.browser_focused() and not any(winUser.getAsyncKeyState(key) & 0x8000 for key in keys)

	def paste(self, text):
		"""After explicit consent, request one plain-text paste. Never retry a sent gesture."""
		if not self.browser or self.native or not text or "\0" in text:
			return False
		from keyboardHandler import KeyboardInputGesture

		try:
			# A literal "v" may require AltGr or be unmapped on a non-Latin layout.
			gesture = KeyboardInputGesture([(winUser.VK_CONTROL, False)], ord("V"), 0, False)
			payload = clipboard_text(text)
			if not self.current() or not self.browser_ready() or not api.copyToClip(payload):
				return False
			# Clipboard handlers can change the focus, selection or clipboard contents.
			if not self.current() or api.getClipData() != payload or not self.browser_ready():
				return False
		except Exception:  # noqa: BLE001 - preserve corrections if the provider or clipboard disappeared
			return False
		gesture.send()
		return True

	def replace(self, text):
		"""Request one undoable edit and check the resulting caret without touching the clipboard."""
		if not self.native or "\0" in text or self.focused_editor() is None:
			return False
		limit = send(self.window, EM_GETLIMITTEXT)
		length = send(self.window, 0xE)  # WM_GETTEXTLENGTH
		if winUser.getClassName(self.window).lower() == "edit":
			text = text.replace("\r\n", "\n").replace("\n", "\r\n")
		size = len(text.encode("utf-16-le")) // 2
		start, end = self.native
		if limit and length - (end - start) + size > limit:
			return False
		buffer = ctypes.create_unicode_buffer(text, size + 1)
		# Length queries can block. Read the actual selection again after those queries,
		# even if the editor changed its contents without moving the endpoints.
		if not self.current() or native_range(self.obj) != self.native:
			return False
		send(self.window, EM_REPLACESEL, 1, ctypes.addressof(buffer))
		# RichEdit may represent a CRLF line break as one character.
		after = offsets(self.window)
		return after[0] == after[1] and after[0] - start in (size, size - text.count("\r\n"))

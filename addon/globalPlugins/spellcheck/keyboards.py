# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Read Windows input profiles without loading or activating a keyboard."""

import ctypes
import re
from functools import lru_cache

from . import language_dictionary as store


def identifier(handle):
	# HKL is pointer-sized. Its two 16-bit components may be sign extended on x64.
	return f"{handle & 0xFFFFFFFF:08X}" if handle and handle & 0xFFFFFFFF else None


def loaded():
	"""GetKeyboardLayoutList enumerates loaded inputs, including the inactive ones."""
	get_list = ctypes.WinDLL("user32", use_last_error=True).GetKeyboardLayoutList
	get_list.argtypes = (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
	get_list.restype = ctypes.c_int
	count = get_list(0, None)
	if count <= 0:
		return []
	buffer = (ctypes.c_void_p * count)()
	size = get_list(count, buffer)
	return list(dict.fromkeys(key for hkl in buffer[:size] if (key := identifier(hkl))))


def parse(value):
	"""Only accept known dictionary tags and a complete input profile key."""
	result = {}
	for pair in value.split("|"):
		key, _, tag = pair.partition(":")
		if re.fullmatch("[0-9A-F]{8}", key) and key != "00000000" and tag in store.TAGS:
			result[key] = tag
	return result


def serialize(mappings):
	"""Sort keys so saving an unchanged profile produces a stable configuration value."""
	return "|".join(f"{key}:{tag}" for key, tag in sorted(mappings.items()))


def locale(code, lookup):
	"""A missing Windows locale is a normal fallback case for custom inputs."""
	try:
		return lookup(int(code, 16)) if code != "0000" else None
	except (OSError, RuntimeError, ValueError):
		return None


@lru_cache(maxsize=256)
def layout_name(code):
	"""Only infer standard layouts with a matching Windows keyboard registration."""
	import winreg

	# Special layout handles, IMEs and language-specific variants aren't locale IDs.
	if code == "0000" or code[0] in "DEF":
		return None
	try:
		path = "SYSTEM\\CurrentControlSet\\Control\\Keyboard Layouts\\0000" + code
		with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
			name, kind = winreg.QueryValueEx(key, "Layout Text")
			if kind == winreg.REG_SZ and name:
				return name
	except OSError:
		pass
	return None


def resolve(key, mappings, prefer_layout, lookup):
	"""Return a dictionary and its source for automatic mode."""
	if not key:
		return None, "input"
	if key in mappings:
		return mappings[key], "mapping"
	# Report the preferred source even when both identifiers select the same language.
	if prefer_layout and layout_name(key[:4]):
		tag = store.resolve(locale(key[:4], lookup))
		if tag:
			return tag, "layout"
	return store.resolve(locale(key[4:], lookup)), "input"

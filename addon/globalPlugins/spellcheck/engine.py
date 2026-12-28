# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Small binding to Hunspell's C API. A dictionary is owned by one worker at a time."""

import codecs
import ctypes as c
from functools import lru_cache
from pathlib import Path

from . import language_dictionary as store
from .review import MAX_WORD_LENGTH, normalized

Strings = c.POINTER(c.c_char_p)


@lru_cache(maxsize=1)
def _load():
	path = Path(__file__).parent / "native" / "spellcheck-hunspell.dll"
	# No current-directory or PATH dependency lookup.
	lib = c.CDLL(str(path.resolve()), winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
	handle, word, number = c.c_void_p, c.c_char_p, c.c_int
	signatures = {
		"get_library_version": (word,),
		"create": (handle, word, word),
		"destroy": (None, handle),
		"get_dic_encoding": (word, handle),
		"spell": (number, handle, word),
		"suggest": (number, handle, c.POINTER(Strings), word),
		"free_list": (None, handle, c.POINTER(Strings), number),
		"add": (number, handle, word),
		"remove": (number, handle, word),
	}
	for name, (result, *args) in signatures.items():
		fn = getattr(lib, "Hunspell_" + name)
		fn.restype, fn.argtypes = result, args
	if lib.Hunspell_get_library_version() != b"1.7.6":
		raise RuntimeError("Unexpected engine version")
	return lib


def native_path(path):
	"""Use the engine's UTF-8 Windows wide-path support for local dictionary paths."""
	path = str(path.resolve())
	if path.startswith("\\\\"):
		raise ValueError("Dictionaries require a local Windows path")
	return ("\\\\?\\" + path).encode("utf-8")


class Dictionary:
	"""Own a single native handle and one locale's personal words for a review."""

	def __init__(self, path, root=None, tag=None):
		self.lib = _load()
		self.handle = self.lib.Hunspell_create(
			native_path(path.with_suffix(".aff")), native_path(path.with_suffix(".dic"))
		)
		if not self.handle:
			raise OSError("Unable to initialize dictionary")
		try:
			self.encoding = codecs.lookup(
				self.lib.Hunspell_get_dic_encoding(self.handle).decode("ascii")
			).name
			self.personal = set()
			self.excluded = set()
			if root is not None:
				for suffix, target, operation in (
					("dic", self.personal, self.lib.Hunspell_add),
					("exc", self.excluded, self.lib.Hunspell_remove),
				):
					for value in store.read_words(store.personal(root, tag, suffix)):
						word = normalized(value)
						if not word or len(word) > MAX_WORD_LENGTH or "\0" in word:
							continue
						target.add(word)
						try:
							operation(self.handle, word.encode(self.encoding))
						except UnicodeEncodeError:
							pass
		except Exception:
			self.close()
			raise

	def close(self):
		"""Destroy the handle once, after all queued calls have finished."""
		if self.handle:
			self.lib.Hunspell_destroy(self.handle)
			self.handle = None

	def check(self, word):
		"""Legacy exclusions take precedence, including words outside the engine encoding."""
		if not self.handle:
			raise RuntimeError("Dictionary closed")
		if word in self.excluded:
			return False
		if word in self.personal:
			return True
		if len(word) > MAX_WORD_LENGTH or "\0" in word:
			return False
		try:
			return bool(self.lib.Hunspell_spell(self.handle, word.encode(self.encoding)))
		except UnicodeEncodeError:
			return False

	def suggest(self, word):
		"""Copy strings to Python and release the entire native list even on decoding errors."""
		if not self.handle or len(word) > MAX_WORD_LENGTH or "\0" in word:
			return []
		values = Strings()
		try:
			raw = word.encode(self.encoding)
		except UnicodeEncodeError:
			return []
		count = self.lib.Hunspell_suggest(self.handle, c.byref(values), raw)
		try:
			return [values[i].decode(self.encoding) for i in range(count)]
		finally:
			if values:
				self.lib.Hunspell_free_list(self.handle, c.byref(values), count)


def validate(path):
	"""Require a recognizable entry before publishing a newly staged pair."""
	dictionary = Dictionary(path)
	try:
		# Hunspell can return a handle even if opening a file failed.
		with path.with_suffix(".dic").open("rb") as f:
			next(f)
			for i, line in enumerate(f):
				if i >= 300:
					break
				word = line.decode(dictionary.encoding).split("/")[0].strip().split("\t")[0]
				if word and dictionary.check(word):
					return
		raise ValueError("Dictionary failed self-test")
	finally:
		dictionary.close()

# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Selection review independent of NVDA, the spelling provider and persistent storage."""

import re
import unicodedata
from dataclasses import dataclass

MAX_WORD_LENGTH = 128


@dataclass(frozen=True, slots=True)
class Word:
	"""An occurrence in the original selection, distinct from other copies of its text."""

	start: int
	end: int
	text: str

	@property
	def preview(self):
		"""Keep one unbroken string from flooding speech or the review list."""
		if len(self.text) <= MAX_WORD_LENGTH:
			return self.text
		half = MAX_WORD_LENGTH // 2
		return self.text[:half] + "…" + self.text[-half:]


def words(text):
	"""Keep offsets in the original Python string, including combining marks and emoji."""
	start = None
	for pos, char in enumerate(text):
		if char.isalpha():
			if start is None:
				start = pos
		elif start is not None:
			if unicodedata.category(char).startswith("M"):
				continue
			if char in "'’\u200c\u200d" and pos + 1 < len(text) and text[pos + 1].isalpha():
				continue
			yield Word(start, pos, text[start:pos])
			start = None
	if start is not None:
		yield Word(start, len(text), text[start:])


def normalized(text):
	"""Normalize only for lookup. Changing the source would invalidate character offsets."""
	return unicodedata.normalize("NFC", text.replace("’", "'"))


def valid_suggestion(text):
	"""Only offer replacements that can be displayed and inserted on one line."""
	return bool(text) and not re.search(r"[\x00-\x1f\u2028\u2029]", text)


# Require whitespace after a period to keep decimals and domains together.
_BOUNDARY = re.compile(r"""[\r\n\u2028\u2029]+|[.!?…؟۔。！？।]+["'”’»)\]]*(?=\s|$)|[。！？؟۔।]+""")


class Review:
	"""Keep pending decisions separate from the editor, clipboard and on-disk lists."""

	def __init__(self, text, dictionary, cancelled=lambda: False):
		self.text = text
		self.excluded = frozenset(getattr(dictionary, "excluded", ()))
		self.errors = []
		self.changes = {}
		self.additions = set()
		cache = {}
		for word in words(text):
			if cancelled():
				raise InterruptedError
			key = normalized(word.text)
			if key not in cache:
				cache[key] = dictionary.check(key)
			if not cache[key]:
				self.errors.append(word)
				if len(self.errors) > 5000:
					raise OverflowError

	def context(self, word):
		"""Speak only the original selection, even after staging a replacement."""
		start = max(0, word.start - 300)
		end = min(len(self.text), word.end + 300)
		left, right = start, end
		for match in _BOUNDARY.finditer(self.text, start, end):
			if match.end() <= word.start:
				left = match.end()
			elif match.start() >= word.end:
				right = match.end()
				break
		prefix = "… " if left == start and start else ""
		suffix = " …" if right == end and end < len(self.text) else ""
		context = self.text[left : word.start] + word.preview + self.text[word.end : right]
		return prefix + context.strip() + suffix

	def clear(self, word):
		"""Backspace restores the original occurrence and cancels any pending addition."""
		self.changes.pop(word, None)
		self.additions.discard(word)

	def replace(self, word, suggestion):
		"""Stage a replacement for this occurrence only."""
		if not valid_suggestion(suggestion):
			raise ValueError("Invalid suggestion")
		self.clear(word)
		self.changes[word] = suggestion

	def add(self, word):
		"""Mark a word for Ctrl+R. Copy and cancel leave the personal dictionary alone."""
		self.clear(word)
		self.additions.add(word)

	def ignore(self, word):
		"""Remove exact matches and return the next surviving row, or the last row."""
		for other in self.errors:
			if other.text == word.text:
				self.clear(other)
		self.errors = [other for other in self.errors if other.text != word.text]
		# Removing earlier duplicates shifts the index of the word after this one.
		before = sum(other.start < word.start for other in self.errors)
		return min(before, len(self.errors) - 1) if self.errors else None

	def render(self):
		"""Splice in original offset order to retain untouched whitespace and punctuation."""
		chunks = []
		cursor = 0
		for word in self.errors:
			if word not in self.changes:
				continue
			if word.start < cursor or self.text[word.start : word.end] != word.text:
				raise ValueError("Invalid range")
			chunks.extend((self.text[cursor : word.start], self.changes[word]))
			cursor = word.end
		chunks.append(self.text[cursor:])
		return "".join(chunks)

	def personal_words(self):
		"""Collapse repeated staged additions only when preparing the dictionary update."""
		return {normalized(word.text) for word in self.additions}

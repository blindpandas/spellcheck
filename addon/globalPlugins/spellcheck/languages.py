# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Search and order dictionary choices independently of the NVDA controls."""

import unicodedata
from dataclasses import dataclass

from . import language_dictionary as store


def normalize(value):
	# Keep Arabic/Persian base letters, fold accents and treat both en-GB and en_GB as words.
	return "".join(
		c if c.isalnum() else " "
		for c in unicodedata.normalize("NFKD", value.casefold())
		if not unicodedata.combining(c)
	).split()


@dataclass(frozen=True)
class Choice:
	"""One searchable row. The automatic option has an empty tag and no file status."""

	tag: str
	name: str
	status: store.Status | None
	keywords: tuple[str, ...]


def choices(describe, english_name, inventory):
	"""Index localized and English names together. Sort by availability before display name."""
	entries = []
	for tag in store.TAGS:
		english = english_name(tag) or ""
		description = describe(tag) or english or tag
		keywords = normalize(f"{description} {english} {tag}")
		if tag.startswith("en_"):
			keywords.append("english")
		if tag == "en_GB":
			keywords.append("uk")
		if tag == "en_US":
			keywords.append("usa")
		entries.append(Choice(tag, description, inventory[store.canonical(tag)], tuple(keywords)))
	return sorted(
		entries,
		key=lambda entry: (
			entry.status.value,
			entry.tag in store.REGIONS,
			entry.name.casefold(),
			entry.tag,
		),
	)


def search(entries, query):
	"""Match word prefixes in any order. Exact language codes take priority over partial names."""
	terms = normalize(query)
	if not terms:
		return list(entries) if not query.strip() else []
	matches = [
		entry
		for entry in entries
		if all(any(word.startswith(term) for word in entry.keywords) for term in terms)
	]
	exact = "_".join(terms)
	return sorted(
		matches,
		key=lambda entry: (
			entry.tag.casefold() != exact,
			entry.tag.partition("_")[0] != exact,
		),
	)

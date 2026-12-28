# Copyright (c) 2021 Blind Pandas Team
# Modified for Spellcheck 2.0 on 2026-12-27. GNU GPL version 2. See COPYING.txt.
"""Only known dictionary pairs may enter the native engine. Downloads never include selected text."""

import hashlib
import json
import os
import tempfile
import time
from enum import IntEnum
from functools import lru_cache
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .review import MAX_WORD_LENGTH, normalized

DATA = Path(__file__).parent / "data"
CATALOG = json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))
PAIRS = CATALOG["pairs"]
REVISION = CATALOG["revision"]
OFFLINE = DATA / "offline"
ORIGIN = "https://raw.githubusercontent.com/LibreOffice/dictionaries/" + REVISION + "/"
# Older English addons shipped these regions as copies of GB or US.
REGIONS = {
	"en_" + r: "en_GB"
	for r in ["AG", "BS", "BW", "BZ", "DK", "GH", "HK", "IE", "IN", "JM", "NA", "NG", "NZ", "SG", "TT", "ZW"]
}
REGIONS["en_PH"] = "en_US"
TAGS = sorted(PAIRS.keys() | REGIONS.keys())
_TAG_BY_NAME = {key.lower(): key for key in TAGS}
BUNDLED = frozenset({"ar", "en_US", "en_GB", "en_CA", "en_AU", "en_ZA"})


def resolve(language):
	"""Prefer a precise tag. Fall back to a lone regional variant only when unambiguous."""
	tag = (language or "").replace("-", "_").lower()
	parts = tag.split("_")
	while parts:
		key = "_".join(parts)
		if key in _TAG_BY_NAME:
			return _TAG_BY_NAME[key]
		parts.pop()
	base = tag.partition("_")[0]
	if not base:
		return None
	variants = [k for k in TAGS if k.partition("_")[0] == base]
	if len(variants) == 1:
		return variants[0]
	return None


def canonical(tag):
	"""Aliases share engine files while keeping separate personal dictionaries."""
	result = REGIONS.get(tag, tag)
	if result not in PAIRS:
		raise ValueError("Unknown dictionary")
	return result


def checked(path, expected):
	"""Use the expected size as a cheap rejection before hashing the contents."""
	size, digest = expected
	return (
		path.is_file()
		and path.stat().st_size == size
		and hashlib.sha256(path.read_bytes()).hexdigest() == digest
	)


def valid(folder, tag):
	"""Both files must match the same pinned revision before either is used."""
	entry = PAIRS[tag]
	return all(checked(folder / f"{tag}.{ext}", entry[ext]) for ext in ("aff", "dic"))


def location(root, language):
	"""A missing bundled file needs repair and must not silently become a download."""
	tag = canonical(language)
	if tag in BUNDLED:
		return OFFLINE
	return root / "packages" / REVISION / tag


def installed(root, language):
	"""Return the verified path stem expected by Hunspell, or None if no pair matches."""
	tag = canonical(language)
	folder = location(root, tag)
	if valid(folder, tag):
		return folder / tag
	# Reuse an exact, previously downloaded legacy pair. Never delete or overwrite old data.
	old = root / "hunspell"
	if valid(old, tag):
		return old / tag
	return None


class Status(IntEnum):
	"""The numeric order is also the display priority in the language picker."""

	DOWNLOADED = 0
	LEGACY = 1
	BUNDLED = 2
	DOWNLOAD = 3
	DAMAGED = 4


@lru_cache(maxsize=256)
def _listed_pair(folder, tag, signature):
	"""Metadata cache for the picker only. Always recheck hashes on actual use or removal."""
	return valid(folder, tag)


def _available(folder, tag):
	"""A read error on one locale should not prevent browsing the remaining languages."""
	try:
		stats = [(folder / f"{tag}.{ext}").stat() for ext in ("aff", "dic")]
		return _listed_pair(folder, tag, tuple((s.st_size, s.st_mtime_ns, s.st_ino) for s in stats))
	except OSError:
		return False


def inventory(root):
	"""Check once per dictionary, regardless of how many regional aliases it has."""
	result = {}
	for tag in PAIRS:
		folder = location(root, tag)
		if _available(folder, tag):
			result[tag] = Status.BUNDLED if folder == OFFLINE else Status.DOWNLOADED
		elif _available(root / "hunspell", tag):
			result[tag] = Status.LEGACY
		else:
			result[tag] = Status.DAMAGED if folder == OFFLINE else Status.DOWNLOAD
	return result


def remove_download(root, tag):
	"""Remove only a verified pair created by this release. Never touch personal or legacy lists."""
	if tag not in PAIRS:
		raise ValueError("Invalid download")
	folder = root / "packages" / REVISION / tag
	if location(root, tag) != folder:
		raise ValueError("This dictionary is bundled")
	for directory in (root, root / "packages", folder.parent, folder):
		if directory.is_symlink() or directory.is_junction():
			raise ValueError("Unexpected dictionary path")
	files = [folder / f"{tag}.{ext}" for ext in ("aff", "dic")]
	if any(f.is_symlink() for f in files) or not valid(folder, tag):
		raise ValueError("Invalid dictionary")
	# Stage both files together. Roll back the first move if the second one fails.
	with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
		first, second = files
		moved = first.rename(Path(temp) / first.name)
		try:
			second.rename(Path(temp) / second.name)
		except OSError:
			moved.rename(first)
			raise
	# Keep unrelated files or a concurrently created directory intact.
	try:
		folder.rmdir()
	except OSError:
		pass


class NoRedirect(HTTPRedirectHandler):
	"""Keep dictionary requests on the original catalog host and path."""

	def redirect_request(self, *args, **kwargs):
		raise OSError("Unexpected redirect")


def _publish(stage, dest, cancelled):
	"""Retry a briefly locked staging directory on the download worker only."""
	delays = (0, 0.05, 0.1, 0.2)
	for attempt, delay in enumerate(delays, start=1):
		if delay:
			time.sleep(delay)
		if cancelled():
			raise InterruptedError
		try:
			stage.rename(dest)
			return
		except PermissionError:
			# Never replace a destination that appeared while we were waiting.
			if attempt == len(delays) or dest.exists():
				raise


def install(root, language, cancelled, validate, opener=None):
	"""Stage, verify and probe both pinned files before publishing their directory."""
	tag = canonical(language)
	dest = location(root, tag)
	if dest == OFFLINE:
		raise OSError("Bundled dictionary needs repair")
	dest.parent.mkdir(parents=True, exist_ok=True)
	entry = PAIRS[tag]
	opener = opener or build_opener(NoRedirect())
	deadline = time.monotonic() + 180
	with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
		stage = Path(temp) / tag
		stage.mkdir()
		for ext in ("aff", "dic"):
			if cancelled():
				raise InterruptedError
			url = ORIGIN + entry["path"] + "." + ext
			size, digest = entry[ext]
			remaining = size
			hasher = hashlib.sha256()
			with opener.open(
				Request(url, headers={"User-Agent": "NVDA-Spellcheck/2.0"}), timeout=15
			) as response:
				if response.status != 200 or response.geturl() != url:
					raise OSError("Unexpected response")
				with (stage / f"{tag}.{ext}").open("xb") as f:
					while True:
						if cancelled():
							raise InterruptedError
						if time.monotonic() > deadline:
							raise TimeoutError
						data = response.read(min(65536, remaining + 1))
						if not data:
							break
						remaining -= len(data)
						if remaining < 0:
							raise ValueError("Oversized download")
						hasher.update(data)
						f.write(data)
			if remaining or hasher.hexdigest() != digest:
				raise ValueError("Incomplete or corrupt dictionary")
		validate(stage / tag)
		if cancelled():
			raise InterruptedError
		if dest.exists():
			if valid(dest, tag):
				return
			# Keep corrupt data for recovery, never mix the old and new files.
			backup = dest.with_name(tag + ".invalid-" + os.urandom(6).hex())
			dest.rename(backup)
			try:
				_publish(stage, dest, cancelled)
			except OSError:
				backup.rename(dest)
				raise
		else:
			_publish(stage, dest, cancelled)


def personal(root, tag, suffix="dic"):
	"""Retain the historical per-locale file names for personal words and exclusions."""
	if tag not in TAGS or suffix not in ("dic", "exc"):
		raise ValueError("Unknown personal list")
	return root / f"{tag}.{suffix}"


def read_words(path):
	"""Accept legacy UTF-8 lists with or without a byte order mark and bound their size."""
	if not path.exists():
		return []
	if path.stat().st_size > 4_000_000:
		raise ValueError("Personal dictionary too large")
	return path.read_text(encoding="utf-8-sig").splitlines()


class ExcludedWord(ValueError):
	"""A legacy exclusion would override an addition on the next spellcheck."""


def save_words(root, tag, additions):
	"""Merge normalized additions and recheck exclusions even after a long review."""
	if not additions:
		return False
	path = personal(root, tag)
	requested = set(map(normalized, additions))
	if not requested.isdisjoint(map(normalized, read_words(personal(root, tag, "exc")))):
		raise ExcludedWord
	original = read_words(path)
	new = sorted(requested - set(map(normalized, original)))
	if not new:
		return False
	if any(not w or len(w) > MAX_WORD_LENGTH or any(c.isspace() or c == "\0" for c in w) for w in new):
		raise ValueError("Invalid personal word")
	_write_words(path, original + new)
	return True


def remove_word(root, tag, value):
	# Re-read after the confirmation so other edits aren't lost.
	path = personal(root, tag)
	original = read_words(path)
	remaining = [w for w in original if w != value]
	if len(remaining) != len(original):
		_write_words(path, remaining)


def _write_words(path, entries):
	"""Replace only after the complete UTF-8 file has been written on the same volume."""
	root = path.parent
	root.mkdir(exist_ok=True, parents=True)
	raw = "".join(w + "\n" for w in entries).encode()
	if len(raw) > 4_000_000:
		raise ValueError("Personal dictionary too large")
	with tempfile.TemporaryDirectory(dir=root) as work:
		tmp = Path(work) / "personal"
		tmp.write_bytes(raw)
		os.replace(tmp, path)

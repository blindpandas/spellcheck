"""Portable entry point for the NV Access template. No global gettext installation required."""

import ast
import gettext
import hashlib
import io
import json
import pathlib
import re
import subprocess
import sys
import zipfile
from string import Formatter

import polib

root = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from buildVars import addon_info

# Update only after reviewing a deliberate rebuild from the pinned Hunspell source.
ENGINE_SHA256 = "59fd02d2d3a2634b98486b7d24dde722593ce5caf3f2ac58ea08929fcbd57027"


def main():
	"""Build the archive, then inspect the bytes users will actually install."""
	if not __debug__:
		raise SystemExit("Package validation requires Python assertions.")
	subprocess.run(
		[
			sys.executable,
			"-m",
			"SCons",
			"-Q",
			"pot",
			"spellcheck-" + addon_info["addon_version"] + ".nvda-addon",
		],
		cwd=root,
		check=True,
	)
	package = root / ("spellcheck-" + addon_info["addon_version"] + ".nvda-addon")
	prefix = "globalPlugins/spellcheck/"
	with zipfile.ZipFile(package) as bundle:
		assert bundle.testzip() is None
		files = bundle.namelist()
		assert len(files) == len({f.lower() for f in files})
		for f in files:
			assert not f.startswith("/") and ".." not in f.split("/") and "\\" not in f
			assert re.fullmatch(
				r"(manifest.ini|doc/(style.css|[a-z]+/readme.html)|licenses/[^/]+\.txt|locale/[a-z]+/(manifest.ini|LC_MESSAGES/nvda.mo)|globalPlugins/spellcheck/([a-z_]+\.py|sounds/[a-z_]+\.wav|native/spellcheck-hunspell\.dll|data/(catalog\.json|offline/[a-zA-Z_]+\.(aff|dic))))",
				f,
			), f
			if f.endswith(".py"):
				ast.parse(bundle.read(f))
		# A leftover helper module would otherwise be packaged as executable add-on code.
		runtime = {
			"__init__.py",
			"engine.py",
			"language_dictionary.py",
			"languages.py",
			"keyboards.py",
			"review.py",
			"spellcheck_ui.py",
			"selection.py",
			"webtext.py",
			"sounds/menu_open.wav",
			"sounds/text_replace.wav",
		}
		actual = {f.removeprefix(prefix) for f in files if f.endswith((".py", ".wav"))}
		assert actual == runtime, f"Unexpected or missing runtime files: {actual ^ runtime}"
		for name in runtime:
			assert bundle.read(prefix + name) == (root / "addon" / prefix / name).read_bytes(), name
		for lang in ["ar", "es", "fa", "tr"]:
			mo = gettext.GNUTranslations(io.BytesIO(bundle.read("locale/" + lang + "/LC_MESSAGES/nvda.mo")))

			def fields(text):
				return sorted(name for _, name, _, _ in Formatter().parse(text) if name is not None)

			for entry in polib.pofile(str(root / "spellcheck.pot")):
				assert entry.msgid in mo._catalog, (lang, entry.msgid)
				assert fields(entry.msgid) == fields(mo.gettext(entry.msgid)), (lang, entry.msgid)
		for lang in ["en", "ar", "es", "fa", "tr"]:
			help_text = bundle.read("doc/" + lang + "/readme.html").decode("utf-8")
			assert addon_info["addon_version"] in help_text
			if lang in ("ar", "fa"):
				assert 'dir="rtl"' in help_text
			if addon_info["addon_updateChannel"] == "stable":
				assert not re.search(r"\bbeta\b|التجريبي|آزمایشی", help_text, re.IGNORECASE), lang
		pairs = json.loads(bundle.read(prefix + "data/catalog.json"))["pairs"]
		for lang in ["ar", "en_US", "en_GB", "en_ZA", "en_CA", "en_AU"]:
			for ext in ["aff", "dic"]:
				data = bundle.read(prefix + "data/offline/" + lang + "." + ext)
				assert [len(data), hashlib.sha256(data).hexdigest()] == pairs[lang][ext]
		dll = bundle.read(prefix + "native/spellcheck-hunspell.dll")
		if hashlib.sha256(dll).hexdigest() != ENGINE_SHA256:
			raise ValueError("Unexpected Hunspell binary. Review the build before distribution.")
		pe = int.from_bytes(dll[60:64], "little")
		assert dll[pe : pe + 6] == b"PE\0\0\x64\x86"
	print(package.name, len(files), "files. SHA-256", hashlib.sha256(package.read_bytes()).hexdigest())


if __name__ == "__main__":
	main()

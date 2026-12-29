"""Check the package against NVDA's manifest parser and default global shortcuts."""

import ast
import io
import os
import re
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buildVars import addon_info

sys.path.append(r"C:\Program Files\NVDA\library.zip")
from configobj import ConfigObj
from configobj.validate import Validator

source = Path(os.getenv("SPELLCHECK_WORK", ".work")) / "nvda/source"


def definitions(filename, names, context):
	file = source / filename
	tree = ast.parse(file.read_text(encoding="utf-8-sig"))
	tree.body = [
		node
		for node in tree.body
		if getattr(node, "name", None) in names or getattr(getattr(node, "target", None), "id", None) in names
	]
	exec(compile(tree, str(file), "exec"), context)  # noqa: S102 - selected NVDA source definitions


api = {"re": re, "AddonApiVersionT": tuple}
definitions("addonAPIVersion.py", {"ADDON_API_VERSION_REGEX", "getAPIVersionTupleFromString"}, api)
context = {
	"addonAPIVersion": SimpleNamespace(**api),
	"Validator": Validator,
	"ConfigObj": ConfigObj,
	"StringIO": io.StringIO,
	"IO": __import__("typing").IO,
}
definitions("addonHandler/__init__.py", {"AddonManifest", "validate_apiVersionString"}, context)


def keyboard_shortcuts(code):
	"""Compare literal keyboard gestures across layouts, ignoring case and modifier order."""
	keys = set()
	for node in ast.walk(ast.parse(code)):
		if isinstance(node, ast.Constant) and isinstance(node.value, str):
			match = re.fullmatch(r"kb(?:\(\w+\))?:(.+)", node.value.lower())
			if match:
				keys.add(frozenset(match[1].split("+")))
	return keys


with zipfile.ZipFile(f"spellcheck-{addon_info['addon_version']}.nvda-addon") as archive:
	nvda = keyboard_shortcuts((source / "globalCommands.py").read_bytes())
	plugin = keyboard_shortcuts(archive.read("globalPlugins/spellcheck/__init__.py"))
	# Review-only Ctrl+C and other dialog commands are scoped to our list.
	global_keys = {key for key in plugin if "nvda" in key}
	assert {"nvda", "alt", "s"} in nvda  # Sound Split in the reference NVDA release.
	assert {"nvda", "alt", "f7"} in global_keys
	assert not global_keys & nvda, global_keys & nvda
	print("Global shortcut check passed")
	for lang in ("en", "ar", "es", "fa", "tr"):
		assert b"NVDA+Alt+F7" in archive.read(f"doc/{lang}/readme.html"), lang
		translated = None if lang == "en" else io.BytesIO(archive.read("locale/" + lang + "/manifest.ini"))
		manifest = context["AddonManifest"](io.BytesIO(archive.read("manifest.ini")), translated)
		assert not manifest.errors, manifest.errors
		assert manifest["version"] == addon_info["addon_version"]
		assert manifest["updateChannel"] == addon_info["addon_updateChannel"]
		assert manifest["name"] == "spellcheck" and manifest["minimumNVDAVersion"] == (2026, 1, 0)
		assert manifest["lastTestedNVDAVersion"] == (2026, 3, 0)
		print(lang, "passed")

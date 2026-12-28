"""Create local release files and prove the source can reproduce the installer."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import build
import native_source

ROOT = build.root
VERSION = build.addon_info["addon_version"]
NAME = f"spellcheck-{VERSION}"
OUTPUT = ROOT / "dist" / NAME


def project_files():
	"""Ship only build inputs, tests and public documentation. Exclude local reports and caches."""
	names = [
		"COPYING.txt",
		"NOTICE.md",
		"CHANGELOG.md",
		"DEVELOPMENT.md",
		"readme.md",
		"buildVars.py",
		"style.css",
		"manifest.ini.tpl",
		"manifest-translated.ini.tpl",
		"sconstruct",
		"requirements-build.txt",
		"pyproject.toml",
		".gitattributes",
		".gitignore",
	]
	yield from (ROOT / name for name in names)
	for pattern in (
		"tools/*.py",
		"tests/*.py",
		"site_scons/site_tools/*/*.py",
		"addon/globalPlugins/spellcheck/*.py",
		"addon/globalPlugins/spellcheck/data/catalog.json",
		"addon/globalPlugins/spellcheck/data/offline/*.aff",
		"addon/globalPlugins/spellcheck/data/offline/*.dic",
		"addon/globalPlugins/spellcheck/native/spellcheck-hunspell.dll",
		"addon/globalPlugins/spellcheck/sounds/*.wav",
		"addon/licenses/*.txt",
		"addon/locale/*/LC_MESSAGES/nvda.po",
	):
		yield from sorted(ROOT.glob(pattern))
	for lang in ("ar", "es", "fa", "tr"):
		yield ROOT / f"addon/doc/{lang}/readme.md"


def write_sources(path):
	tree = native_source.source_tree()
	with zipfile.ZipFile(path, "w") as archive:
		for file in project_files():
			info = zipfile.ZipInfo(NAME + "/" + file.relative_to(ROOT).as_posix())
			archive.writestr(info, file.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
		for file in native_source.files(tree):
			name = NAME + "/native-source/hunspell/" + file.relative_to(tree).as_posix()
			info = zipfile.ZipInfo(name)
			archive.writestr(info, file.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


def digest(path):
	return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
	if Path.cwd() != ROOT:
		raise SystemExit("Run python tools/release.py from the project root.")
	if build.addon_info["addon_updateChannel"] != "stable":
		raise SystemExit("Expected the stable channel.")
	build.main()
	installer = ROOT / f"{NAME}.nvda-addon"
	# Stage separately so a failed clean build cannot replace the last reviewed set.
	with tempfile.TemporaryDirectory() as work:
		stage = Path(work)
		source = stage / f"{NAME}-source.zip"
		write_sources(source)
		with zipfile.ZipFile(source) as archive:
			archive.extractall(stage)
		clean = stage / NAME
		# Do not let a local checkout mask missing source files in the release ZIP.
		environment = os.environ.copy()
		environment.pop("SPELLCHECK_WORK", None)
		assert (clean / "native-source/hunspell/src/hunspell/csutil.cxx").is_file()
		for args in (
			[
				"-c",
				"import sys; sys.path.insert(0, 'tools'); import native_source; native_source.source_tree()",
			],
			["-m", "unittest", "discover", "-s", "tests"],
			["tools/build.py"],
		):
			subprocess.run([sys.executable, "-X", "utf8", *args], cwd=clean, env=environment, check=True)
		if digest(installer) != digest(clean / installer.name):
			raise SystemExit("Clean rebuild does not match the reviewed installer.")
		notes = stage / "RELEASE-NOTES.md"
		shutil.copyfile(ROOT / "CHANGELOG.md", notes)
		files = (installer, source, notes)
		checksums = stage / "SHA256SUMS.txt"
		checksums.write_text(
			"".join(f"{digest(p)}  {p.name}\n" for p in files), encoding="ascii", newline="\n"
		)
		OUTPUT.mkdir(parents=True, exist_ok=True)
		for file in (*files, checksums):
			shutil.copyfile(file, OUTPUT / file.name)
		print("Clean rebuild matches. Local release files:", OUTPUT)


if __name__ == "__main__":
	main()

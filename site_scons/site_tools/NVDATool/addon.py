import zipfile
from collections.abc import Iterable
from pathlib import Path


def matchesNoPatterns(path: Path, patterns: Iterable[str]) -> bool:
	"""Checks if the path, the first argument, does not match any of the patterns passed as the second argument."""
	return not any((path.match(pattern) for pattern in patterns))


def createAddonBundleFromPath(path: str | Path, dest: str, excludePatterns: Iterable[str]):
	"""Creates a bundle from a directory that contains an addon manifest file."""
	if isinstance(path, str):
		path = Path(path)
	basedir = path.absolute()
	with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
		for p in sorted(basedir.rglob("*")):
			if p.is_dir():
				continue
			pathInBundle = p.relative_to(basedir)
			if matchesNoPatterns(pathInBundle, excludePatterns):
				# Keep release hashes stable when the same files are built in a fresh directory.
				entry = zipfile.ZipInfo(pathInBundle.as_posix())
				entry.compress_type = zipfile.ZIP_DEFLATED
				z.writestr(entry, p.read_bytes())
	return dest

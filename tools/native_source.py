"""Locate the pinned engine sources in a checkout or an extracted release."""

import hashlib
import os
import subprocess
from pathlib import Path

COMMIT = "15faca15532b34db3106d50f162e5edc2503d6d6"
SNAPSHOT = "9ea64937525261246923a5e9868efe559de6fe8546530297becb77b5c4502608"


def files(tree):
	"""Use a stable order and exclude repository metadata from source releases."""
	return sorted(
		(p for p in tree.rglob("*") if ".git" not in p.relative_to(tree).parts and p.is_file()),
		key=lambda p: p.relative_to(tree).as_posix(),
	)


def source_tree():
	tree = Path("native-source/hunspell")
	if not tree.exists():
		tree = Path(os.getenv("SPELLCHECK_WORK", ".work")) / "hunspell"
		if not (tree / ".git").exists():
			raise SystemExit("Hunspell source missing. See DEVELOPMENT.md.")
		if subprocess.check_output(["git", "-C", tree, "rev-parse", "HEAD"], text=True).strip() != COMMIT:
			raise SystemExit("Expected Hunspell v1.7.6")
		if subprocess.check_output(["git", "-C", tree, "status", "--porcelain"]):
			raise SystemExit("Expected clean sources")
	digest = hashlib.sha256()
	for path in files(tree):
		name = path.relative_to(tree).as_posix().encode()
		digest.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
	if digest.hexdigest() != SNAPSHOT:
		raise SystemExit("Hunspell snapshot mismatch. Check the source revision and line endings.")
	return tree

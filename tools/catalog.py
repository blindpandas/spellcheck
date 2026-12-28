"""Generate the download allowlist and bundle offline dictionaries with source notices."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

revision = "79195b017e6d70151337856c59e7d13d311d6630"
root = Path(os.getenv("SPELLCHECK_WORK", ".work")) / "dictionaries"
dest = Path("addon/globalPlugins/spellcheck/data")
if subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip() != revision:
	raise SystemExit("Incorrect LibreOffice/dictionaries checkout")
if subprocess.check_output(["git", "-C", root, "status", "--porcelain"]):
	raise SystemExit("Expected clean sources")
pairs = {}
for aff in sorted(root.rglob("*.aff")):
	dic = aff.with_suffix(".dic")
	if not dic.is_file():
		continue
	tag = aff.stem.removesuffix("_frami").replace("-", "_")
	tag = {"be_official": "be_BY", "lt": "lt_LT", "fr": "fr_FR"}.get(tag, tag)
	if tag in {"es_UY", "ta_IN"}:  # Rule loading warnings with Hunspell 1.7.6
		continue
	if tag in pairs:
		raise ValueError(tag)
	entry = {"path": aff.relative_to(root).with_suffix("").as_posix()}
	for file in (aff, dic):
		data = file.read_bytes()
		entry[file.suffix[1:]] = [len(data), hashlib.sha256(data).hexdigest()]
		if tag in ("ar", "en_US", "en_CA", "en_GB", "en_ZA", "en_AU"):
			(dest / "offline").mkdir(exist_ok=True)
			shutil.copyfile(file, dest / "offline" / file.name)
	pairs[tag] = entry
for notice in (
	"ar/AUTHORS.txt",
	"ar/COPYING.txt",
	"ar/README_ar.txt",
	"en/license.txt",
	*(f"en/README_en_{region}.txt" for region in ("GB", "US", "CA", "AU", "ZA")),
):
	shutil.copyfile(root / notice, Path("addon/licenses") / notice.replace("/", "-"))
(dest / "catalog.json").write_text(
	json.dumps({"revision": revision, "pairs": pairs}, indent=2) + "\n", encoding="utf-8"
)
print(len(pairs), "pairs")

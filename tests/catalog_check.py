"""Check every pinned source pair locally, without downloads or the user's profile."""

import os
import sys
import types
from pathlib import Path

package = types.ModuleType("spellcheck")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "addon/globalPlugins/spellcheck")]
sys.modules["spellcheck"] = package
from spellcheck import engine
from spellcheck import language_dictionary as store


def main():
	"""Verify the exact source bytes before exercising the bundled Windows engine."""
	root = Path(os.getenv("SPELLCHECK_WORK", ".work")) / "dictionaries"
	if not root.is_dir():
		raise SystemExit("Set SPELLCHECK_WORK to the parent of the LibreOffice dictionaries checkout.")
	for tag, entry in store.PAIRS.items():
		path = root / entry["path"]
		for ext in ("aff", "dic"):
			if not store.checked(path.with_suffix("." + ext), entry[ext]):
				raise ValueError(f"{tag}.{ext} differs from the catalog")
		engine.validate(path)
	print(f"Verified both files and native self-tests for {len(store.PAIRS)} dictionary pairs.")


if __name__ == "__main__":
	main()

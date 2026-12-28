"""Offline regression tests. Load only the standalone modules, never a user's NVDA profile."""

import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

package = types.ModuleType("spellcheck")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "addon/globalPlugins/spellcheck")]
sys.modules["spellcheck"] = package
from spellcheck import engine, keyboards
from spellcheck import language_dictionary as store
from spellcheck.languages import choices, search
from spellcheck.review import Review, normalized, words


class AllErrors:
	def check(self, word):
		return False


class ReviewTests(unittest.TestCase):
	def test_sentence_by_occurrence(self):
		r = Review("Bad freind! A freind paid 2.50 dollars. “A freind?” Last.", AllErrors())
		first, second, third = [w for w in r.errors if w.text == "freind"]
		r.replace(first, "companion")
		r.replace(second, "friend")
		self.assertEqual(r.context(first), "Bad freind!")
		self.assertEqual(r.context(second), "A freind paid 2.50 dollars.")
		self.assertEqual(r.context(third), "“A freind?”")

	def test_sentence_lines_and_scripts(self):
		r = Review("واحد؟الثاني هنا۔\r\nHello\n你好。再见！", AllErrors())
		self.assertEqual(r.context(r.errors[1]), "الثاني هنا۔")
		self.assertEqual(r.context(r.errors[3]), "Hello")
		self.assertEqual(r.context(r.errors[-1]), "再见！")

	def test_long_context_is_bounded(self):
		r = Review("left " * 100 + "oops" + " right" * 100, AllErrors())
		context = r.context(r.errors[100])
		self.assertIn("oops", context)
		self.assertTrue(context.startswith("…") and context.endswith("…"))
		self.assertLess(len(context), 620)

	def test_long_unbroken_text_keeps_exact_offsets_and_bounded_speech(self):
		raw = "A" * 120000 + "B" * 120000
		r = Review("before " + raw + " after", AllErrors())
		long_word = r.errors[1]
		self.assertEqual(long_word.preview, "A" * 64 + "…" + "B" * 64)
		self.assertEqual(r.context(long_word), "before " + long_word.preview + " after")
		r.replace(r.errors[2], "later")
		self.assertEqual(r.render(), "before " + raw + " later")

	def test_exact_ranges(self):
		r = Review("  \t🙂 freind   freind,\r\nteh!\r\n", AllErrors())
		r.replace(r.errors[1], "acquaintance")
		r.replace(r.errors[2], "the")
		self.assertEqual(r.render(), "  \t🙂 freind   acquaintance,\r\nthe!\r\n")
		r.clear(r.errors[1])
		self.assertEqual(r.render(), "  \t🙂 freind   freind,\r\nthe!\r\n")

	def test_dont_split_marked_words(self):
		text = "don’t don't e\u0301cole مَرْحَبًا می‌روم 👋"
		self.assertEqual(
			[normalized(w.text) for w in words(text)], ["don't", "don't", "école", "مَرْحَبًا", "می‌روم"]
		)

	def test_cancel(self):
		with self.assertRaises(InterruptedError):
			Review("word", AllErrors(), lambda: True)

	def test_bound(self):
		with self.assertRaises(OverflowError):
			Review("x " * 5001, AllErrors())

	def test_ignore_only_exact_occurrences(self):
		r = Review("Word word Word", AllErrors())
		r.add(r.errors[0])
		r.replace(r.errors[1], "abc")
		r.ignore(r.errors[2])
		self.assertEqual(len(r.errors), 1)
		self.assertEqual(r.render(), "Word abc Word")
		self.assertEqual(r.personal_words(), set())

	def test_ignore_keeps_next_surviving_error(self):
		r = Review("teh first teh teh next last", AllErrors())
		index = r.ignore(r.errors[2])
		self.assertEqual(r.errors[index].text, "next")
		index = r.ignore(r.errors[-1])
		self.assertEqual(r.errors[index].text, "next")
		r.ignore(r.errors[0])
		self.assertIsNone(r.ignore(r.errors[0]))

	def test_invalid_suggestion(self):
		r = Review("word", AllErrors())
		for suggestion in ("", "bad\0text", "one\ntwo", "one\u2029two"):
			with self.assertRaises(ValueError):
				r.replace(r.errors[0], suggestion)
		self.assertEqual(r.render(), "word")


class KeyboardTests(unittest.TestCase):
	def setUp(self):
		self.lookup = {
			0x0409: "en_US",
			0x0809: "en_GB",
			0x0407: "de_DE",
			0x3C01: "ar_BH",
			0x0401: "ar_SA",
		}.get

	def test_exact_profile_and_round_trip(self):
		key = keyboards.identifier(0x04070809)
		self.assertEqual(key, "04070809")
		self.assertEqual(keyboards.identifier(0xFFFFFFFFF0010809), "F0010809")
		self.assertIsNone(keyboards.identifier(0))
		mappings = {key: "de_DE", "04090409": "en_US"}
		serialized = keyboards.serialize(mappings)
		self.assertEqual(keyboards.parse(serialized + "|00000000:ar|04070809:../../de|bad:de_DE"), mappings)
		self.assertEqual(keyboards.resolve(key, mappings, False, self.lookup), ("de_DE", "mapping"))
		self.assertEqual(keyboards.resolve("08090809", mappings, False, self.lookup), ("en_GB", "input"))
		self.assertEqual(keyboards.resolve("04073C01", mappings, False, self.lookup), ("ar", "input"))

	def test_input_layout_and_mapping_priorities(self):
		key = "04070809"
		with patch.object(keyboards, "layout_name", return_value="German"):
			self.assertEqual(keyboards.resolve(key, {}, False, self.lookup), ("en_GB", "input"))
			self.assertEqual(keyboards.resolve(key, {}, True, self.lookup), ("de_DE", "layout"))
			self.assertEqual(keyboards.resolve(key, {key: "de_AT"}, True, self.lookup), ("de_AT", "mapping"))
			self.assertEqual(keyboards.resolve("04013C01", {}, True, self.lookup)[0], "ar")
			self.assertEqual(keyboards.resolve("12340809", {}, True, self.lookup), ("en_GB", "input"))

	def test_matching_inputs_report_the_preferred_source(self):
		locales = {"040C": "fr_FR", "0416": "pt_BR", "0409": "en_US", "0419": "ru_RU"}

		def lookup(code):
			return locales.get(f"{code:04X}")

		with patch.object(keyboards, "layout_name", side_effect=locales.get):
			for code, tag in locales.items():
				with self.subTest(tag=tag):
					self.assertEqual(keyboards.resolve(code * 2, {}, True, lookup), (tag, "layout"))
					self.assertEqual(keyboards.resolve(code * 2, {}, False, lookup), (tag, "input"))
			self.assertEqual(keyboards.resolve("0416040C", {}, True, lookup), ("pt_BR", "layout"))
			self.assertEqual(keyboards.resolve("0416040C", {}, False, lookup), ("fr_FR", "input"))
			self.assertEqual(
				keyboards.resolve("0416040C", {"0416040C": "en_CA"}, True, lookup), ("en_CA", "mapping")
			)

	def test_unrecognized_layout_and_unavailable_input(self):
		with patch.object(keyboards, "layout_name", return_value=None):
			self.assertEqual(keyboards.resolve("F0010809", {}, True, self.lookup), ("en_GB", "input"))
			self.assertEqual(keyboards.resolve(None, {}, True, self.lookup), (None, "input"))
			self.assertEqual(keyboards.resolve("F0010809", {}, True, lambda _: None), (None, "input"))


class Files(unittest.TestCase):
	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.root = Path(folder.name) / "مجلد الاختبار"

	def test_resolution(self):
		for tag, expected in [
			("ar-SA", "ar"),
			("EN-us", "en_US"),
			("fa-IR", "fa_IR"),
			("fr-CA", "fr_FR"),
			("sr-Latn-RS", "sr_Latn"),
			("pt", None),
			("zz", None),
			(None, None),
		]:
			self.assertEqual(store.resolve(tag), expected)

	def test_language_search(self):
		names = {"fr_FR": "Français (France)", "en_GB": "English (United Kingdom)", "ar": "العربية"}
		rows = choices(
			names.get, lambda tag: "French" if tag == "fr_FR" else None, store.inventory(self.root)
		)

		def tags(query):
			return [entry.tag for entry in search(rows, query)]

		self.assertEqual(tags("eng"), [entry.tag for entry in rows if entry.tag.startswith("en_")])
		self.assertEqual(len(tags("eng")), 22)
		self.assertEqual(tags("  En-uS  ")[0], "en_US")
		self.assertEqual(tags("en_GB")[0], "en_GB")
		self.assertEqual(tags("eng king"), ["en_GB"])
		self.assertEqual(tags("francais"), ["fr_FR"])
		self.assertEqual(tags("french"), ["fr_FR"])
		self.assertEqual(tags("العَرَبِيَّة"), ["ar"])
		self.assertEqual(tags("no-such-language"), [])
		self.assertEqual(tags("..."), [])
		self.assertEqual(len(tags("")), len(store.TAGS))

	def test_local_first_and_remove_download(self):
		# Use an exact fixture with known hashes in the temporary download directory.
		with patch.dict(store.PAIRS, {"fr_FR": store.PAIRS["en_US"]}):
			folder = store.location(self.root, "fr_FR")
			folder.mkdir(parents=True)
			for ext in ("aff", "dic"):
				(folder / ("fr_FR." + ext)).write_bytes((store.OFFLINE / ("en_US." + ext)).read_bytes())
			(folder / "notes.txt").write_text("keep")
			store.save_words(self.root, "fr_FR", {"MonNom"})
			rows = choices(str, str, store.inventory(self.root))
			self.assertEqual(rows[0].tag, "fr_FR")
			self.assertEqual(rows[0].status, store.Status.DOWNLOADED)
			self.assertEqual(rows[1].status, store.Status.BUNDLED)
			self.assertEqual(rows[-1].status, store.Status.DOWNLOAD)
			store.remove_download(self.root, "fr_FR")
			self.assertEqual(store.inventory(self.root)["fr_FR"], store.Status.DOWNLOAD)
			self.assertEqual((folder / "notes.txt").read_text(), "keep")
			self.assertEqual(store.read_words(store.personal(self.root, "fr_FR")), ["MonNom"])

	def test_no_removal_of_bundled_or_unverified_data(self):
		for tag in ("en_US", "ar", "en_IN", ".."):
			with self.assertRaises(ValueError):
				store.remove_download(self.root, tag)
		folder = store.location(self.root, "fr_FR")
		folder.mkdir(parents=True)
		(folder / "fr_FR.dic").write_bytes(b"custom")
		self.assertEqual(store.inventory(self.root)["fr_FR"], store.Status.DOWNLOAD)
		with self.assertRaises(ValueError):
			store.remove_download(self.root, "fr_FR")
		self.assertEqual((folder / "fr_FR.dic").read_bytes(), b"custom")

	def test_no_traversal(self):
		for tag in ["../en", "..", "C:\\Windows", "../en_US", "unknown"]:
			with self.assertRaises(ValueError):
				store.personal(self.root, tag)
			with self.assertRaises(ValueError):
				store.location(self.root, tag)

	def test_personal(self):
		store.save_words(self.root, "en_US", {"Zorppp"})
		store.save_words(self.root, "en_US", {"Zorppp", "Foo"})
		path = store.personal(self.root, "en_US")
		self.assertEqual(store.read_words(path), ["Zorppp", "Foo"])
		with self.assertRaises(ValueError):
			store.save_words(self.root, "en_US", {"bad\nentry"})
		self.assertEqual(store.read_words(path), ["Zorppp", "Foo"])

	def test_manage_words(self):
		path = store.personal(self.root, "en_US")
		self.assertTrue(store.save_words(self.root, "en_US", {"e\u0301lan", "don’t"}))
		self.assertFalse(store.save_words(self.root, "en_US", {"élan", "don't"}))
		store.save_words(self.root, "en_GB", {"élan"})
		with patch.object(store.os, "replace", side_effect=OSError), self.assertRaises(OSError):
			store.remove_word(self.root, "en_US", "élan")
		self.assertEqual(store.read_words(path), ["don't", "élan"])
		store.remove_word(self.root, "en_US", "élan")
		self.assertEqual(store.read_words(path), ["don't"])
		self.assertEqual(store.read_words(store.personal(self.root, "en_GB")), ["élan"])
		store.remove_word(self.root, "en_US", "don't")
		self.assertEqual(store.read_words(path), [])

	def test_incomplete_legacy_pair_rejected(self):
		path = self.root / "hunspell"
		path.mkdir(parents=True)
		(path / "fr_FR.dic").write_bytes(b"corrupt")
		self.assertIsNone(store.installed(self.root, "fr_FR"))

	def test_missing_bundled_files_require_repair(self):
		with patch.object(store, "OFFLINE", self.root / "empty"):
			self.assertEqual(store.inventory(self.root)["en_US"], store.Status.DAMAGED)
			self.assertEqual(store.location(self.root, "en_PH"), store.OFFLINE)
			with self.assertRaises(OSError):
				store.install(self.root, "en_US", lambda: False, engine.validate)
			self.assertFalse(self.root.exists())

	def test_exclusions_checked_before_any_write(self):
		self.root.mkdir()
		store.personal(self.root, "en_US", "exc").write_text("don’t\n", encoding="utf-8")
		with self.assertRaises(store.ExcludedWord):
			store.save_words(self.root, "en_US", {"don't", "newword"})
		self.assertFalse(store.personal(self.root, "en_US").exists())

	def test_paths(self):
		self.assertEqual(store.PAIRS["fr_FR"]["path"], "fr_FR/dictionaries/fr")
		self.assertEqual(store.PAIRS["sv_SE"]["path"], "sv_SE/dictionaries/sv_SE")
		self.assertEqual(store.PAIRS["ca"]["path"], "ca/dictionaries/ca")
		for tag, entry in store.PAIRS.items():
			self.assertRegex(tag, r"^[A-Za-z_]+$")
			self.assertRegex(entry["path"], r"^[A-Za-z0-9_/-]+$")
			for ext in ("dic", "aff"):
				self.assertLess(entry[ext][0], 40_000_000)
				self.assertRegex(entry[ext][1], r"^[a-f0-9]{64}$")

	def test_publish_retry_and_cancellation(self):
		stage = self.root / "staging"
		stage.mkdir(parents=True)
		dest = self.root / "new"
		rename = Path.rename
		calls = []

		def lock_once(path, target):
			calls.append(path)
			if len(calls) == 1:
				raise PermissionError
			return rename(path, target)

		with patch.object(store.time, "sleep"), patch.object(Path, "rename", lock_once):
			store._publish(stage, dest, lambda: False)
			self.assertEqual(len(calls), 2)
			self.assertTrue(dest.is_dir())
		with (
			patch.object(store.time, "sleep"),
			patch.object(Path, "rename", side_effect=PermissionError) as move,
		):
			with self.assertRaises(InterruptedError):
				store._publish(dest, stage, lambda: move.called)
			self.assertEqual(move.call_count, 1)
			move.reset_mock()
			with self.assertRaises(PermissionError):
				store._publish(dest, stage, lambda: False)
			self.assertEqual(move.call_count, 4)
			self.assertTrue(dest.is_dir())

	def test_download(self):
		# Supply known offline bytes as a test-only unbundled locale.
		with patch.dict(store.PAIRS, {"test": store.PAIRS["en_US"]}):

			def install(mode="success", cancelled=False):
				class Opener:
					def open(self, request, timeout):
						url = request.full_url
						ext = url.split(".")[-1]
						raw = (store.OFFLINE / ("en_US." + ext)).read_bytes()
						if ext == "dic":
							raw = {"short": raw[:-1], "extra": raw + b"x", "tampered": b"x" + raw[1:]}.get(
								mode, raw
							)
						result = io.BytesIO(raw)
						result.geturl = lambda: url if mode != "redirect" else "https://example.org"
						result.status = 404 if mode == "404" else 200
						return result

				def validate(path):
					if mode == "broken":
						raise ValueError

				store.install(self.root, "test", lambda: cancelled, validate, Opener())

			with self.assertRaises(InterruptedError):
				install(cancelled=True)
			for mode in ("404", "redirect", "short", "extra", "tampered", "broken"):
				with self.assertRaises((ValueError, OSError)):
					install(mode)
				self.assertIsNone(store.installed(self.root, "test"))
			# A failed or cancelled repair must restore every file from the previous directory.
			previous = store.location(self.root, "test")
			previous.mkdir(parents=True)
			notes = previous / "notes.txt"
			notes.write_text("existing", encoding="utf-8")
			for error in (PermissionError, InterruptedError):
				with patch.object(store, "_publish", side_effect=error), self.assertRaises(error):
					install()
				self.assertEqual(notes.read_text(encoding="utf-8"), "existing")
			install()
			original = store.installed(self.root, "test")
			self.assertIsNotNone(original)
			with self.assertRaises(ValueError):
				install("tampered")
			self.assertEqual(original, store.installed(self.root, "test"))

	@unittest.skipUnless(sys.platform == "win32", "Hunspell library targets Windows x64")
	def test_engine(self):
		def load(tag):
			d = engine.Dictionary(store.installed(self.root, tag), self.root, tag)
			self.addCleanup(d.close)
			return d

		en = load("en_US")
		self.assertIn("friend", en.suggest("freind"))
		self.assertTrue(en.check("friend"))
		r = Review("Zorppp Zorppp teh", en)
		r.add(r.errors[0])
		r.replace(r.errors[1], "Zoom")
		r.replace(r.errors[2], "the")
		self.assertEqual(r.render(), "Zorppp Zoom the")
		self.assertFalse(self.root.exists())
		store.save_words(self.root, "en_US", r.personal_words())
		self.assertTrue(load("en_US").check("Zorppp"))
		store.personal(self.root, "en_US", "exc").write_text("Zorppp\n", encoding="utf-8")
		self.assertFalse(load("en_US").check("Zorppp"))
		ar = load("ar")
		self.assertEqual([w.text for w in Review("مرحبا بالعالم مرحباا", ar).errors], ["مرحباا"])
		self.assertIn("مرحبا", ar.suggest("مرحباا"))

	@unittest.skipUnless(sys.platform == "win32", "Hunspell library targets Windows x64")
	def test_bundled(self):
		for tag in ("en_US", "en_CA", "en_GB", "en_ZA", "en_AU", "en_PH", "en_IN", "ar"):
			engine.validate(store.installed(self.root, tag))


if __name__ == "__main__":
	unittest.main()

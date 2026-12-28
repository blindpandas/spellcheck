"""Replay local Edge text ranges without a browser, a live screen reader or a clipboard."""

import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/globalPlugins/spellcheck"))
from review import Review
from webtext import block_text, clipboard_text, selected_text

START = NS(command="controlStart", field={"block": True})
INLINE = NS(command="controlStart", field={"block": False})
END = NS(command="controlEnd")
FORMAT = NS(command="formatChange")


class EdgeRange:
	"""Only the copy may request the layout of embedded objects."""

	def __init__(self, raw, fields):
		self.text = raw
		self.fields = fields

	def copy(self):
		return EdgeRange(self.text, self.fields)

	def _getControlFieldForObject(self, obj):
		raise AssertionError("Original provider should be untouched")

	def getTextWithFields(self):
		for item in self.fields:
			if isinstance(item, dict):
				yield NS(command="controlStart", field=self._getControlFieldForObject(NS(IA2Attributes=item)))
			else:
				yield item


class WebTextTests(unittest.TestCase):
	def read(self, raw, fields):
		info = EdgeRange(raw, fields)
		modules = {
			"NVDAObjects.IAccessible.ia2TextMozilla": types.SimpleNamespace(
				MozillaCompoundTextInfo=EdgeRange
			),
			"textInfos": NS(ControlField=dict),
		}
		with patch.dict(sys.modules, modules):
			text = selected_text(info)
		self.assertNotIn("_getControlFieldForObject", vars(info))
		return text

	def test_edge_rich_draft(self):
		# Local Chromium EditorTextInfo trace with bold text and <div><br></div>.
		div = {"tag": "div", "display": "block"}
		raw = "First freindSecond teh last\nFourth"
		fields = [
			"First freind",
			div,
			"Second ",
			FORMAT,
			"teh",
			" last",
			END,
			div,
			"\n",
			END,
			div,
			"Fourth",
			END,
		]
		text = self.read(raw, fields)
		self.assertEqual(text, "First freind\nSecond teh last\n\nFourth")
		review = Review(text, NS(check=lambda word: word not in {"freind", "teh"}))
		self.assertEqual([word.text for word in review.errors], ["freind", "teh"])
		self.assertEqual(review.context(review.errors[0]), "First freind")
		for word, correction in zip(review.errors, ["friend", "the"], strict=True):
			review.replace(word, correction)
		self.assertEqual(clipboard_text(review.render()), "First friend\r\nSecond the last\r\n\r\nFourth")

	def test_edge_paragraphs_and_line_break(self):
		p = {"tag": "p"}
		self.assertEqual(self.read("OneTwo\nThree", [p, "One", END, p, "Two\nThree", END]), "One\nTwo\nThree")

	def test_textarea_and_mixed_line_endings(self):
		text = "  First freind\nSecond teh last\n\nFourth"
		self.assertEqual(self.read(text, [text]), text)
		expected = "  First freind\r\nSecond teh last\r\n\r\nFourth"
		self.assertEqual(clipboard_text(text), expected)
		self.assertEqual(clipboard_text(expected), expected)
		self.assertEqual(clipboard_text("a\rb\r\nc\u2028d\u2029"), "a\r\nb\r\nc\r\nd\r\n")

	def test_nested_partial_inline_and_blank_lines(self):
		fields = [START, "Aw", INLINE, "ay", END, END, START, "\n", END, START, "\n", END, START, "🙂 مرحبا"]
		self.assertEqual(block_text("Away\n\n🙂 مرحبا", fields), "Away\n\n\n🙂 مرحبا")
		self.assertEqual(block_text("a\nb", ["a\n", START, "b", END]), "a\nb")
		self.assertEqual(block_text("ab", ["a", INLINE, "b", END]), "ab")
		self.assertEqual(block_text("ab", [START, START, "a", END, END, START, "b"]), "a\nb")

	def test_stale_or_unsupported_range(self):
		with patch.object(EdgeRange, "copy", lambda info: info):
			self.assertEqual(self.read("ab", ["a", {"tag": "div"}, "b", END]), "ab")
		self.assertEqual(self.read("original", ["other", {"tag": "div"}, "text", END]), "original")
		self.assertEqual(selected_text(NS(text="raw")), "raw")
		self.assertEqual(block_text("ab", ["a", END, "b"]), "ab")

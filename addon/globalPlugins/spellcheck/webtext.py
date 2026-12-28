# Spellcheck 2.0 contributors, 2026. GNU GPL version 2. See COPYING.txt.
"""Recover paragraph separators omitted from NVDA's compound browser selections."""

import re

MAX_SELECTION_LENGTH = 250000


def clipboard_text(text):
	"""Windows plain text uses CRLF. Preserve empty lines and any final newline."""
	return re.sub(r"\r\n|[\r\n\u2028\u2029]", "\r\n", text)


def block_text(raw, fields):
	"""Join text runs at block boundaries, ignoring inline style changes and soft wraps."""
	stack = []
	blocks = []
	run = []
	for item in fields:
		if isinstance(item, str):
			if item:
				run.append(item)
			continue
		if item.command == "controlStart":
			boundary = item.field["block"]
			stack.append(boundary)
		elif item.command == "controlEnd":
			if not stack:
				return raw
			boundary = stack.pop()
		else:
			continue
		if boundary and run:
			blocks.append("".join(run))
			run = []
	if run:
		blocks.append("".join(run))
	# Field retrieval is a second read. Never import text from a different range.
	if len(blocks) < 2 or "".join(blocks) != raw:
		return raw
	result = []
	for index, value in enumerate(blocks):
		# Chromium exposes the placeholder <br> in an empty div as one LF.
		# Its surrounding block boundaries already account for the empty line.
		block = "" if value in ("\n", "\r", "\r\n") else value
		if index and not result[-1].endswith(("\r", "\n")) and not block.startswith(("\r", "\n")):
			result.append("\n")
		result.append(block)
	return "".join(result)


def selected_text(info):
	"""Use the same representation for review and subsequent selection checks."""
	raw = info.text
	if not raw or len(raw) > MAX_SELECTION_LENGTH or not hasattr(info, "_getControlFieldForObject"):
		return raw
	try:
		from NVDAObjects.IAccessible.ia2TextMozilla import MozillaCompoundTextInfo
		from textInfos import ControlField

		if not isinstance(info, MozillaCompoundTextInfo):
			return raw

		def layout(obj, *args, **kwargs):
			attrs = obj.IA2Attributes
			display = attrs.get("display")
			block = display in {"block", "list-item", "table-row", "flex", "grid", "flow-root"}
			if not display:
				block = attrs.get("tag", "").lower() in {"div", "p", "li", "blockquote", "pre", "tr"}
			return ControlField(block=block)

		# NVDA normally omits editable paragraph fields. Ask for layout on a
		# private range copy only. Never change NVDA's classes or the live range.
		probe = info.copy()
		if probe is info:
			return raw
		probe._getControlFieldForObject = layout
		return block_text(raw, probe.getTextWithFields())
	except Exception:  # noqa: BLE001 - optional NVDA provider hook can fail on stale nodes
		return raw

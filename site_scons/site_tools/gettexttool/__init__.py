# Modified for Spellcheck 2.0 on 2026-12-27. See CHANGELOG.md.
"""Gettext builders for the NV Access template using project-local Python tools."""

from pathlib import Path
from SCons.Action import Action
from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_file
from babel.messages.pofile import write_po
import polib


def exists(env):
	return True


def compile_mo(target, source, env):
	po = polib.pofile(str(source[0]))
	po.save_as_mofile(str(target[0]))


def extract(target, source, env):
	catalog = Catalog(
		project=env["gettext_package_name"],
		version=env["gettext_package_version"],
		msgid_bugs_address=env["gettext_package_bugs_address"],
	)
	for node in source:
		for line, message, comments, context in extract_from_file(
			"python", str(node), comment_tags=["Translators:"]
		):
			catalog.add(
				message,
				locations=[(Path(str(node)).as_posix(), line)],
				auto_comments=comments,
				context=context,
			)
	merge = "-merge" in str(target[0])
	with open(str(target[0]), "wb") as stream:
		write_po(stream, catalog, omit_header=merge, no_location=merge)


def generate(env):
	env["BUILDERS"]["gettextMoFile"] = env.Builder(
		action=Action(compile_mo, "Compiling $SOURCE"), suffix=".mo", src_suffix=".po"
	)
	for builder in ("gettextPotFile", "gettextMergePotFile"):
		env["BUILDERS"][builder] = env.Builder(action=Action(extract, "Generating $TARGET"), suffix=".pot")

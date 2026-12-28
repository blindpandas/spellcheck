# Modified for Spellcheck 2.0 on 2026-12-27. See CHANGELOG.md.
from site_scons.site_tools.NVDATool.typings import AddonInfo
from site_scons.site_tools.NVDATool.utils import _

addon_info = AddonInfo(
	addon_name="spellcheck",
	# Translators: Name of this NVDA add-on.
	addon_summary=_("Spellcheck"),
	# Translators: Description in the Add-on Store.
	addon_description=_(
		"Check selected text offline, review suggestions and save personal words in multiple languages."
	),
	addon_version="2.0.0",
	# Translators: Release notes shown in the Add-on Store.
	addon_changelog=_(
		"Review errors in context, search dictionaries and manage personal words. Choose a language for each keyboard or NVDA profile."
	),
	addon_author="Fawaz Abdul Rahman <fawaz.ar94@gmail.com> & Musharraf Omer <ibnomer2011@hotmail.com>",
	addon_url="https://github.com/blindpandas/spellcheck/",
	addon_sourceURL="https://github.com/blindpandas/spellcheck",
	addon_docFileName="readme.html",
	addon_minimumNVDAVersion="2026.1",
	addon_lastTestedNVDAVersion="2026.3",
	addon_updateChannel="stable",
	addon_license="GPL v2",
	addon_licenseURL="https://github.com/blindpandas/spellcheck/blob/main/COPYING.txt",
)
pythonSources = ["addon/globalPlugins/spellcheck/*.py"]
i18nSources = pythonSources + ["buildVars.py"]
excludedFiles = ["*.pyc", "*.pyo", "*.po", "*.md", "*.pdb", "*.lib", ".gitkeep", "*.exp"]
baseLanguage = "en"
markdownExtensions = []
brailleTables = {}
symbolDictionaries = {}
speechDictionaries = {}

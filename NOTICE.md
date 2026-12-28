# Spellcheck 2.0 source and distribution notices

Fawaz Abdul Rahman and Musharraf Omer created Spellcheck as part of the Blind Pandas project. The original code carries the 2021 Blind Pandas Team copyright notice. This modified distribution was prepared on 27 December 2026. See [the changes](CHANGELOG.md) for a summary. Spellcheck is free software distributed under the GNU General Public License version 2, without warranty. The complete terms are in [COPYING.txt](COPYING.txt).

## Source and build instructions

Distribute **spellcheck-2.0.0-source.zip** alongside **spellcheck-2.0.0.nvda-addon** with equivalent access. The source archive includes the Python code, build scripts, help and translation sources, dictionary data, sound cues, and the complete Hunspell source tree under **native-source/hunspell**. [DEVELOPMENT.md](DEVELOPMENT.md) explains how to build the add-on and native library.

## Components and acknowledgments

- [Hunspell 1.7.6](https://github.com/hunspell/hunspell/tree/15faca15532b34db3106d50f162e5edc2503d6d6) is used under its GPLv2 option. The source tree is unmodified. On 27 December 2026 the Spellcheck build was adapted to enable Hunspell's Windows wide-path support with the Zig C++ compiler. The build script makes the change to a temporary copy of csutil.cxx. Original Hunspell and MySpell notices accompany the library.
- English and Arabic files come from [LibreOffice dictionaries](https://github.com/LibreOffice/dictionaries/tree/79195b017e6d70151337856c59e7d13d311d6630). Their original license terms, acknowledgments and regional readmes are included under **addon/licenses**. Additional dictionaries are downloaded separately at the user's request and carry their own terms.
- The x64 native build uses Zig 0.14.1. Notices for Zig, LLVM and MinGW-w64 are in **addon/licenses**. The installer stores all third-party notices under **licenses**.
- The build system adapts the [NV Access add-on template](https://github.com/nvaccess/addonTemplate/tree/32582ba). Changes for 2.0 include local gettext tooling, deterministic archive ordering and timestamps, and right-to-left help for Arabic and Persian.
- Thanks to Quin, hmdqr and the other contributors to Spellcheck.

## Translation credits

The translations shipped with Spellcheck 2.0 build on earlier contributions by Riad (Arabic), Mohammadreza Rashad (Persian), rayo-alcantar (Spanish) and Umut Korkmaz (Turkish). We thank everyone who has helped translate, review and update the interface and documentation.

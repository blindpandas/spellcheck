"""Build the x64 DLL with Zig 0.14.1 from the release sources or a clean Git clone."""

import os
import subprocess
from pathlib import Path

from native_source import source_tree

repo = source_tree()
src = repo / "src/hunspell"
Path(".work").mkdir(exist_ok=True)
# Use Hunspell's Windows wide-path branch with libc++ as well as MSVC.
patched = Path(".work/csutil.cxx")
original = (src / "csutil.cxx").read_bytes()
guard = b"defined(_WIN32) && defined(_MSC_VER)"
if original.count(guard) != 1:
	raise SystemExit("Unexpected Windows path guard in csutil.cxx")
patched.write_bytes(
	b"// Spellcheck, 2026-12-27. Enable Windows wide paths under Zig libc++ as well as MSVC.\n"
	+ original.replace(guard, b"defined(_WIN32)")
)
files = [patched if f.name == "csutil.cxx" else f for f in sorted(src.glob("*.cxx"))]
os.environ["ZIG_GLOBAL_CACHE_DIR"] = str(Path(".work/zig-cache").resolve())
target = Path("addon/globalPlugins/spellcheck/native/spellcheck-hunspell.dll")
compiler = [
	os.getenv("SPELLCHECK_ZIG", ".work/compiler/ziglang/zig.exe"),
	"c++",
	"-target",
	"x86_64-windows-gnu",
]
objects = []
for source in files:
	obj = Path(".work") / (source.stem + ".o")
	print(source, flush=True)
	subprocess.run(
		[*compiler, "-std=c++17", "-O2", "-g0", "-DBUILDING_LIBHUNSPELL", "-I", src, "-c", source, "-o", obj],
		check=True,
	)
	objects.append(obj)
print("Linking", flush=True)
subprocess.run([*compiler, "-shared", "-s", *objects, "-o", ".work/spellcheck-hunspell.dll"], check=True)

target.write_bytes(Path(".work/spellcheck-hunspell.dll").read_bytes())

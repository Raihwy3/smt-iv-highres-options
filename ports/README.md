`us10.json` (USA base) and `us11.json` (USA update) map EU executable addresses in
the shared patch sources. They also cover native routines executed by the CPU
fixtures. Fixed patch-memory addresses, ARM masks and file offsets are unchanged.

The map was derived from the two executables using instruction-window matches,
branch targets and literal references. The command dispatch table was matched
separately. Original instructions are checked before each hook is installed.

The game executable and ExHeader are validated before generating a regional source
tree. The USA base executable is not interchangeable with the update executable.
The FPS module has its own upstream map in `vendor/smt4-60fps-patch-master/ports/`.

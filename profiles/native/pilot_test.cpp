#include "RG52PerformancePilot.h"
#include <cassert>

int main()
{
	using namespace RG52PerformancePilot;
	Options choice;
	assert(fragment(choice).empty());
	choice.filtering = 1;
	choice.integerScale = 0;
	assert(fragment(choice) == "video_smooth = \"true\"\nvideo_scale_integer = \"false\"\n");
	choice.filtering = 7;
	assert(fragment(choice) == "video_scale_integer = \"false\"\n");
	std::string command = stockGbaTemplate();
	assert(supported("gba", "retroarch", "mgba_rumble", command));
	assert(supported("gba", "retroarch32", "mgba_rumble", command));
	assert(supported("gba", "retroarch", "vbam", command));
	assert(supported("psp", "retroarch", "mgba_rumble", command));
	assert(!supported("gba", "retroarch", "mgba_rumble", command + "; extra"));
	const auto old = command;
	assert(!inject(command, "/run/rg52-session/perf-AA;ftp"));
	assert(!inject(command, "/run/rg52-session/perf-../etc"));
	assert(command == old);
	assert(inject(command, "/run/rg52-session/perf-Ab12z9"));
	assert(command == "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/%EMULATOR% --appendconfig /run/rg52-session/perf-Ab12z9 -L /home/ark/.config/%EMULATOR%/cores/%CORE%_libretro.so %ROM%; sudo perfnorm");
	assert(!inject(command, "/run/rg52-session/perf-Ab12z9"));
	std::string traced = stockGbaTemplate();
	assert(inject(traced, "/run/rg52-session/perf-Ab12z9", true));
	auto ordinary = command;
	ordinary.replace(ordinary.find(" --appendconfig "), 16, " --verbose --appendconfig ");
	assert(traced == ordinary);
	assert(fragment(Options()).empty());
}

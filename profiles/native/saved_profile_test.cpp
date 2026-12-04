#include "RG52SavedProfiles.h"
#include <cassert>

int main()
{
	using namespace RG52SavedProfiles;
	const std::string title = "gba:/roms/gba/Trial's title; $(not a command).gba";
	Form first;
	assert(load(title, first) && first.saved.filtering == -1);
	RG52PerformancePilot::Options edit;
	edit.filtering = 0;
	edit.integerScale = 1;
	assert(apply(title, edit));
	Form reopened;
	assert(load(title, reopened));
	assert(reopened.saved.filtering == 0 && reopened.saved.integerScale == 1);
	assert(reopened.effective.filtering == 0 && reopened.effective.integerScale == 1);
	assert(RG52PerformancePilot::fragment(reopened.effective)
		== "video_smooth = \"false\"\nvideo_scale_integer = \"true\"\n");
	Form other;
	assert(load("gba:/roms2/gba/Trial's title; $(not a command).gba", other));
	assert(other.effective.filtering == -1 && other.effective.integerScale == -1);
	edit.filtering = -1;
	assert(apply(title, edit));
	assert(load(title, reopened));
	assert(reopened.saved.filtering == -1 && reopened.saved.integerScale == 1);
	assert(!decode("{\"saved\":{},\"next_launch\":{\"values\":{\"video.filtering\":true}}}", reopened));
	const std::string psp = "ppsspp:/roms/psp/Fixture.iso";
	Form pspForm;
	assert(applyPsp(psp, 1));
	assert(load(psp, pspForm, true) && pspForm.pspScale == 1);
	assert(applyPsp(psp, -1));
	assert(load(psp, pspForm, true) && pspForm.pspScale == -1);
	const std::string wrapper = "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/ppsspp.sh %EMULATOR% %ROM%; sudo perfnorm";
	assert(!supportsPsp("ppsspp", "standalone", wrapper, "/roms/psp/Fixture.iso"));
	assert(::setenv("RG52_SAVED_PROFILES", "1", 1) == 0);
	assert(::setenv("RG52_PSP_TRIAL_ROOT", "/tmp/fixture", 1) == 0);
	assert(::setenv("RG52_PSP_TRIAL_ROM", "/roms/psp/Fixture.iso", 1) == 0);
	assert(supportsPsp("ppsspp", "standalone", wrapper, "/roms/psp/Fixture.iso"));
	assert(!supportsPsp("ppsspp", "standalone-2021", wrapper, "/roms/psp/Fixture.iso"));
	assert(!supportsPsp("ppsspp", "standalone", wrapper, "/roms/psp/Other.iso"));
	assert(!stagePsp("/roms/psp/Fixture.iso")); // no explicitly isolated store mount
}

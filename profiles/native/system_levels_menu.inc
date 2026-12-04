namespace
{
	int quickLevel(const char* name, int value = -1)
	{
		const char* const helper = "/usr/lib/rg52-quick-menu/system_levels.py";
		if (!RG52SavedProfiles::validHelper(helper))
			return -1;
		// name is specified only by the two fixed call sites in GuiQuickMenu.
		std::string command = std::string("/usr/bin/python3 -I -B ") + helper
			+ (value < 0 ? " get " : " set ") + name;
		if (value >= 0)
			command += " " + std::to_string(value);
		const std::string output = getShOutput(command);
		const size_t start = output.find_first_not_of(" \r\n\t");
		const size_t end = output.find_last_not_of(" \r\n\t");
		if (start == std::string::npos || end - start > 2)
			return -1;
		int result = 0;
		for (size_t i = start; i <= end; ++i)
		{
			if (output[i] < '0' || output[i] > '9')
				return -1;
			result = result * 10 + output[i] - '0';
		}
		return result <= 100 ? result : -1;
	}
}

void GuiQuickMenu::addLiveLevel(const std::string& label, const char* name, int minimum)
{
	mQuickLabels.push_back(label);
	const int current = quickLevel(name);
	auto unavailable = std::make_shared<TextComponent>(mWindow, _("UNAVAILABLE"),
		ThemeData::getMenuTheme()->TextSmall.font, ThemeData::getMenuTheme()->Text.color);
	if (current < 0)
	{
		mQuickLevels.push_back(nullptr);
		addWithLabel(label, unavailable);
		return;
	}
	auto slider = std::make_shared<SliderComponent>(mWindow, minimum, 100.f, 5.f, "%");
	slider->setSize(Renderer::getScreenWidth() * 0.15f, Renderer::getScreenHeight() * 0.028f);
	slider->setValue(current);
	struct LevelUi { bool syncing; int last; };
	auto state = std::make_shared<LevelUi>(LevelUi{false, current});
	std::weak_ptr<SliderComponent> weakSlider = slider;
	slider->setOnValueChanged([name, state, weakSlider](const float& value) {
		if (state->syncing)
			return;
		const int requested = static_cast<int>(value + 0.5f);
		if (requested == state->last)
			return;
		const int actual = quickLevel(name, requested);
		if (actual >= 0)
			state->last = actual;
		if (auto control = weakSlider.lock())
		{
			state->syncing = true;
			control->setValue(state->last);
			state->syncing = false;
		}
	});
	mQuickLevels.push_back(slider);
	addWithLabel(label, slider);
}

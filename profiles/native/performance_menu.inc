
namespace
{
class PilotPerformanceMenu : public MenuComponent
{
public:
	PilotPerformanceMenu(Window* window, bool persistent, bool ra, bool psp, bool common, const RG52SavedProfiles::Form& initial,
		const std::string& gameId, const std::function<void(const RG52PerformancePilot::Options&)>& launch)
		: MenuComponent(window, _("PERFORMANCE")), mLaunch(launch)
	{
		if (common)
		{
			const auto label = _("CPU MODE");
			mGovernor = std::make_shared<OptionListComponent<std::string>>(window, label, false);
			mGovernor->add(_("INHERIT"), "", initial.governor.empty());
			if (RG52SavedProfiles::supportedGovernor("ondemand"))
				mGovernor->add(_("BALANCED"), "ondemand", initial.governor == "ondemand");
			if (RG52SavedProfiles::supportedGovernor("performance"))
				mGovernor->add(_("PERFORMANCE"), "performance", initial.governor == "performance");
			addWithLabel(label, mGovernor);
		}
		if (psp)
		{
			const auto label = _("INTERNAL RESOLUTION");
			mPspScale = std::make_shared<OptionListComponent<int>>(window, label, false);
			mPspScale->add(_("INHERIT"), -1, initial.pspScale == -1);
			mPspScale->add("1x", 1, initial.pspScale == 1);
			mPspScale->add("2x", 2, initial.pspScale == 2);
			addWithLabel(label, mPspScale);
			const auto filtering = _("TEXTURE FILTERING");
			mPspFilter = std::make_shared<OptionListComponent<int>>(window, filtering, false);
			mPspFilter->add(_("INHERIT"), -1, initial.pspFilter == -1);
			mPspFilter->add(_("AUTO"), 1, initial.pspFilter == 1);
			mPspFilter->add(_("NEAREST"), 2, initial.pspFilter == 2);
			mPspFilter->add(_("LINEAR"), 3, initial.pspFilter == 3);
			mPspFilter->add(_("AUTO MAX QUALITY"), 4, initial.pspFilter == 4);
			addWithLabel(filtering, mPspFilter);
		}
		else if (ra)
		{
			mFiltering = addSetting(window, _("TEXTURE FILTERING"), initial.saved.filtering, persistent);
			mIntegerScale = addSetting(window, _("INTEGER SCALING"), initial.saved.integerScale, persistent);
		}
		addEntry(persistent ? _("SAVE AND LAUNCH") : _("APPLY AND LAUNCH"), false, [this, window, persistent, ra, psp, common, gameId] {
			RG52PerformancePilot::Options choice;
			std::string fields;
			auto add = [&fields](const char* key, const std::string& value) {
				if (!fields.empty()) fields += ",";
				fields += "\"" + std::string(key) + "\":" + value;
			};
			auto boolean = [](int value) { return value < 0 ? "null" : value ? "true" : "false"; };
			auto number = [](int value) { return value < 0 ? std::string("null") : std::to_string(value); };
			if (common)
			{
				const auto governor = mGovernor->getSelected();
				add("launch.governor", governor.empty() ? "null" : "\"" + governor + "\"");
			}
			if (psp)
			{
				add("psp.internal_scale", number(mPspScale->getSelected()));
				add("psp.texture_filtering", number(mPspFilter->getSelected()));
			}
			else if (ra)
			{
				choice.filtering = mFiltering->getSelected();
				choice.integerScale = mIntegerScale->getSelected();
				add("video.filtering", boolean(choice.filtering));
				add("video.integer_scale", boolean(choice.integerScale));
			}
			if (persistent && !RG52SavedProfiles::applyRoute(gameId, psp ? "ppsspp-modern" : ra ? "retroarch64" : "launch", "{" + fields + "}"))
			{
				window->pushGui(new GuiMsgBox(window, _("Could not save the game profile. The game was not launched.")));
				return;
			}
			const auto launch = mLaunch;
			delete this;
			launch(choice);
		});
		addEntry(_("CANCEL"), false, [this] { delete this; });
		const auto width = Renderer::getScreenWidth() * 0.64f;
		const auto height = Renderer::getScreenHeight() * 0.74f;
		setSize(width, height);
		setPosition((Renderer::getScreenWidth() - width) * 0.5f, (Renderer::getScreenHeight() - height) * 0.5f);
	}

	bool input(InputConfig* config, Input input) override
	{
		if (config->isMappedTo(BUTTON_BACK, input) && input.value != 0)
		{
			delete this;
			return true;
		}
		GuiComponent::input(config, input);
		return true;
	}

private:
	std::shared_ptr<OptionListComponent<int>> addSetting(Window* window, const std::string& label, int selected, bool persistent)
	{
		auto item = std::make_shared<OptionListComponent<int>>(window, label, false);
		item->add(persistent ? _("INHERIT") : _("SYSTEM DEFAULT"), -1, selected == -1);
		item->add(_("OFF"), 0, selected == 0);
		item->add(_("ON"), 1, selected == 1);
		addWithLabel(label, item);
		return item;
	}

	std::function<void(const RG52PerformancePilot::Options&)> mLaunch;
	std::shared_ptr<OptionListComponent<int>> mFiltering;
	std::shared_ptr<OptionListComponent<int>> mIntegerScale;
	std::shared_ptr<OptionListComponent<int>> mPspScale;
	std::shared_ptr<OptionListComponent<int>> mPspFilter;
	std::shared_ptr<OptionListComponent<std::string>> mGovernor;
};
}

void GuiQuickMenu::openPerformance()
{
	auto* view = ViewController::get();
	const auto& state = view->getState();
	FileData* game = nullptr;
	if (state.viewing == ViewController::GAME_LIST)
	{
		auto list = view->getGameListView(state.getSystem(), false);
		if (list)
			game = list->getCursor();
	}
	if (!game || game->getType() != GAME)
	{
		mWindow->pushGui(new GuiMsgBox(mWindow, _("Select a supported game first.")));
		return;
	}
	std::string emulator = game->getEmulator();
	auto* env = game->getSystemEnvData();
	if (emulator.empty())
		emulator = env->getDefaultEmulator();
	std::string core = game->getCore();
	if (core.empty())
		core = env->getDefaultCore(emulator);
	auto custom = env->getEmulatorCommandLine(emulator);
	const auto& command = custom.empty() ? env->mLaunchCommand : custom;
	const auto rom = Utils::FileSystem::getPreferredPath(game->getPath());
	const bool persistent = RG52SavedProfiles::enabled();
	const bool common = persistent && RG52SavedProfiles::supportsLaunch(command);
	const bool psp = RG52PerformancePilot::enabled() && RG52SavedProfiles::supportsPsp(game->getSystemName(), emulator, command, rom);
	const bool ra = RG52PerformancePilot::enabled() && RG52PerformancePilot::supported(game->getSystemName(), emulator, core, command);
	if (!common && !ra && !psp)
	{
		mWindow->pushGui(new GuiMsgBox(mWindow, _("This launcher does not expose a Performance setting.")));
		return;
	}
	const std::string id = game->getSystemName() + ":" + rom;
	RG52SavedProfiles::Form initial;
	if (persistent && !RG52SavedProfiles::loadRoute(id, initial, psp ? "ppsspp-modern" : ra ? "retroarch64" : "launch"))
	{
		mWindow->pushGui(new GuiMsgBox(mWindow, _("Could not read saved game profiles.")));
		return;
	}
	mWindow->pushGui(new PilotPerformanceMenu(mWindow, persistent, ra, psp, common, initial, id, [this, view, game, id, persistent](const RG52PerformancePilot::Options& choice) {
		if (!persistent)
			RG52PerformancePilot::pending() = {id, choice};
		closeAndRun([view, game] { view->launch(game); });
	}));
}

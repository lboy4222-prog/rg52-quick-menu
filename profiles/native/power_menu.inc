namespace
{
	class QuickBatteryTile : public GuiComponent
	{
	public:
		explicit QuickBatteryTile(Window* window) : GuiComponent(window)
		{
			mNumber = std::make_shared<TextComponent>(window, "--",
				ThemeData::getMenuTheme()->Title.font, 0xffffffff, ALIGN_CENTER);
			addChild(mNumber.get());
		}

		void setPercent(int percent)
		{
			mPercent = percent;
			mNumber->setText(percent < 0 ? "--" : std::to_string(percent) + "%");
		}

		void onSizeChanged() override
		{
			mNumber->setPosition(mSize.x() * .11f, mSize.y() * .19f);
			mNumber->setSize(mSize.x() * .73f, mSize.y() * .62f);
		}

		void render(const Transform4x4f& parent) override
		{
			const auto frame = parent * getTransform();
			Renderer::setMatrix(frame);
			const float w = mSize.x(), h = mSize.y();
			if (w <= 0.0f || h <= 0.0f)
				return;
			Renderer::drawRect(w*.11f, h*.13f, w*.73f, h*.74f, 0xa9c8deff);
			Renderer::drawRect(w*.84f, h*.35f, w*.055f, h*.30f, 0xa9c8deff);
			Renderer::drawRect(w*.13f, h*.18f, w*.69f, h*.64f, 0x1c3044ff);
			if (mPercent > 0)
				Renderer::drawRect(w*.13f, h*.18f, w*.69f*mPercent/100.0f, h*.64f, 0x275777ff);
			renderChildren(frame);
		}

	private:
		int mPercent = -1;
		std::shared_ptr<TextComponent> mNumber;
	};

	class QuickPowerMenu : public MenuComponent
	{
	public:
		explicit QuickPowerMenu(Window* window) : MenuComponent(window, _("POWER"))
		{
			auto theme = ThemeData::getMenuTheme();
			mTile = std::make_shared<QuickBatteryTile>(window);
			mTile->setSize(0.0f, theme->Title.font->getHeight() * 2.7f);
			ComponentListRow battery;
			battery.addElement(mTile, true, false);
			addRow(battery);
			mReadout = std::make_shared<QuickDiagnosticReadout>(window);
			ComponentListRow details;
			details.addElement(mReadout, true, false);
			addRow(details);
			if (!Settings::getInstance()->getBool("ShowOnlyExit"))
			{
				addEntry(_("RESTART SYSTEM"), true, [window] { GuiMenu::confirmSystemPower(window, true); });
				addEntry(_("SHUT DOWN"), true, [window] { GuiMenu::confirmSystemPower(window, false); });
			}
			addEntry(_("BACK"), false, [this] { delete this; }, "", true);
			const float width = Renderer::getScreenWidth() * 0.52f;
			const float height = Renderer::getScreenHeight() * 0.90f;
			setSize(width, height);
			setPosition(0.0f, (Renderer::getScreenHeight() - height) * 0.5f);
			sample();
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

		void update(int deltaTime) override
		{
			if (mWindow->peekGui() == this && Clock::now() >= mNext)
				sample();
			MenuComponent::update(deltaTime);
		}

	private:
		using Clock = std::chrono::steady_clock;
		Clock::time_point mNext;
		std::shared_ptr<QuickBatteryTile> mTile;
		std::shared_ptr<QuickDiagnosticReadout> mReadout;

		void sample()
		{
			const char* helper = "/usr/lib/rg52-quick-menu/power_status.py";
			std::string output;
			if (RG52SavedProfiles::validHelper(helper))
				output = getShOutput(std::string("/usr/bin/python3 -I -B ") + helper + " library");
			mNext = Clock::now() + std::chrono::seconds(5);
			output = output.size() <= 230 ? "|" + output + "|" : "";
			const auto read = [&output](const char* field) -> std::string {
				const std::string key = std::string("|") + field + "=";
				const size_t pos = output.find(key);
				if (pos == std::string::npos)
					return "";
				const size_t start = pos + key.size();
				const auto value = output.substr(start, output.find('|', start) - start);
				if (value.empty() || value.size() > 32 ||
					value.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ -,./") != std::string::npos)
					return "";
				return value;
			};
			const std::string pct = read("percent");
			int percent = -1;
			if (!pct.empty() && pct.size() <= 3 && pct.find_first_not_of("0123456789") == std::string::npos)
			{
				const int parsed = std::stoi(pct);
				if (parsed <= 100)
					percent = parsed;
			}
			mTile->setPercent(percent);
			auto status = read("status");
			const auto temperature = read("temp");
			std::vector<std::string> details = {
				status.empty() ? _("BATTERY UNAVAILABLE") : status,
				_("BATTERY TEMP") + std::string(": ") + (temperature.empty() ? "--" : temperature)
			};
			const std::pair<const char*, std::string> labels[] = {
				{"external", _("EXTERNAL POWER")}, {"draw", _("BATTERY DRAW")}, {"charge", _("CHARGE RATE")},
				{"voltage", _("VOLTAGE")}
			};
			for (const auto& item : labels)
			{
				const auto value = read(item.first);
				if (!value.empty())
					details.push_back(item.second + ": " + value);
			}
			mReadout->setLines(details);
		}
	};
}

void GuiQuickMenu::openPower()
{
	mWindow->pushGui(new QuickPowerMenu(mWindow));
}

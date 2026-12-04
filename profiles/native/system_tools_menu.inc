namespace
{
	// Each reading has its own text cache. A narrow sidebar must not depend on
	// TextComponent wrapping and clipping a single tall multiline readout.
	class QuickDiagnosticReadout : public GuiComponent
	{
	public:
		explicit QuickDiagnosticReadout(Window* window) : GuiComponent(window)
		{
			const auto theme = ThemeData::getMenuTheme();
			const auto baseFont = theme->TextSmall.font;
			const int maxSize = std::max(8, static_cast<int>(Renderer::getScreenHeight() * .032f));
			const auto font = Font::get(std::min(baseFont->getSize(), maxSize), baseFont->getPath());
			mLineHeight = font->getHeight();
			for (auto& line : mLines)
			{
				line = std::make_shared<TextComponent>(window, "", font, theme->Text.color);
				addChild(line.get());
			}
			setSize(0.0f, mLineHeight * 6.0f);
		}

		void setLines(const std::vector<std::string>& lines)
		{
			for (size_t i = 0; i < 6; ++i)
				mLines[i]->setText(i < lines.size() ? lines[i] : "");
		}

		void onSizeChanged() override
		{
			for (size_t i = 0; i < 6; ++i)
			{
				mLines[i]->setPosition(0.0f, i * mLineHeight);
				mLines[i]->setSize(mSize.x(), mLineHeight);
			}
		}

	private:
		std::shared_ptr<TextComponent> mLines[6];
		float mLineHeight;
	};

	class QuickSystemTools : public MenuComponent
	{
	public:
		explicit QuickSystemTools(Window* window)
			: MenuComponent(window, _("SYSTEM TOOLS"))
		{
			mReadout = std::make_shared<QuickDiagnosticReadout>(window);
			ComponentListRow dataRow;
			dataRow.addElement(mReadout, true);
			addRow(dataRow);
			if (UIModeController::getInstance()->isUIModeFull())
				addEntry(_("OPEN DARKOS OPTIONS"), true, [this] {
					if (!UIModeController::getInstance()->isUIModeFull())
						return;
					mNext = Clock::time_point();
					mWindow->pushGui(new GuiTools(mWindow));
				});
			addEntry(_("BACK"), false, [this] { delete this; });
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
		std::shared_ptr<QuickDiagnosticReadout> mReadout;

		void sample()
		{
			const char* helper = "/usr/lib/rg52-quick-menu/system_tools.py";
			std::string output;
			if (RG52SavedProfiles::validHelper(helper))
				output = getShOutput(std::string("/usr/bin/python3 -I -B ") + helper + " library");
			mNext = Clock::now() + std::chrono::seconds(5);

			const std::pair<const char*, std::string> labels[] = {
				{"soc", _("SOC TEMP")}, {"cpu", _("CPU CLOCK")}, {"gpu", _("GPU CLOCK")},
				{"ram", _("RAM USED")}, {"roms", _("ROM SPACE FREE")}, {"roms2", _("SD2 SPACE FREE")}
			};
			std::vector<std::string> readout;
			if (output.size() <= 200)
			{
				output = "|" + output + "|";
				for (const auto& entry : labels)
				{
					const std::string key = std::string("|") + entry.first + "=";
					const size_t pos = output.find(key);
					if (pos == std::string::npos)
						continue;
					const size_t start = pos + key.size();
					const auto value = output.substr(start, output.find('|', start) - start);
					if (value.empty() || value.size() > 28 ||
						value.find_first_not_of("0123456789 -./CMHzGibB") != std::string::npos)
						continue;
					readout.push_back(entry.second + ": " + value);
				}
			}
			if (readout.empty())
				readout.push_back(_("NO DATA AVAILABLE"));
			mReadout->setLines(readout);
		}
	};
}

void GuiQuickMenu::openSystemTools()
{
	mWindow->pushGui(new QuickSystemTools(mWindow));
}

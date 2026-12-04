
// The library uses the in-game sidebar's 1280x720 reference coordinates and
// palette, but keeps EmulationStation's own controls and callbacks.
void GuiQuickMenu::addQuickEntry(const std::string& label, bool arrow, const std::function<void()>& action)
{
	mQuickLabels.push_back(label);
	addEntry(label, arrow, action);
}

void GuiQuickMenu::render(const Transform4x4f& parent)
{
	const auto frame = parent * getTransform();
	const float x = Renderer::getScreenWidth() / 1280.f;
	const float y = Renderer::getScreenHeight() / 720.f;
	const auto rect = [&frame, x, y](float left, float top, float width, float height, unsigned color) {
		Renderer::setMatrix(frame);
		Renderer::drawRect(left * x, top * y, width * x, height * y, color);
	};
	const auto makeText = [this, x, y](const std::string& text, int size, unsigned color) {
		auto font = Font::get(std::max(8, static_cast<int>(size * y)));
		auto result = std::make_shared<TextComponent>(mWindow, text, font, color);
		result->setSize(230 * x, font->getHeight());
		return result;
	};
	if (mQuickText.empty())
	{
		for (const auto& label : mQuickLabels)
			mQuickText.push_back(makeText(label, 17, 0xffffffff));
		mQuickTitle = makeText(_("QUICK MENU"), 24, 0xffffffff);
		mQuickFooter = makeText(_("A SELECT   B BACK"), 16, 0xa9c8deff);
		mQuickAdjust = makeText(_("LEFT RIGHT ADJUST"), 16, 0xa9c8deff);
		for (size_t i = 0; i < mQuickLevels.size(); ++i)
			mQuickValues.push_back(makeText("", 16, 0xa9c8deff));
	}
	const auto text = [&frame, x, y](const std::shared_ptr<TextComponent>& component, float left, float top) {
		component->setPosition(left * x, top * y);
		component->render(frame);
	};
	rect(0, 0, 288, 720, 0x142235ff);
	rect(0, 0, 288, 6, 0x66c0ffff);
	text(mQuickTitle, 20, 25);
	const size_t levelStart = mQuickLabels.size() - mQuickLevels.size();
	for (size_t i = 0; i < mQuickText.size(); ++i)
	{
		const float top = 102.f + i * 55.f;
		rect(17, top, 254, 48, static_cast<int>(i) == quickCursorIndex() ? 0x275777ff : 0x1c3044ff);
		if (i < levelStart)
		{
			text(mQuickText[i], 28, top + 12);
			continue;
		}
		const size_t level = i - levelStart;
		text(mQuickText[i], 28, top + 2);
		const auto& slider = mQuickLevels[level];
		const auto& value = mQuickValues[level];
		if (slider)
		{
			const int amount = static_cast<int>(slider->getValue() + .5f);
			rect(28, top + 32, 157, 6, 0x52667aff);
			if (amount > 0)
				rect(28, top + 32, 157 * amount / 100.f, 6, 0x66c0f4ff);
			const auto label = std::to_string(amount) + "%";
			if (value->getValue() != label)
				value->setText(label);
			value->setSize(45 * x, value->getSize().y());
			text(value, 210, top + 24);
		}
		else
		{
			if (value->getValue().empty())
				value->setText(_("UNAVAILABLE"));
			text(value, 28, top + 24);
		}
	}
	const float footer = std::max(410.f, 118.f + mQuickLabels.size() * 55.f);
	text(mQuickFooter, 22, footer - 4);
	text(mQuickAdjust, 22, footer + 19);
}

#!/usr/bin/env python3
"""Stage the narrow native Performance pilot on an already patched FCAMOD checkout."""
from pathlib import Path
import argparse
import shutil


def once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"Unexpected patched frontend: need exactly one {old!r}")
    return text.replace(old, new, 1)


def stage_stock_power(es):
    # Move the existing confirmed callbacks to a shared entry point unchanged.
    stock = es / "guis/GuiMenu.cpp"
    header = es / "guis/GuiMenu.h"
    original = stock.read_text()
    for block, reboot in (
        ("\trow.makeAcceptInputHandler([window] {\n\t\twindow->pushGui(new GuiMsgBox(window, _(\"REALLY RESTART?\"), _(\"YES\"),\n\t\t\t[] {\n\t\t\tScripting::fireEvent(\"quit\", \"reboot\");\n\t\t\tScripting::fireEvent(\"reboot\");\n\t\t\tif (quitES(QuitMode::REBOOT) != 0)\n\t\t\t\tLOG(LogWarning) << \"Restart terminated with non-zero result!\";\n\t\t}, _(\"NO\"), nullptr));\n\t});", "true"),
        ("\trow.makeAcceptInputHandler([window] {\n\t\twindow->pushGui(new GuiMsgBox(window, _(\"REALLY SHUTDOWN?\"), _(\"YES\"),\n\t\t\t[] {\n\t\t\tScripting::fireEvent(\"quit\", \"shutdown\");\n\t\t\tScripting::fireEvent(\"shutdown\");\n\t\t\tif (quitES(QuitMode::SHUTDOWN) != 0)\n\t\t\t\tLOG(LogWarning) << \"Shutdown terminated with non-zero result!\";\n\t\t}, _(\"NO\"), nullptr));\n\t});", "false"),
    ):
        original = once(original, block,
                        "\trow.makeAcceptInputHandler([window] { confirmSystemPower(window, " + reboot + "); });")
    original = once(original, "void GuiMenu::openQuitMenu()", "void GuiMenu::confirmSystemPower(Window* window, bool reboot)\n{\n\tif (reboot)\n\t{\n\t\twindow->pushGui(new GuiMsgBox(window, _(\"REALLY RESTART?\"), _(\"YES\"),\n\t\t\t[] {\n\t\t\tScripting::fireEvent(\"quit\", \"reboot\");\n\t\t\tScripting::fireEvent(\"reboot\");\n\t\t\tif (quitES(QuitMode::REBOOT) != 0)\n\t\t\t\tLOG(LogWarning) << \"Restart terminated with non-zero result!\";\n\t\t}, _(\"NO\"), nullptr));\n\t}\n\telse\n\t{\n\t\twindow->pushGui(new GuiMsgBox(window, _(\"REALLY SHUTDOWN?\"), _(\"YES\"),\n\t\t\t[] {\n\t\t\tScripting::fireEvent(\"quit\", \"shutdown\");\n\t\t\tScripting::fireEvent(\"shutdown\");\n\t\t\tif (quitES(QuitMode::SHUTDOWN) != 0)\n\t\t\t\tLOG(LogWarning) << \"Shutdown terminated with non-zero result!\";\n\t\t}, _(\"NO\"), nullptr));\n\t}\n}\n\n" + "void GuiMenu::openQuitMenu()")
    stock.write_text(original)
    header.write_text(once(header.read_text(), "\tGuiMenu(Window* window, bool animate = true);",
                           "\tGuiMenu(Window* window, bool animate = true);\n"
                           "\tstatic void confirmSystemPower(Window* window, bool reboot);"))


def stage_cover_caption(source):
    app, core = source / "es-app/src/views/gamelist", source / "es-core/src/components"
    view_h, view = app / "GridGameListView.h", app / "GridGameListView.cpp"
    grid = core / "ImageGridComponent.h"
    tile_h, tile = core / "GridTileComponent.h", core / "GridTileComponent.cpp"

    h = once(view_h.read_text(), "\tvirtual void onShow();",
             "\tvirtual void onShow();\n\tvoid onHide() override;\n\tvoid update(int deltaTime) override;")
    h = once(h, "\tvoid updateInfoPanel();",
             "\tvoid updateInfoPanel();\n\tvoid resetCoverCaption();\n"
             "\tbool mCoverCaptionEnabled = false;\n\tint mCoverCaptionWait = -1;")
    view_h.write_text(h)
    s = once(view.read_text(), "{ updateInfoPanel(); });", "{ resetCoverCaption(); updateInfoPanel(); });")
    s = once(s, "\tISimpleGameListView::onShow();\n\tupdateInfoPanel();",
             "\tISimpleGameListView::onShow();\n\tresetCoverCaption();\n\tupdateInfoPanel();")
    s = once(s, '\tmName.applyTheme(theme, getName(), "md_name", ALL);',
             '''	mName.applyTheme(theme, getName(), "md_name", ALL);
	mCoverCaptionEnabled = Settings::getInstance()->getString("ThemeSet") == "es-theme-steam-inspired" &&
		mRoot->getSystem()->isCollection() &&
		(mRoot->getSystem()->getName() == "all" || mRoot->getSystem()->getName() == "favorites");
	if (mCoverCaptionEnabled)
		mName.setVisible(false);
	resetCoverCaption();''')
    s = once(s, "void GridGameListView::updateInfoPanel()", '''void GridGameListView::resetCoverCaption()
{
	mGrid.setSelectedCoverCaption("");
	mCoverCaptionWait = mCoverCaptionEnabled ? 500 : -1;
}

void GridGameListView::onHide()
{
	mCoverCaptionWait = -1;
	mGrid.setSelectedCoverCaption("");
	ISimpleGameListView::onHide();
}

void GridGameListView::update(int deltaTime)
{
	ISimpleGameListView::update(deltaTime);
	if (mCoverCaptionWait < 0 || mGrid.size() == 0 || mGrid.getScrollingVelocity() != 0)
		return;
	mCoverCaptionWait -= deltaTime;
	if (mCoverCaptionWait > 0)
		return;

	mCoverCaptionWait = -1; // Only rebuild the text once per settled selection.
	auto* file = mGrid.getSelected();
	if (file && file->getType() == GAME)
		mGrid.setSelectedCoverCaption(file->getName());
}

void GridGameListView::updateInfoPanel()''')
    s = once(s, '\t\tmName.setValue(file->getMetadata().get("name"));',
             '\t\tif (!mCoverCaptionEnabled)\n\t\t\tmName.setValue(file->getMetadata().get("name"));')
    view.write_text(s)
    g = once(grid.read_text(), "\tstd::shared_ptr<GridTileComponent> getSelectedTile();", '''	std::shared_ptr<GridTileComponent> getSelectedTile();
	void setSelectedCoverCaption(const std::string& caption)
	{
		mCoverCaption.visible = !caption.empty();
		if (mCoverCaption.visible && mCoverCaption.text != caption)
		{
			mCoverCaption.text = caption;
			mCoverCaption.cache.reset();
		}
	}''')
    g = once(g, "\tstd::function<void(CursorState state)> mCursorChangedCallback;",
             "\tstd::function<void(CursorState state)> mCursorChangedCallback;\n"
             "\tGridCoverCaption mCoverCaption;")
    g = once(g, "\t\t\tselectedTile->render(tileTrans);",
             "\t\t\tselectedTile->render(tileTrans);\n"
             "\t\tif (mCoverCaption.visible)\n"
             "\t\t\tselectedTile->renderCoverCaption(tileTrans, mCoverCaption);")
    grid.write_text(g)
    th = once(tile_h.read_text(), "class GridTileComponent : public GuiComponent", '''struct GridCoverCaption
{
	std::string text;
	std::shared_ptr<Font> font;
	std::shared_ptr<TextCache> cache;
	float width = 0.f;
	float height = 0.f;
	float textHeight = 0.f;
	bool visible = false;
};

class GridTileComponent : public GuiComponent''')
    tile_h.write_text(once(th, "\tvoid renderContent(const Transform4x4f& parentTrans);",
                          "\tvoid renderContent(const Transform4x4f& parentTrans);\n"
                          "\tvoid renderCoverCaption(const Transform4x4f& parent, GridCoverCaption& caption);"))
    tile.write_text(tile.read_text() + '''
void GridTileComponent::renderCoverCaption(const Transform4x4f& parent, GridCoverCaption& caption)
{
	if (!mVisible || mImage == nullptr || !mImage->hasImage())
		return;
	const auto dim = mImage->getSize();
	const auto pos = mImage->getPosition();
	const auto origin = mImage->getOrigin();
	const float left = std::max(0.f, pos.x() - dim.x() * origin.x());
	const float right = std::min(mSize.x(), pos.x() + dim.x() * (1.f - origin.x()));
	const float top = std::max(0.f, pos.y() - dim.y() * origin.y());
	const float bottom = std::min(mSize.y(), pos.y() + dim.y() * (1.f - origin.y()));
	const float width = right - left;
	const float height = bottom - top;
	const float padX = std::min(10.f, width * .08f);
	const float padY = std::min(8.f, height * .06f);
	const float inner = width - padX * 2;
	if (inner < 12.f || height < 16.f)
		return;
	if (!caption.cache || caption.width != width || caption.height != height)
	{
		caption.width = width;
		caption.height = height;
		constexpr float spacing = 1.20f;
		int size = std::max(12, static_cast<int>(Renderer::getScreenHeight() * .028f));
		std::string wrapped;
		Vector2f metrics;
		for (; size >= 6; --size)
		{
			caption.font = Font::get(size);
			wrapped = caption.font->wrapText(caption.text, inner);
			metrics = caption.font->sizeText(wrapped, spacing);
			if (metrics.x() <= inner && metrics.y() <= height - 2 * padY)
				break;
		}
		caption.textHeight = metrics.y();
		caption.cache.reset(caption.font->buildTextCache(wrapped, Vector2f(padX, padY),
			0xffffffff, inner, ALIGN_CENTER, spacing));
	}
	const float bandHeight = std::min(height, caption.textHeight + padY * 2);
	auto frame = getTransform() * parent;
	frame.translate(Vector3f(left, top + (height - bandHeight) * .5f, 0.f));
	const auto xy = frame.translation();
	Renderer::pushClipRect(Vector2i(static_cast<int>(xy.x()), static_cast<int>(xy.y())),
		Vector2i(static_cast<int>(width * frame.r0().x()), static_cast<int>(bandHeight * frame.r1().y())));
	Renderer::setMatrix(frame);
	Renderer::drawRect(0, 0, width, bandHeight, 0x0b1a26e8);
	caption.font->renderTextCache(caption.cache.get());
	Renderer::popClipRect();
}
''')

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    a = p.parse_args()
    es = a.source / "es-app/src"
    here = Path(__file__).resolve().parent
    filedata = es / "FileData.cpp"
    quick = es / "guis/GuiQuickMenu.cpp"
    interface = es / "guis/GuiQuickMenu.h"
    destination = es / "RG52PerformancePilot.h"
    if destination.exists():
        raise SystemExit("Performance pilot already staged")
    data = once(filedata.read_text(), '#include "RG52SessionRegistry.h"',
                '#include "RG52SessionRegistry.h"\n#include "RG52PerformancePilot.h"\n#include "RG52SavedProfiles.h"')
    data = once(data, '\tcommand = Utils::String::replace(command, "%GOVERNOR%", governor);',
                '''	// Consume only a one-shot choice supplied by the native Performance page.
	const auto performanceSelection = RG52PerformancePilot::pending();
	RG52PerformancePilot::pending() = RG52PerformancePilot::Selection();
	RG52PerformancePilot::Scratch performanceScratch;
	const char* performanceProfile = "";
	const char* quitKind = "";
	std::string raLauncher;
	const std::string performanceIdentity = getSystemName() + ":" + rom_raw;
	const bool launchPerformance = RG52SavedProfiles::enabled() && RG52SavedProfiles::supportsLaunch(command);
	std::string launchGovernor = governor;
	if (launchPerformance)
	{
		RG52SavedProfiles::Form stock;
		if (RG52SavedProfiles::loadRoute(performanceIdentity, stock, "launch")
			&& RG52SavedProfiles::supportedGovernor(stock.governor))
		{
			launchGovernor = stock.governor;
			if (command == "love.sh %ROM%")
				command = "sudo perfmax %GOVERNOR% %ROM%; love.sh %ROM%; rg52_status=$?; sudo perfnorm; exit \\"$rg52_status\\"";
		}
		performanceProfile = "launch";
	}
	if (RG52PerformancePilot::enabled()
		&& RG52PerformancePilot::supported(getSystemName(), emulator, core, command))
	{
		RG52PerformancePilot::Options options;
		bool profileLoaded = false;
		if (RG52SavedProfiles::enabled())
		{
			RG52SavedProfiles::Form saved;
			if ((profileLoaded = RG52SavedProfiles::load(performanceIdentity, saved)))
				options = saved.effective;
			else
				LOG(LogWarning) << "RG52 saved profile unavailable; launching normally.";
		}
		else if (performanceSelection.gameIdentity == performanceIdentity)
			options = performanceSelection.options;
		const bool quit = profileLoaded && RG52SavedProfiles::quitBridgeEnabled(false);
		raLauncher = RG52PerformancePilot::retroarchAnchor(command);
		raLauncher.resize(raLauncher.size() - 3);
		if (!performanceScratch.apply(command, options, quit))
			LOG(LogWarning) << "RG52 Performance pilot could not stage settings; launching normally.";
		else if (profileLoaded)
		{
			performanceProfile = "retroarch64";
			if (quit)
				quitKind = "ra";
		}
	}
	else if (RG52PerformancePilot::enabled()
		&& RG52SavedProfiles::supportsPsp(getSystemName(), emulator, command, rom_raw))
	{
		if (RG52SavedProfiles::stagePsp(rom_raw))
		{
			performanceProfile = "ppsspp-modern";
			if (RG52SavedProfiles::quitBridgeEnabled(true))
				quitKind = "psp";
		}
		else
			LOG(LogWarning) << "RG52 PSP profile could not stage isolated launch settings.";
	}

	if (launchPerformance && getSystemName() == "ppsspp" && emulator == "standalone"
		&& command == "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/ppsspp.sh %EMULATOR% %ROM%; sudo perfnorm"
		&& RG52SavedProfiles::quitBridgeEnabled(true))
		quitKind = "psp";
	const char* customExit = std::getenv("RG52_CUSTOM_PORT_EXIT");
	const bool scopedPort = customExit && std::string(customExit) == "1"
		&& getSystemName() == "ports" && emulator.empty()
		&& command == "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 %ROM%; sudo perfnorm"
		&& RG52SavedProfiles::validHelper("/usr/lib/rg52-quick-menu/scope_launch.py");
	if (getSystemName() == "ports" && emulator.empty() && rom_raw == "/roms/ports/The Powder Toy.sh"
		&& command == "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 %ROM%; sudo perfnorm"
		&& RG52SavedProfiles::quitBridgeEnabled(true))
		quitKind = "port";
	if (*quitKind)
	{
		const std::string anchor = std::string(quitKind) == "ra" ? raLauncher
			: std::string(quitKind) == "psp" ? "/usr/local/bin/ppsspp.sh " : "nice -n -19 ";
		auto offset = command.find(anchor);
		if (offset != std::string::npos)
		{
			if (std::string(quitKind) == "port")
				offset += anchor.size();
			command.insert(offset, std::string("/usr/bin/python3 -I -B /usr/lib/rg52-quick-menu/launch_quit.py ") + quitKind + " ");
		}
	}
	if (scopedPort)
	{
		const std::string nice = "nice -n -19 ";
		const auto offset = command.find(nice);
		if (offset != std::string::npos)
			command.insert(offset + nice.size(), "/usr/bin/python3 -I -B /usr/lib/rg52-quick-menu/scope_launch.py ");
	}
	command = Utils::String::replace(command, "%GOVERNOR%", launchGovernor);''')
    cpp = once(quick.read_text(), '#include "SystemData.h"',
               '#include "SystemData.h"\n#include "Window.h"\n#include "RG52PerformancePilot.h"\n#include "RG52SavedProfiles.h"'
               '\n#include "components/OptionListComponent.h"\n#include "guis/GuiMsgBox.h"\n#include "guis/GuiDetectDevice.h"'
               '\n#include "utils/FileSystemUtil.h"\n#include "views/gamelist/IGameListView.h"')
    cpp = once(cpp, 'addEntry(_("PERFORMANCE  (COMING SOON)"), false, placeholder);',
               '''if (RG52PerformancePilot::enabled() || RG52SavedProfiles::enabled())
		addEntry(_("PERFORMANCE"), true, [this] { openPerformance(); });
	else
		addEntry(_("PERFORMANCE  (COMING SOON)"), false, placeholder);''')
    cpp = once(cpp, 'addEntry(_("CONTROLS  (COMING SOON)"), false, placeholder);',
               '''addEntry(_("CONTROLS"), true, [this] {
		Window* window = mWindow;
		closeAndRun([window] {
			window->pushGui(new GuiMsgBox(window, _("ARE YOU SURE YOU WANT TO CONFIGURE INPUT?"),
				_("YES"), [window] { window->pushGui(new GuiDetectDevice(window, false, nullptr)); },
				_("NO"), nullptr));
		});
	});''')
    cpp = once(cpp, '#include "components/OptionListComponent.h"',
               '#include "components/OptionListComponent.h"\n#include "components/SliderComponent.h"\n#include "platform.h"\n#include "guis/GuiTools.h"\n#include "guis/GuiMenu.h"\n#include "Settings.h"\n#include "views/UIModeController.h"\n#include <chrono>')
    cpp = once(cpp, '\taddEntry(_("SYSTEM SETTINGS  (COMING SOON)"), false, placeholder);\n', '')
    cpp = once(cpp, '\taddEntry(_("POWER  (COMING SOON)"), false, placeholder);',
               '\taddEntry(_("POWER"), true, [this] { openPower(); });\n'
               '\taddLiveLevel(_("BRIGHTNESS"), "brightness", 1);\n'
               '\taddLiveLevel(_("VOLUME"), "volume", 0);')
    cpp += "\n" + (here / "performance_menu.inc").read_text()
    cpp = once(cpp, 'addEntry(_("SYSTEM TOOLS  (COMING SOON)"), false, placeholder);',
               'addEntry(_("SYSTEM TOOLS"), true, [this] { openSystemTools(); });')
    cpp += "\n" + (here / "system_levels_menu.inc").read_text()
    cpp += "\n" + (here / "system_tools_menu.inc").read_text()
    cpp += "\n" + (here / "power_menu.inc").read_text()
    # Keep native input/actions and restyle only the library Quick Menu.
    pivot = cpp.index("bool GuiQuickMenu::input")
    cpp = cpp[:pivot].replace("addEntry(", "addQuickEntry(") + cpp[pivot:]
    cpp = once(cpp, 'MenuComponent(window, _("QUICK ACCESS"))',
               'MenuComponent(window, _("QUICK MENU"))')
    cpp = once(cpp, 'Renderer::getScreenWidth() * 0.38f', 'Renderer::getScreenWidth() * 0.225f')
    cpp = cpp.replace('const float height = Renderer::getScreenHeight() * 0.90f;',
                      'const float height = Renderer::getScreenHeight();', 1)
    cpp += "\n" + (here / "quick_sidebar_skin.inc").read_text()
    menu_header = a.source / "es-core/src/components/MenuComponent.h"
    menu_header.write_text(once(menu_header.read_text(), "private:\n\tvoid updateSize();",
                               "protected:\n\tint quickCursorIndex() const { return mList->getCursorId(); }\n\nprivate:\n\tvoid updateSize();"))
    grid_view = es / "views/gamelist/GridGameListView.cpp"
    prompts = grid_view.read_text()
    prompts = once(prompts, '\t\tprompts.push_back(HelpPrompt("lr", _("SYSTEM")));',
                   '''	{
		auto* system = mRoot->getSystem();
		const auto& name = system->getName();
		const bool usesTabs = Settings::getInstance()->getString("ThemeSet") == "es-theme-steam-inspired" &&
			system->isCollection() && (name == "recent" || name == "all" || name == "favorites");
		prompts.push_back(HelpPrompt("lr", usesTabs ? _("TABS") : _("SYSTEM")));
	}''')
    grid_view.write_text(prompts)
    stage_cover_caption(a.source)
    font_dir = a.source / "es-core/src/resources"
    font_header = font_dir / "Font.h"
    font_header.write_text(once(font_header.read_text(),
                                'inline static const char* getDefaultPath() { return FONT_PATH_REGULAR; }',
                                'static const char* getDefaultPath();'))
    font_source = font_dir / "Font.cpp"
    font_source.write_text(font_source.read_text() + '''
const char* Font::getDefaultPath()
{
	static const char* const inter = "/roms/themes/es-theme-steam-inspired/_art/InterVariable.ttf";
	return ResourceManager::getInstance()->fileExists(inter) ? inter : FONT_PATH_REGULAR;
}
''')
    stage_stock_power(es)
    hpp = once(interface.read_text(), '\tvoid navigateLibrary();',
               '\tvoid navigateLibrary();\n\tvoid openPerformance();\n\tvoid openSystemTools();\n\tvoid openPower();\n\tvoid addLiveLevel(const std::string& label, const char* name, int minimum);')
    hpp = once(hpp, "class GuiQuickMenu :", "class SliderComponent;\n\nclass GuiQuickMenu :")
    hpp = once(hpp, "\tvoid navigateHome();", """\tvoid render(const Transform4x4f& parent) override;
\tvoid addQuickEntry(const std::string& label, bool arrow, const std::function<void()>& action);
\tstd::vector<std::string> mQuickLabels;
\tstd::vector<std::shared_ptr<TextComponent>> mQuickText, mQuickValues;
\tstd::vector<std::shared_ptr<SliderComponent>> mQuickLevels;
\tstd::shared_ptr<TextComponent> mQuickTitle, mQuickFooter, mQuickAdjust;
\tvoid navigateHome();""")
    registry = es / "RG52SessionRegistry.cpp"
    record = es / "RG52SessionRegistry.h"
    registry_cpp = once(registry.read_text(), '\t\twriteJsonString(writer, "command_digest", record.commandDigest);',
                        '\t\twriteJsonString(writer, "command_digest", record.commandDigest);\n'
                        '\t\tif (!record.performanceProfile.empty())\n'
                        '\t\t\twriteJsonString(writer, "performance_profile", record.performanceProfile);')
    record_hpp = once(record.read_text(), '\tstd::string commandDigest;',
                      '\tstd::string commandDigest;\n\tstd::string performanceProfile;')
    data = once(data, 'const RG52SessionRegistry::SessionRecord sessionRecord =',
                'RG52SessionRegistry::SessionRecord sessionRecord =')
    data = once(data, '\tRG52SessionRegistry::publishLaunching(sessionRecord);',
                '\tif (performanceIdentity == sessionRecord.gameIdentity)\n'
                '\t\tsessionRecord.performanceProfile = performanceProfile;\n'
                '\tRG52SessionRegistry::publishLaunching(sessionRecord);')
    registry.write_text(registry_cpp)
    record.write_text(record_hpp)
    filedata.write_text(data)
    quick.write_text(cpp)
    interface.write_text(hpp)
    shutil.copyfile(here / "RG52PerformancePilot.h", destination)
    shutil.copyfile(here / "RG52SavedProfiles.h", es / "RG52SavedProfiles.h")


if __name__ == "__main__":
    main()

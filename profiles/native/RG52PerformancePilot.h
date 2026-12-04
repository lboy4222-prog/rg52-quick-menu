#pragma once

#include <cstdlib>
#include <string>
#ifdef __linux__
#include <cerrno>
#include <glob.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace RG52PerformancePilot
{
struct Options
{
	int filtering = -1; // -1 leaves the emulator setting unchanged
	int integerScale = -1;
};

struct Selection
{
	std::string gameIdentity;
	Options options;
};

inline Selection& pending()
{
	static Selection choice;
	return choice;
}

inline bool enabled()
{
	const char* value = std::getenv("RG52_PERFORMANCE_PILOT");
#ifdef __linux__
	if (!value || std::string(value) != "1")
		return false;
	// The firmware wrapper can supply its own extra controller configuration
	// on this boot family. Never append a competing argument in that branch.
	glob_t matches {};
	const int result = ::glob("/boot/rk3566*", 0, nullptr, &matches);
	::globfree(&matches);
	return result == GLOB_NOMATCH;
#else
	(void)value;
	return false;
#endif
}

inline const char* stockGbaTemplate()
{
	return "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/%EMULATOR% -L /home/ark/.config/%EMULATOR%/cores/%CORE%_libretro.so %ROM%; sudo perfnorm";
}

inline std::string retroarchAnchor(const std::string& command)
{
	const std::string begin = "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/";
	const std::string end = " %ROM%; sudo perfnorm";
	if (command.size() <= begin.size() + end.size() || command.compare(0, begin.size(), begin) ||
		command.compare(command.size() - end.size(), end.size(), end))
		return {};
	for (const std::string wrapper : {"%EMULATOR%", "retroarch", "retroarch32"})
	{
		const auto anchor = begin + wrapper + " -L ";
		if (command.compare(0, anchor.size(), anchor) == 0)
		{
			const auto args = command.substr(anchor.size(), command.size() - anchor.size() - end.size());
			if (args.compare(0, 18, "/home/ark/.config/") == 0
				&& args.find("/cores/") != std::string::npos && args.find("_libretro.so") != std::string::npos
				&& args.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_%/.- ") == std::string::npos
				&& args.find("--appendconfig") == std::string::npos)
				return "/usr/local/bin/" + wrapper + " -L ";
		}
	}
	return {};
}

inline bool supported(const std::string&, const std::string& emulator,
	const std::string&, const std::string& command)
{
	return (emulator == "retroarch" || emulator == "retroarch32") && !retroarchAnchor(command).empty();
}

inline std::string fragment(const Options& values)
{
	std::string out;
	if (values.filtering == 0 || values.filtering == 1)
		out += values.filtering == 1 ? "video_smooth = \"true\"\n" : "video_smooth = \"false\"\n";
	if (values.integerScale == 0 || values.integerScale == 1)
		out += values.integerScale == 1 ? "video_scale_integer = \"true\"\n" : "video_scale_integer = \"false\"\n";
	return out;
}

inline bool inject(std::string& command, const std::string& path, bool trace = false)
{
	const std::string prefix = "/run/rg52-session/perf-";
	const std::string anchor = retroarchAnchor(command);
	if (anchor.empty() || path.compare(0, prefix.size(), prefix) != 0
		|| path.size() != prefix.size() + 6 || path.find_first_not_of(
			"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789", prefix.size()) != std::string::npos)
		return false;
	const auto position = command.find(anchor);
	if (position == std::string::npos)
		return false;
	command.replace(position, anchor.size(), anchor.substr(0, anchor.size() - 3)
		+ (trace ? "--verbose " : "") + "--appendconfig " + path + " -L ");
	return true;
}

class Scratch
{
public:
	Scratch() = default;
	Scratch(const Scratch&) = delete;
	Scratch& operator=(const Scratch&) = delete;
	~Scratch()
	{
#ifdef __linux__
		if (!mPath.empty())
			::unlink(mPath.c_str());
#endif
	}

	bool apply(std::string& command, const Options& options, bool stdinQuit = false)
	{
#ifdef __linux__
		const auto contents = fragment(options) + (stdinQuit ? "stdin_cmd_enable = \"true\"\n" : "");
		if (contents.empty())
			return true;
		struct stat info {};
		if (::lstat("/run/rg52-session", &info) || !S_ISDIR(info.st_mode)
			|| info.st_uid != ::geteuid() || (info.st_mode & 0077))
			return false;
		char path[] = "/run/rg52-session/perf-XXXXXX";
		const int fd = ::mkstemp(path);
		if (fd < 0)
			return false;
		mPath = path;
		std::size_t offset = 0;
		while (offset < contents.size())
		{
			const auto bytes = ::write(fd, contents.data() + offset, contents.size() - offset);
			if (bytes < 0 && errno == EINTR)
				continue;
			if (bytes <= 0)
				break;
			offset += static_cast<std::size_t>(bytes);
		}
		const int closeResult = ::close(fd);
		// Opt-in, one-launch diagnostic. RetroArch itself reports config loading
		// and any later override; a frontend success message alone cannot.
		const char* trace = std::getenv("RG52_PERFORMANCE_PILOT_TRACE");
		return closeResult == 0 && offset == contents.size()
			&& inject(command, mPath, trace && std::string(trace) == "1");
#else
		(void)command;
		(void)options;
		(void)stdinQuit;
		return false;
#endif
	}
private:
	std::string mPath;
};
}

#pragma once

#include "RG52PerformancePilot.h"
#include <rapidjson/document.h>
#include <cerrno>
#include <fcntl.h>
#include <fstream>
#include <spawn.h>
#include <vector>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;

namespace RG52SavedProfiles
{
struct Form
{
	RG52PerformancePilot::Options saved;
	RG52PerformancePilot::Options effective;
	int pspScale = -1;
	int pspFilter = -1;
	std::string governor;
};

inline bool enabled()
{
	const char* value = std::getenv("RG52_SAVED_PROFILES");
	return value && std::string(value) == "1";
}

inline const char* helper()
{
	return "/usr/lib/rg52-quick-menu/profile_store.py";
}

inline bool validHelper(const char* path)
{
	struct stat st {}, directory {};
	return ::lstat("/usr/lib/rg52-quick-menu", &directory) == 0
		&& S_ISDIR(directory.st_mode) && directory.st_uid == 0 && !(directory.st_mode & 0022)
		&& ::lstat(path, &st) == 0 && S_ISREG(st.st_mode)
		&& st.st_uid == 0 && !(st.st_mode & 0022);
}

inline bool quitBridgeEnabled(bool psp)
{
	const char* flag = std::getenv("RG52_SIDEBAR_NATIVE_QUIT");
	return flag && std::string(flag) == "1" && validHelper("/usr/lib/rg52-quick-menu/launch_quit.py")
		&& (!psp || validHelper("/usr/lib/rg52-quick-menu/quit_event.so"));
}

inline bool supportsPsp(const std::string& system, const std::string& emulator,
	const std::string& command, const std::string& rom)
{
	const char* root = std::getenv("RG52_PSP_TRIAL_ROOT");
	const char* title = std::getenv("RG52_PSP_TRIAL_ROM");
	return enabled() && root && *root == '/' && title && rom == title
		&& system == "ppsspp" && emulator == "standalone"
		&& command == "sudo perfmax %GOVERNOR% %ROM%; nice -n -19 /usr/local/bin/ppsspp.sh %EMULATOR% %ROM%; sudo perfnorm";
}

inline bool invoke(const char* command, const std::string& game,
	const std::string* changes, std::string& output, bool psp = false, const char* route = nullptr)
{
	const bool stage = std::string(command) == "stage-psp";
	const char* program = stage ? "/usr/lib/rg52-quick-menu/ppsspp_saved_trial.py" : helper();
	if (!validHelper(program))
		return false;

	// Explicit argv; a title never goes through a command shell.
	std::vector<char*> argv;
	const auto add = [&argv](const char* arg) { argv.push_back(const_cast<char*>(arg)); };
	for (const char* arg : {"/usr/bin/timeout", "--kill-after=1", "2", "/usr/bin/python3",
		"-I", "-B", program})
		add(arg);
	const char* trialStore = std::getenv("RG52_SAVED_PROFILE_STORE");
	if (trialStore)
	{
		if (*trialStore != '/')
			return false;
		add("--store");
		add(trialStore);
	}
	std::string system;
	if (stage)
	{
		const char* root = std::getenv("RG52_PSP_TRIAL_ROOT");
		if (!trialStore || !root)
			return false;
		add(root);
		add(game.c_str()); // actual ROM argument for guarded trial helper
	}
	else
	{
		const auto split = game.find(':');
		if (split == std::string::npos || split == 0)
			return false;
		system = game.substr(0, split);
		for (const char* arg : {command, route ? route : (psp ? "ppsspp-modern" : "retroarch64"),
			system.c_str(), game.c_str()})
			add(arg);
	}
	if (changes)
		add(changes->c_str());
	argv.push_back(nullptr);

	int fds[2];
	if (::pipe2(fds, O_CLOEXEC) != 0)
		return false;
	posix_spawn_file_actions_t actions;
	const int init = ::posix_spawn_file_actions_init(&actions);
	if (init != 0 || ::posix_spawn_file_actions_adddup2(&actions, fds[1], STDOUT_FILENO) != 0)
	{
		if (init == 0)
			::posix_spawn_file_actions_destroy(&actions);
		::close(fds[0]);
		::close(fds[1]);
		return false;
	}
	pid_t pid = 0;
	const int spawned = ::posix_spawn(&pid, argv[0], &actions, nullptr, argv.data(), environ);
	::posix_spawn_file_actions_destroy(&actions);
	::close(fds[1]);
	output.clear();
	bool valid = spawned == 0;
	if (valid)
	{
		char buffer[512];
		for (;;)
		{
			const auto n = ::read(fds[0], buffer, sizeof(buffer));
			if (n < 0 && errno == EINTR)
				continue;
			if (n < 0 || output.size() + static_cast<std::size_t>(n) > 8192)
			{
				valid = false;
				break;
			}
			if (n == 0)
				break;
			output.append(buffer, static_cast<std::size_t>(n));
		}
	}
	::close(fds[0]);
	if (spawned != 0)
		return false;
	int status = 0;
	pid_t reaped;
	do { reaped = ::waitpid(pid, &status, 0); } while (reaped < 0 && errno == EINTR);
	return valid && reaped == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

inline bool readOption(const rapidjson::Value& object, const char* key,
	bool resolved, int& out)
{
	const auto item = object.FindMember(key);
	out = -1;
	if (item == object.MemberEnd())
		return true;
	const rapidjson::Value* value = &item->value;
	if (resolved)
	{
		if (!value->IsObject() || !value->HasMember("value")
			|| !value->HasMember("applies") || !(*value)["applies"].IsString()
			|| std::string((*value)["applies"].GetString()) != "next_launch")
			return false;
		value = &(*value)["value"];
	}
	if (!value->IsBool())
		return false;
	out = value->GetBool() ? 1 : 0;
	return true;
}

inline bool decode(const std::string& json, Form& form)
{
	rapidjson::Document doc;
	doc.Parse(json.c_str());
	if (doc.HasParseError() || !doc.IsObject() || !doc.HasMember("saved")
		|| !doc["saved"].IsObject() || !doc.HasMember("next_launch")
		|| !doc["next_launch"].IsObject())
		return false;
	const auto& next = doc["next_launch"];
	if (!next.HasMember("values") || !next["values"].IsObject())
		return false;
	const auto& resolved = next["values"];
	Form decoded;
	if (!readOption(doc["saved"], "video.filtering", false, decoded.saved.filtering)
		|| !readOption(doc["saved"], "video.integer_scale", false, decoded.saved.integerScale)
		|| !readOption(resolved, "video.filtering", true, decoded.effective.filtering)
		|| !readOption(resolved, "video.integer_scale", true, decoded.effective.integerScale))
		return false;
	const auto item = doc["saved"].FindMember("psp.internal_scale");
	if (item != doc["saved"].MemberEnd())
	{
		if (!item->value.IsInt() || (item->value.GetInt() != 1 && item->value.GetInt() != 2))
			return false;
		decoded.pspScale = item->value.GetInt();
	}
	const auto filter = doc["saved"].FindMember("psp.texture_filtering");
	if (filter != doc["saved"].MemberEnd())
	{
		if (!filter->value.IsInt() || filter->value.GetInt() < 1 || filter->value.GetInt() > 4)
			return false;
		decoded.pspFilter = filter->value.GetInt();
	}
	const auto governor = doc["saved"].FindMember("launch.governor");
	if (governor != doc["saved"].MemberEnd())
	{
		if (!governor->value.IsString())
			return false;
		decoded.governor = governor->value.GetString();
		if (decoded.governor != "ondemand" && decoded.governor != "performance")
			return false;
	}
	form = decoded;
	return true;
}

inline bool load(const std::string& game, Form& form, bool psp = false)
{
	std::string result;
	return invoke("read-game", game, nullptr, result, psp) && decode(result, form);
}

inline bool apply(const std::string& game, const RG52PerformancePilot::Options& options)
{
	const auto token = [](int value) { return value == 0 ? "false" : value == 1 ? "true" : "null"; };
	const std::string input = std::string("{\"video.filtering\":") + token(options.filtering)
		+ ",\"video.integer_scale\":" + token(options.integerScale) + "}";
	std::string result;
	Form saved;
	return invoke("apply-game", game, &input, result) && decode(result, saved)
		&& saved.saved.filtering == options.filtering
		&& saved.saved.integerScale == options.integerScale;
}
inline bool applyPsp(const std::string& game, int scale, int filter = -2)
{
	if (filter < -2 || filter == 0 || filter > 4)
		return false;
	std::string input = std::string("{\"psp.internal_scale\":")
		+ (scale == 1 ? "1" : scale == 2 ? "2" : "null");
	if (filter != -2)
		input += ",\"psp.texture_filtering\":" + (filter == -1 ? std::string("null") : std::to_string(filter));
	input += "}";
	std::string result;
	Form saved;
	return invoke("apply-game", game, &input, result, true) && decode(result, saved)
		&& saved.pspScale == scale && (filter == -2 || saved.pspFilter == filter);
}

inline bool supportsLaunch(const std::string& command)
{
	const std::string begin = "sudo perfmax %GOVERNOR% %ROM%; ";
	const std::string end = "; sudo perfnorm";
	return command == "love.sh %ROM%" ||
		(command.size() > begin.size() + end.size()
		 && command.compare(0, begin.size(), begin) == 0
		 && command.compare(command.size() - end.size(), end.size(), end) == 0);
}

inline bool supportedGovernor(const std::string& value)
{
	if (value != "ondemand" && value != "performance")
		return false;
	std::ifstream modes("/sys/devices/system/cpu/cpufreq/policy0/scaling_available_governors");
	std::string mode;
	while (modes >> mode)
		if (mode == value)
			return true;
	return false;
}

inline bool loadRoute(const std::string& game, Form& form, const char* route)
{
	std::string result;
	return invoke("read-game", game, nullptr, result, false, route) && decode(result, form);
}

inline bool applyRoute(const std::string& game, const char* route, const std::string& changes)
{
	std::string result;
	Form saved;
	return invoke("apply-game", game, &changes, result, false, route) && decode(result, saved);
}

inline bool stagePsp(const std::string& rom)
{
	std::string result;
	return invoke("stage-psp", rom, nullptr, result, true);
}
}

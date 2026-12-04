"""Performance page lifecycle. Produces UI/launcher intents, never mutates a running game."""
from dataclasses import dataclass
from enum import Enum, auto

from profile_store import ProfileError, Store, _validate_values, scope_key


class Step(Enum):
    EDITING = auto()
    CONFIRM_RESTART = auto()
    WAITING_FOR_EXIT = auto()
    FINISHED = auto()


@dataclass(frozen=True)
class GameTarget:
    backend: str
    system: str
    game_id: str

    def __post_init__(self):
        scope_key("game", self.backend, self.system, self.game_id)


@dataclass(frozen=True)
class LaunchRequest:
    target: GameTarget
    # Freeze resolved values and their provenance at the explicit Apply action.
    settings: tuple[tuple[str, bool | int, str], ...]
    warning: str | None = None

    def preview(self):
        return {"mode": "preview_only", "values": {
            key: {"value": value, "source": source, "applies": "next_launch"}
            for key, value, source in self.settings}, "warning": self.warning}


@dataclass(frozen=True)
class RestartConfirmation:
    target: GameTarget
    active_session_id: str
    message: str = "Restart this game to apply performance settings?"


@dataclass(frozen=True)
class RequestCleanExit:
    """Request the existing native exit path; no forced fallback."""
    target: GameTarget
    active_session_id: str


class PerformancePage:
    route = "performance"

    def __init__(self, store: Store, target: GameTarget, *, active_session_id=None):
        if active_session_id is not None and (not isinstance(active_session_id, str) or not active_session_id):
            raise ProfileError("invalid active session identity")
        self.store = store
        self.target = target
        self.active_session_id = active_session_id
        self.step = Step.EDITING
        self._staged = {}
        self._launch = None

    def _require(self, stage):
        if self.step is not stage:
            raise ProfileError(f"Performance action unavailable while {self.step.name.lower()}")

    def stage(self, name, value):
        self._require(Step.EDITING)
        _validate_values({name: value}, self.target.backend)
        self._staged[name] = value

    def unstage(self, name):
        """Remove an unsaved page edit; the underlying saved profile still applies."""
        self._require(Step.EDITING)
        self._staged.pop(name, None)

    def preview(self):
        return self.store.read().preview(self.target.backend, self.target.system, self.target.game_id,
                                         session=self._staged)

    def apply(self):
        self._require(Step.EDITING)
        preview = self.preview()
        values = preview["values"]
        self._launch = LaunchRequest(self.target, tuple(
            (key, item["value"], item["source"]) for key, item in sorted(values.items())), preview["warning"])
        if self.active_session_id is None:
            self.step = Step.FINISHED
            return self._take_launch()
        self.step = Step.CONFIRM_RESTART
        return RestartConfirmation(self.target, self.active_session_id)

    def _take_launch(self):
        intent = self._launch
        self._launch = None
        return intent

    def cancel_restart(self):
        self._require(Step.CONFIRM_RESTART)
        self._launch = None
        self.step = Step.EDITING  # preserve reversible page edits; nothing applied or saved

    def confirm_restart(self, *, observed_target, observed_session_id, clean_exit_available):
        self._require(Step.CONFIRM_RESTART)
        if (observed_target != self.target or observed_session_id != self.active_session_id
                or clean_exit_available is not True):
            self.cancel_restart()
            raise ProfileError("original game session or clean exit is no longer available")
        self.step = Step.WAITING_FOR_EXIT
        return RequestCleanExit(self.target, self.active_session_id)

    def clean_exit_finished(self, *, exited_session_id, exit_code, frontend_ready, game_active):
        self._require(Step.WAITING_FOR_EXIT)
        if exited_session_id != self.active_session_id:
            return None  # Ignore unrelated completion, even if the frontend now looks idle.
        if type(exit_code) is not int or exit_code != 0 or game_active is not False:
            self.step = Step.FINISHED
            self._launch = None
            return None
        if frontend_ready is not True:
            return None  # Wrapper cleanup/frontend restoration has not finished yet.
        self.step = Step.FINISHED
        return self._take_launch()

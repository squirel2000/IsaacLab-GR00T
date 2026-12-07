"""Typed failures from skills and robot API calls."""


class SkillError(RuntimeError):
    kind = "SkillError"
    legacy_kind = "RuntimeError"

    def __init__(self, *args, result=None, alternative=None, failure=None):
        super().__init__(*args)
        self.result = result
        self.alternative = alternative
        self.failure = failure


class NotExecuted(SkillError):
    """Refused before executing the guarded motion."""

    kind = "NotExecuted"


class Blocked(SkillError):
    """Motion ran and ended short."""

    kind = "Blocked"


class Dropped(SkillError):
    """The hand lost a held object."""

    kind = "Dropped"


class PerceptionFailed(SkillError):
    """A required estimate could not be made."""

    kind = "PerceptionFailed"


class BudgetExceeded(SkillError):
    """The call exhausted its allowed budget."""

    kind = "BudgetExceeded"

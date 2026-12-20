import json
import os
from dataclasses import dataclass, asdict, replace, fields

CONFIG_FILE = "schedule_config.json"

# How to choose between units that are ready at the same moment.
# Every rule ends with the unit ID, so the result is always the same.
TIE_BREAKS = ("id", "label", "longest_first", "shortest_first", "critical_path")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class Config:
    max_parallel: int | None = None  # None = no limit
    tie_break: str = "id"
    timeline_width: int = 60
    output_file: str = "plan.json"
    csv_file: str = "plan.csv"
    history_file: str = "history.json"
    history_limit: int = 50
    plans_file: str = "plans.json"
    bundle_file: str = "bundle.json"

    def __post_init__(self):
        if self.max_parallel is not None and (
            not _is_int(self.max_parallel) or self.max_parallel < 1
        ):
            raise ValueError("max_parallel must be a whole number >= 1 (or none)")
        if self.tie_break not in TIE_BREAKS:
            raise ValueError(
                f"tie_break must be one of: {', '.join(TIE_BREAKS)}"
            )
        if not _is_int(self.timeline_width) or self.timeline_width < 10:
            raise ValueError("timeline_width must be a whole number >= 10")
        if not _is_int(self.history_limit) or self.history_limit < 1:
            raise ValueError("history_limit must be a whole number >= 1")
        for name in ("output_file", "csv_file", "history_file", "plans_file", "bundle_file"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty text")


def parse_value(key, text):
    """Turn text typed by a person into the right type for a setting."""
    names = [f.name for f in fields(Config)]
    if key not in names:
        raise ValueError(f"Unknown setting '{key}'. Settings: {', '.join(names)}")

    text = str(text).strip()
    if key == "max_parallel":
        if text.lower() in ("none", "unlimited"):
            return None
        return _to_int(key, text)
    if key in ("timeline_width", "history_limit"):
        return _to_int(key, text)
    return text


def _to_int(key, text):
    try:
        return int(text)
    except ValueError:
        raise ValueError(f"{key} must be a whole number")


def update_config(config, key, text):
    """Return a new Config with one setting changed (validated)."""
    return replace(config, **{key: parse_value(key, text)})


def load_config(filename=CONFIG_FILE):
    if not os.path.exists(filename):
        return Config()

    try:
        with open(filename, "r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise TypeError
        known = {f.name for f in fields(Config)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"Unknown setting(s) in {filename}: {', '.join(unknown)}")
        return Config(**data)
    except (json.JSONDecodeError, TypeError):
        raise ValueError(f"File {filename} is corrupted or has a wrong format")


def save_config(config, filename=CONFIG_FILE):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(asdict(config), file, indent=2)


def describe(config):
    lines = []
    for key, value in asdict(config).items():
        shown = "none (unlimited)" if value is None else value
        lines.append(f"  {key} = {shown}")
    return "\n".join(lines)

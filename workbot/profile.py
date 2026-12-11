"""The user's requirements list, loaded from a TOML profile."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import t


class ProfileError(RuntimeError):
    """Raised when the requirements profile is invalid."""


@dataclass(frozen=True)
class Rates:
    hourly_min_usd: float = 20.0
    fixed_min_usd: float = 100.0


@dataclass(frozen=True)
class Profile:
    rates: Rates = field(default_factory=Rates)
    core_skills: tuple[str, ...] = ()
    strong_skills: tuple[str, ...] = ()
    avoid_skills: tuple[str, ...] = ()
    dealbreakers: tuple[str, ...] = ()
    headline: str = ""
    summary: str = ""

    def prompt_summary(self) -> str:
        lines = [
            f"Headline: {self.headline or 'n/a'}",
        ]
        if self.summary:
            lines.append(f"Resumo do freelancer: {self.summary}")
        lines.extend(
            [
                f"Piso hourly: US$ {self.rates.hourly_min_usd:.0f}/h",
                f"Piso fixo: US$ {self.rates.fixed_min_usd:.0f}",
                "Skills core: " + ", ".join(self.core_skills),
                "Skills fortes: " + ", ".join(self.strong_skills),
                "Evitar: " + ", ".join(self.avoid_skills),
                "Dealbreakers: " + "; ".join(self.dealbreakers),
            ]
        )
        return "\n".join(lines)


def _as_str_tuple(value: object, field_name: str, errors: list[str]) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(t("profile.list", field=field_name))
        return ()
    return tuple(item.strip() for item in value if item.strip())


def load_profile(path: str | Path) -> Profile:
    profile_path = Path(path)
    if not profile_path.exists():
        raise ProfileError(t("profile.not_found", path=profile_path))

    with profile_path.open("rb") as handle:
        raw = tomllib.load(handle)

    errors: list[str] = []
    rates_raw = raw.get("rates", {}) or {}
    skills_raw = raw.get("skills", {}) or {}
    dealbreakers_raw = raw.get("dealbreakers", {}) or {}

    hourly = float(rates_raw.get("hourly_min_usd", 20.0))
    fixed = float(rates_raw.get("fixed_min_usd", 100.0))
    if hourly < 0:
        errors.append(t("profile.rate_negative", field="rates.hourly_min_usd"))
    if fixed < 0:
        errors.append(t("profile.rate_negative", field="rates.fixed_min_usd"))

    core = _as_str_tuple(skills_raw.get("core"), "skills.core", errors)
    strong = _as_str_tuple(skills_raw.get("strong"), "skills.strong", errors)
    avoid = _as_str_tuple(skills_raw.get("avoid"), "skills.avoid", errors)
    dealbreakers = _as_str_tuple(dealbreakers_raw.get("phrases"), "dealbreakers.phrases", errors)

    identity_raw = raw.get("identity", {}) or {}
    headline = str(identity_raw.get("headline", ""))
    summary = str(identity_raw.get("summary", "")).strip()

    if not core:
        errors.append(t("profile.core"))

    if errors:
        raise ProfileError(t("profile.invalid") + "\n- " + "\n- ".join(errors))

    return Profile(
        rates=Rates(hourly_min_usd=hourly, fixed_min_usd=fixed),
        core_skills=core,
        strong_skills=strong,
        avoid_skills=avoid,
        dealbreakers=dealbreakers,
        headline=headline,
        summary=summary,
    )

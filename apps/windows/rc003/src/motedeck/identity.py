"""RC003 device discovery matching with a strict fail-closed policy.

This module never persists or accepts a manual Bluetooth address. It filters
platform candidates by supported profile and rejects ambiguity. Production
callers additionally restrict candidates to the user's explicit selection;
remote_selection owns that selection's ContainerId digest and persistence.
No caller may silently fall back to another physical remote or a remembered
MAC address (see XRBM-014 for the original privacy boundary).

Pure Python, no platform dependency: candidates are opaque to this module
beyond the name/hardware-match facts needed to decide.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from . import device_profile


class RC003IdentityError(Exception):
    """Base class for identity-resolution failures. All are fail-closed."""


class NoCandidateFoundError(RC003IdentityError):
    """No paired/advertising device matched the RC003 identity at all."""


class AmbiguousCandidateError(RC003IdentityError):
    """More than one equally-qualified candidate was found; refusing to guess."""

    def __init__(self, count: int):
        super().__init__(
            f"{count} RC003 candidates found; keep only one paired device and retry"
        )
        self.count = count


@dataclass(frozen=True)
class RC003Candidate:
    """A transport-discovered candidate device.

    ``handle`` is an opaque, transport-specific reference (e.g. a WinRT
    device-information object) used only to open the connection; this module
    never inspects or persists it.

    ``profile``/``device_keys`` are optional transport facts. They let a
    caller that already knows the user's saved device resolve Chromecast and
    adapters whose AEP/PnP ContainerIds diverged, without ever falling back
    to a name-only guess.
    """

    name: str
    hardware_match: bool
    handle: Any = None
    device_key: str = ""
    profile: str = ""
    device_keys: frozenset[str] = frozenset()


def normalize_name(name: str) -> str:
    return name.strip().lower()


def matches_rc003_name(name: str) -> bool:
    return normalize_name(name) in device_profile.BLUETOOTH_NAMES


def matches_rc001_name(name: str) -> bool:
    return normalize_name(name) in device_profile.RC001_BLUETOOTH_NAMES


def matches_chromecast_name(name: str) -> bool:
    return normalize_name(name) in device_profile.CHROMECAST_BLUETOOTH_NAMES


# Local string mirror of remote_selection's profile constants. identity.py is
# deliberately free of that module's Windows/config dependencies.
RC003_PROFILE = "xiaomi-rc003"
RC001_PROFILE = "xiaomi-rc001"
CHROMECAST_PROFILE = "chromecast-remote"
SUPPORTED_PROFILES = frozenset({RC003_PROFILE, RC001_PROFILE, CHROMECAST_PROFILE})


def profile_for_name(name: str) -> str:
    """Exact-name profile lookup; ambiguous shared names stay unconfirmed."""
    normalized = normalize_name(name)
    if not normalized:
        return ""
    if normalized in device_profile.CHROMECAST_BLUETOOTH_NAMES:
        return CHROMECAST_PROFILE
    in_rc003 = normalized in device_profile.BLUETOOTH_NAMES
    in_rc001 = normalized in device_profile.RC001_BLUETOOTH_NAMES
    if in_rc003 and not in_rc001:
        return RC003_PROFILE
    if in_rc001 and not in_rc003:
        return RC001_PROFILE
    return ""


def candidate_profile(candidate: RC003Candidate) -> str:
    if candidate.profile in SUPPORTED_PROFILES:
        return candidate.profile
    return profile_for_name(candidate.name)


def qualifying_candidates(
    candidates: Sequence[RC003Candidate],
) -> list[RC003Candidate]:
    """Return candidates that satisfy the public RC003 identity contract."""

    return [
        candidate
        for candidate in candidates
        if candidate.hardware_match or matches_rc003_name(candidate.name)
    ]


def select_single_candidate(candidates: Sequence[RC003Candidate]) -> RC003Candidate:
    """Return the sole qualifying candidate, or fail closed.

    A candidate qualifies if its advertised name matches one of the exact
    RC003 names, or the transport already confirmed a hardware VID/PID match.
    Zero qualifying candidates -> NoCandidateFoundError. Two or more -> always
    AmbiguousCandidateError, even if their names differ - the caller must not
    pick a "most likely" one.
    """

    qualifying = qualifying_candidates(candidates)

    if not qualifying:
        raise NoCandidateFoundError("no paired RC003 candidate was discovered")
    if len(qualifying) > 1:
        raise AmbiguousCandidateError(len(qualifying))
    return qualifying[0]


def select_supported_candidate(
    candidates: Sequence[RC003Candidate],
) -> RC003Candidate:
    """Return the sole candidate with any supported remote profile.

    The legacy ``select_single_candidate`` deliberately stays RC003-only for
    the old ATVV diagnostic contract. This helper is for checks that must
    recognise every profile MoteDeck can actually pair with, including the
    Chromecast voice remote. Only exact advertised names are considered: a
    shared name such as "MI RC" proves a supported Xiaomi remote is present,
    but does not by itself decide between RC001 and RC003.
    """
    qualifying = [
        candidate for candidate in candidates
        if candidate.hardware_match
        or candidate.profile in SUPPORTED_PROFILES
        or matches_rc003_name(candidate.name)
        or matches_rc001_name(candidate.name)
        or matches_chromecast_name(candidate.name)
    ]
    if not qualifying:
        raise NoCandidateFoundError("no paired supported remote candidate")
    if len(qualifying) > 1:
        raise AmbiguousCandidateError(len(qualifying))
    return qualifying[0]

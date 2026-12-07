#!/usr/bin/env python
# -*- coding: utf-8 -*-

########################################################################
# sizu_writer/providers/__init__.py: Choice of the generation transport
#
#  Description:
#  This package holds everything that knows how a generation endpoint is
#  spoken to: the SDK, the authentication, the base URL, the shape of a
#  request and the exceptions the client raises. Nothing above it does.
#  generator.py hands over a message list and receives a
#  CompletionResult, so adding a second wire protocol later leaves the
#  validation of a body and its titles untouched.
#
#  The backend is chosen by name, from GENERATION_BACKEND, and only from
#  there. A value this version does not know is refused before a request
#  is made rather than read as the default one, because a system that
#  guesses which endpoint was meant will eventually guess wrong and send
#  a memo somewhere nobody chose.
#
#  Adding a backend is three steps: write a module in this package
#  exposing a class with complete(), register it in BACKENDS below, and
#  name the value in GENERATION_BACKENDS of config.py. Nothing else in
#  the repository has to change. See
#  doc/DETAILED_DESIGN_GENERATION_API.md.
#
#  Author: id774 (More info: https://id774.net)
#  Source Code: https://github.com/id774/sizu-writer
#  License: The GPL version 3, or LGPL version 3 (Dual License).
#  Contact: idnanashi@gmail.com
#
#  Requirements:
#  - Python Version: 3.9 or later
#  - Standard library only. A provider module brings its own client
#
#  Version History:
#  v1.2 2026-11-24
#       Classify upstream log metadata without exposing sensitive strings.
#  v1.1 2026-09-21
#       Carry provider-selection diagnostics through InternalError without logging twice.
#  v1.0 2026-08-05
#       Initial release.
#
########################################################################

import logging
import math
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol, Union

from config import Config
from sizu_writer.errors import InternalError

logger = logging.getLogger(__name__)


@dataclass
class CompletionResult:
    """
    One answer, normalized away from the client that produced it.

    A successful result from the shipped provider carries usable content
    and a usable finish reason. A compatible endpoint may report no usage
    and no request id, and a draft is still usable without them, so a
    missing count is carried as None rather than treated as a failure.

    elapsed_seconds is measured on this side around the provider's SDK
    call rather than read from the answer. When SDK retries are enabled
    it may therefore include multiple request attempts and waits between
    them.
    """

    content: str
    model: str = ""
    finish_reason: str = ""
    request_id: str = ""
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    elapsed_seconds: Optional[float] = None


class GenerationProvider(Protocol):
    """
    The interface generator.py depends on.

    A provider turns a message list into a CompletionResult through one
    provider operation and raises the Upstream* errors of
    sizu_writer.errors for a failure the user may be told about. A
    provider may delegate configured retries to its client, so one
    complete() call is not promised to equal one HTTP request. It never
    inspects the JSON inside the answer: what a body and its titles have
    to look like is not a property of the wire protocol.
    """

    def complete(self, messages: List[Dict[str, str]],
                 config: Config) -> CompletionResult:
        ...


def _openai_compatible() -> Callable[[], GenerationProvider]:
    """ Import the OpenAI compatible provider on demand. """
    from sizu_writer.providers.openai_compatible import \
        OpenAICompatibleProvider
    return OpenAICompatibleProvider


# Backends this version can speak, by the name GENERATION_BACKEND takes.
# The values are loaders rather than classes, so that importing this
# package does not import an SDK a deployment may not need.
BACKENDS: Dict[str, Callable[[], Callable[[], GenerationProvider]]] = {
    "openai-compatible": _openai_compatible,
}


def build_provider(config: Config) -> GenerationProvider:
    """
    Return the provider named by GENERATION_BACKEND.

    Raises:
        InternalError: The backend is unknown. config.validate_
            generation_config() refuses that earlier and with a better
            message. Reaching here means the two lists disagree, which
            is a fault of this repository and not of the operator.
    """
    loader = BACKENDS.get(config.generation_backend)
    if loader is None:
        raise InternalError(
            "GENERATION_BACKEND '{0}' has no provider. Known providers: {1}".format(
                config.generation_backend, ", ".join(sorted(BACKENDS))))
    return loader()()


def _log_atom(value: object) -> str:
    """ Keep only a bounded, single-field ASCII metadata token. """
    if type(value) is not str:
        return "-"
    return value if re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}", value
    ) is not None else "-"


def _log_request_id_presence(value: object) -> str:
    """ Report whether an upstream request id is present without logging it. """
    return "present" if type(value) is str and value else "-"


def _log_count(value: object) -> Optional[int]:
    """ Keep a realistic nonnegative usage integer. Never coerce values. """
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


def _log_measure(value: object) -> Union[int, float, str]:
    """ Keep bounded nonnegative integers and finite nonnegative floats. """
    if type(value) is int:
        return value if 0 <= value <= 2**63 - 1 else "-"
    if type(value) is float and math.isfinite(value) and value >= 0:
        return value
    return "-"


def _log_http_status(value: object) -> Union[int, str]:
    """ Keep a numeric HTTP status only. """
    return value if type(value) is int and 100 <= value <= 599 else "-"


def log_response(config: Config, result: CompletionResult) -> None:
    """
    Record the shape of one answer, and none of its content.

    Use the configured model, a fixed finish reason class and the presence
    of an upstream request id. A syntactically valid upstream string can
    still contain private input or a credential.

    Keep usage counts and operation elapsed time for operational diagnosis.
    GENERATION_TIMEOUT bounds each SDK wait, not the whole operation.
    With retries enabled, elapsed may include several attempts and waits.
    """
    logger.info(
        "generation response: backend=%s endpoint_host=%s request_id=%s "
        "model=%s finish_reason=%s prompt_tokens=%s completion_tokens=%s "
        "total_tokens=%s elapsed=%s timeout=%s",
        _log_atom(config.generation_backend),
        _log_atom(config.endpoint_host),
        _log_request_id_presence(result.request_id),
        _log_atom(config.generation_model),
        ("stop" if type(result.finish_reason) is str
         and result.finish_reason == "stop" else "other"),
        _log_count(result.prompt_tokens),
        _log_count(result.completion_tokens),
        _log_count(result.total_tokens),
        _log_measure(result.elapsed_seconds),
        _log_measure(config.generation_timeout),
    )

#!/usr/bin/env python
# -*- coding: utf-8 -*-

########################################################################
# sizu_writer/generator.py: Generation core of sizu-writer
#
#  Description:
#  This module assembles the messages, runs one operation through the
#  configured provider, reads the JSON object out of the answer,
#  validates it and returns a Draft. It knows nothing about HTTP, the
#  SDK, the token or the base URL: that all lives in
#  sizu_writer/providers/, so a second wire protocol can be added later
#  without touching what a body and its titles have to look like.
#
#  The answer is requested as JSON so that the body and the titles
#  arrive as separate fields. Splitting prose by heuristic is what lets
#  an instruction leak into a post. For the same reason nothing here
#  digs a JSON object out of surrounding prose. Either the whole answer
#  is the object — or, under prompt-json, a single fenced block holding
#  it — or the answer is refused. An endpoint that explains itself first
#  is misconfigured, and reading past the explanation would hide that.
#
#  Author: id774 (More info: https://id774.net)
#  Source Code: https://github.com/id774/sizu-writer
#  License: The GPL version 3, or LGPL version 3 (Dual License).
#  Contact: idnanashi@gmail.com
#
#  Requirements:
#  - Python Version: 3.9 or later
#  - Standard library only. The provider brings the client
#
#  Version History:
#  v1.4 2026-09-21
#       Support per-request Direction, preserve title-only notices, and carry
#       sanitized response-validation diagnostics without library error logs.
#  v1.3 2026-09-11
#       Refuse non-standard JSON constants and bodies emptied by normalization,
#       and accept outer-fenced prompt-json responses with code-fenced bodies.
#  v1.2 2026-09-10
#       Require alternative_titles to be present in generation responses.
#  v1.1 2026-09-07
#       Refuse title regeneration without a settled body before a request.
#  v1.0 2026-08-05
#       Move the API call into sizu_writer/providers/, work from a CompletionResult instead
#       of an SDK response, and read the JSON according to GENERATION_RESPONSE_MODE.
#  v0.1 2026-08-04
#       Initial release.
#
########################################################################

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from sizu_writer import Draft
from sizu_writer.errors import EmptyBodyError, InvalidResponseError
from sizu_writer.formatter import normalize_body
from sizu_writer.prompts import build_body_messages, build_titles_messages
from sizu_writer.providers import CompletionResult, build_provider

logger = logging.getLogger(__name__)


def _complete(messages: List[Dict[str, str]],
              config: Config) -> CompletionResult:
    """ Run one operation through the configured provider. """
    return build_provider(config).complete(messages, config)


def _unwrap_fence(content: str) -> str:
    """
    Return the inside of an answer that is one outer fenced block, or
    the answer unchanged.

    Only the wrapper at the boundary of the whole answer is considered.
    Fence marker text inside the wrapped payload is left to JSON parsing,
    so body_markdown may contain Markdown fenced code blocks. Prose or a
    second top-level payload inside the wrapper still fails when the
    complete inner text is parsed as JSON.
    """
    text = content.strip()
    if not text.startswith("```") or not text.endswith("```"):
        return text

    lines = text.split("\n")
    if len(lines) < 3 or lines[-1].strip() != "```":
        return text
    # Anything but an info string on the opening line means the fence is
    # not the wrapper of the whole answer.
    if "`" in lines[0].strip()[3:]:
        return text

    return "\n".join(lines[1:-1]).strip()


def _reject_non_json_constant(_value: str) -> None:
    """ Refuse a numeric token that is not part of standard JSON. """
    raise ValueError("non-standard JSON constant")


def _payload(content: str, response_mode: str) -> Dict[str, Any]:
    """ Read the JSON object carried by the answer. """
    text = content.strip()
    if response_mode == "prompt-json":
        text = _unwrap_fence(text)

    try:
        payload = json.loads(
            text,
            parse_constant=_reject_non_json_constant,
        )
    except ValueError as error:
        raise InvalidResponseError(
            "The response could not be parsed as JSON: {0}".format(error))

    if not isinstance(payload, dict):
        raise InvalidResponseError(
            "The response contains valid JSON but is not a JSON object.")
    return payload


def _titles(payload: Dict[str, Any], config: Config) -> List[str]:
    """ Validate the titles and keep at most MAX_ALT_TITLES others. """
    primary = payload.get("primary_title")
    if not isinstance(primary, str) or not primary.strip():
        raise InvalidResponseError(
            "The response does not contain a usable primary_title value.")

    if "alternative_titles" not in payload:
        raise InvalidResponseError(
            "The response does not contain the alternative_titles field.")

    others = payload["alternative_titles"]
    if not isinstance(others, list):
        raise InvalidResponseError(
            "The alternative_titles field does not contain a list.")

    kept: List[str] = []
    for title in others:
        if not isinstance(title, str):
            raise InvalidResponseError(
                "The alternative_titles list contains a value that is not "
                "a string.")
        title = title.strip()
        if title and title != primary.strip() and title not in kept:
            kept.append(title)

    return [primary.strip()] + kept[:config.max_alt_titles]


def _now() -> str:
    """ Return the current time in ISO 8601. """
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def generate_draft(input_text: str, config: Config, direction: str = "") -> Draft:
    """ Generate a post body and its title candidates. """
    result = _complete(
        build_body_messages(input_text, config.prompt_dir, direction), config)
    payload = _payload(result.content, config.generation_response_mode)

    raw_body = payload.get("body_markdown")
    if not isinstance(raw_body, str) or not raw_body.strip():
        raise InvalidResponseError(
            "The response does not contain a usable body_markdown value.")

    body, notices = normalize_body(raw_body)
    if not body:
        raise InvalidResponseError(
            "The body_markdown value is empty after normalization.")

    titles = _titles(payload, config)

    return Draft(
        body=body,
        primary_title=titles[0],
        alternative_titles=titles[1:],
        model=result.model or config.generation_model,
        generated_at=_now(),
        notices=notices,
    )


def regenerate_titles(input_text: str, body: str, config: Config,
                      direction: str = "",
                      notices: Optional[List[str]] = None) -> Draft:
    """ Generate title candidates for a body that is already settled. """
    if not isinstance(body, str) or not body.strip():
        raise EmptyBodyError()

    messages = build_titles_messages(input_text, body, config.prompt_dir, direction)
    result = _complete(messages, config)
    titles = _titles(_payload(result.content, config.generation_response_mode),
                     config)

    return Draft(
        body=body,
        primary_title=titles[0],
        alternative_titles=titles[1:],
        model=result.model or config.generation_model,
        generated_at=_now(),
        notices=list(notices or []),
    )

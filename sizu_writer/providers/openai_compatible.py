#!/usr/bin/env python
# -*- coding: utf-8 -*-

########################################################################
# sizu_writer/providers/openai_compatible.py: Chat Completions provider
#
#  Description:
#  This module speaks the OpenAI compatible Chat Completions API through
#  the openai package. The package is the client. It is not the choice
#  of an endpoint. Which service answers is decided by
#  GENERATION_BASE_URL alone, and that value is always passed to the
#  SDK, so the default URL compiled into the client can never be reached
#  by leaving a setting empty. Sakura AI Engine, OpenAI and any other
#  service speaking this protocol are the same case here.
#
#  One complete() call invokes create() once in application code. There
#  is no retry loop of our own and no second call with different
#  parameters. Configured retries belong to the SDK, which may issue
#  additional HTTP attempts within that one create() invocation.
#
#  The answer is normalized into a CompletionResult and nothing else is
#  read from it. Metadata a compatible endpoint may omit — the usage
#  counts, the request id — is carried as it comes. The finish reason is
#  not: an answer with no usable text, no usable finish reason, or one
#  cut off by the output limit, is refused.
#
#  Author: id774 (More info: https://id774.net)
#  Source Code: https://github.com/id774/sizu-writer
#  License: The GPL version 3, or LGPL version 3 (Dual License).
#  Contact: idnanashi@gmail.com
#
#  Requirements:
#  - Python Version: 3.9 or later
#  - openai
#
#  Version History:
#  v1.3 2026-11-24
#       Protect failure diagnostics from sensitive upstream metadata,
#       refuse redirects and close each client.
#  v1.2 2026-09-21
#       Carry sanitized provider failure diagnostics to the entry point for one log.
#  v1.1 2026-09-09
#       Require a finish reason and keep raw upstream error text out of logs.
#  v1.0 2026-08-05
#       Initial release.
#
########################################################################

import logging
import time
from typing import Any, Dict, List, Optional

from config import Config
from sizu_writer.errors import (InternalError, InvalidResponseError,
                                UpstreamConnectionError, UpstreamStatusError,
                                UpstreamTimeoutError)
from sizu_writer.providers import (CompletionResult, _log_atom,
                                    _log_http_status, _log_measure,
                                    _log_request_id_presence, log_response)

logger = logging.getLogger(__name__)

# Finish reasons that mean the output hit its limit. A truncated body is
# not offered as a draft. An unknown reason remains in CompletionResult,
# but the log carries only a fixed class, not the upstream string.
TRUNCATED_REASONS = ("length", "max_tokens")


def _drop_redirect_retry_hint(response: Any) -> None:
    """ Keep an x-should-retry header from re-sending a 3xx response. """
    redirected = 300 <= response.status_code < 400
    if redirected and "x-should-retry" in response.headers:
        del response.headers["x-should-retry"]


class OpenAICompatibleProvider:
    """ Provider for an OpenAI compatible Chat Completions endpoint. """

    def complete(self, messages: List[Dict[str, str]],
                 config: Config) -> CompletionResult:
        """ Run one Chat Completions SDK operation and normalize its answer. """
        client = self._client(config)
        try:
            request = self._request(messages, config)

            # Start the clock immediately around the SDK call. The elapsed
            # value is the wait experienced by this provider operation. With
            # SDK retries enabled it includes later attempts and the waits
            # between them, while GENERATION_TIMEOUT remains the timeout
            # configured for each phase of an attempt.
            started = time.monotonic()
            response = self._create(client, request, config, started)
            result = self._result(response, config)
            result.elapsed_seconds = self._elapsed(started)
            log_response(config, result)
            return result
        finally:
            # The client is built for this operation alone, so its
            # connection pool is released on success and on every failure.
            client.close()

    def _client(self, config: Config) -> Any:
        """ Build the client described by the configuration. """
        try:
            from openai import DefaultHttpxClient, OpenAI
        except ImportError:
            raise InternalError("The openai package is missing.")

        # base_url is passed unconditionally. An empty value would let
        # the SDK fall back to its own endpoint, which is the one thing
        # this design refuses to allow. The config.py module has already
        # rejected that case, and this keeps the guarantee local as well.
        # Redirects are never followed, not even within the same host. The
        # request carries the memo and the token, and only the configured
        # URL may receive them. The response hook removes the retry hint
        # that would let the SDK send a redirected request again.
        return OpenAI(
            api_key=config.generation_api_token,
            base_url=config.generation_base_url,
            timeout=config.generation_timeout,
            max_retries=config.generation_max_retries,
            http_client=DefaultHttpxClient(
                follow_redirects=False,
                event_hooks={"response": [_drop_redirect_retry_hint]},
            ),
        )

    def _request(self, messages: List[Dict[str, str]],
                 config: Config) -> Dict[str, Any]:
        """ Assemble the keyword arguments of one create() call. """
        request: Dict[str, Any] = {
            "model": config.generation_model,
            "messages": messages,
            "max_tokens": config.max_output_tokens,
        }

        # Sent only when configured, so that a model refusing the
        # parameter still runs and the endpoint default stays in place.
        if config.generation_temperature is not None:
            request["temperature"] = config.generation_temperature

        # Only json-object asks the API for a structured answer.
        # prompt-json leaves the contract to the prompt, for a model or
        # an endpoint that rejects the parameter.
        if config.generation_response_mode == "json-object":
            request["response_format"] = {"type": "json_object"}

        return request

    def _create(self, client: Any, request: Dict[str, Any],
                config: Config, started: float) -> Any:
        """ Perform the SDK create() invocation and map its failures. """
        import openai

        try:
            return client.chat.completions.create(**request)
        except openai.APITimeoutError as error:
            raise UpstreamTimeoutError(
                self._failure_diagnostic(config, error, None, started))
        except openai.APIConnectionError as error:
            raise UpstreamConnectionError(
                self._failure_diagnostic(config, error, None, started))
        except openai.APIStatusError as error:
            raise UpstreamStatusError(
                self._failure_diagnostic(
                    config, error, getattr(error, "status_code", None), started))

    def _failure_diagnostic(self, config: Config, error: Exception,
                            status_code: Optional[int], started: float) -> str:
        """
        Describe a failed provider operation without its input or its token.

        The status is worth carrying even though the user is never told it
        apart: 401 is a token to replace, 403 a plan that does not cover the
        model, 429 a rate limit or an exhausted monthly allowance, and only
        the entry point's log can say which happened. The raw exception
        message and any upstream response body are never included. Only the
        exception's class name is.
        The upstream request id is represented by its presence only, never
        by the identifier itself.

        The elapsed seconds sit next to the configured timeout as operational
        context. GENERATION_TIMEOUT is a per-attempt setting, while elapsed
        covers the whole SDK call. With retries disabled their comparison can
        show how much margin one attempt had. With retries enabled elapsed may
        also contain earlier attempts and retry waits, so the pair alone does
        not identify the failing attempt or its cause.
        """
        return (
            "generation failure: backend={0} endpoint_host={1} model={2} "
            "error={3} status={4} request_id={5} elapsed={6} timeout={7}"
        ).format(
            _log_atom(config.generation_backend),
            _log_atom(config.endpoint_host),
            _log_atom(config.generation_model),
            _log_atom(type(error).__name__),
            _log_http_status(status_code),
            _log_request_id_presence(getattr(error, "request_id", None)),
            _log_measure(self._elapsed(started)),
            _log_measure(config.generation_timeout),
        )

    def _elapsed(self, started: float) -> float:
        """
        Return the seconds spent since the given monotonic mark.

        monotonic() rather than time(): a clock adjusted while a request
        is in flight would otherwise report a wait that never happened.
        """
        return round(time.monotonic() - started, 1)

    def _result(self, response: Any, config: Config) -> CompletionResult:
        """ Convert the response into the format used by generator.py. """
        choices = getattr(response, "choices", None)
        if not choices:
            raise InvalidResponseError(
                "The response does not contain any choices.")

        choice = choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        if not isinstance(finish_reason, str) or not finish_reason.strip():
            raise InvalidResponseError(
                "The response does not contain a usable finish reason.")

        if finish_reason in TRUNCATED_REASONS:
            raise InvalidResponseError(
                "The response was truncated (finish_reason={0}). Increase "
                "MAX_OUTPUT_TOKENS or shorten the input.".format(
                    finish_reason))

        content = getattr(getattr(choice, "message", None), "content", None)
        if not isinstance(content, str) or not content.strip():
            raise InvalidResponseError(
                "The response does not contain usable content.")

        usage = getattr(response, "usage", None)
        return CompletionResult(
            content=content,
            model=getattr(response, "model", None) or config.generation_model,
            finish_reason=finish_reason,
            request_id=getattr(response, "id", None) or "",
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
        )

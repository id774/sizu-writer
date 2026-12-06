#!/usr/bin/env python
# -*- coding: utf-8 -*-

########################################################################
# config.py: Central configuration for sizu-writer
#
#  Description:
#  This module collects every runtime setting of sizu-writer in a single
#  place. All settings are read from environment variables (optionally
#  loaded from a local .env file) so that the same code base runs
#  unchanged on a workstation and on a server behind Apache.
#
#  The settings are provider neutral. Using the openai package as a
#  client does not imply using the OpenAI service. A blank endpoint
#  setting does not select OpenAI by default. GENERATION_BASE_URL is
#  required and has no default. Failing to start is preferable to
#  contacting an unintended endpoint.
#
#  The module exposes the dataclass Config, load_config() which builds a
#  Config from os.environ, and validate_generation_config() which
#  rejects a configuration without valid settings for an API endpoint.
#  The split exists so that 'cli.py --version' and the test suite run without a
#  token, while every path that reaches the API passes the second stage.
#  Nothing here performs network access or touches the file system
#  beyond reading .env. The API token never reaches __repr__.
#
#  Author: id774 (More info: https://id774.net)
#  Source Code: https://github.com/id774/sizu-writer
#  License: The GPL version 3, or LGPL version 3 (Dual License).
#  Contact: idnanashi@gmail.com
#
#  Requirements:
#  - Python Version: 3.9 or later
#  - python-dotenv
#
#  Environment Variables:
#  - GENERATION_BACKEND
#      Wire protocol of the endpoint. Required. 'openai-compatible' is
#      the only value this version accepts. An unknown one is refused
#      rather than read as the default.
#  - GENERATION_API_TOKEN
#      API key or Bearer token of the endpoint. Required. Sakura AI
#      Engine issues it as '<UUID>:<secret>'.
#  - GENERATION_BASE_URL
#      Base URL of the endpoint, including the version path and without
#      the resource name. Required: an absolute https URL with a host,
#      no embedded whitespace, and a port from 1 to 65535 when given.
#  - GENERATION_MODEL
#      Model used for generation. Required. No default is shipped,
#      because the available models differ per endpoint.
#  - GENERATION_RESPONSE_MODE
#      Select how to request a structured response. 'json-object' sends
#      response_format, and 'prompt-json' requests it only in the prompt.
#      Defaults to prompt-json.
#  - GENERATION_TIMEOUT
#      Seconds allowed for each SDK request attempt. Defaults to 120.
#      SDK retries, when enabled, may add later attempts and waits
#      between them to one generation operation.
#  - GENERATION_MAX_RETRIES
#      Retries left to the SDK. Defaults to 0, so that one operation
#      makes one request on a plan that counts requests.
#  - GENERATION_TEMPERATURE
#      Sent only when set, so that models that reject this parameter can be used.
#  - MAX_OUTPUT_TOKENS
#      Upper bound of one response. Defaults to 6000.
#  - MAX_INPUT_CHARS
#      Upper bound of the memo field using browser textarea length:
#      UTF-16 code units after newline normalization. Defaults to 4000.
#  - MAX_POLICY_CHARS
#      Upper bound of the optional Web Direction field, using the same
#      browser textarea length as MAX_INPUT_CHARS. Defaults to 2000.
#  - MAX_ALT_TITLES
#      Number of alternative titles kept. Defaults to 4.
#  - PROMPT_DIR
#      Directory holding the prompt files. Defaults to 'prompts'.
#  - LOG_LEVEL
#      Level of the application log. Defaults to INFO. Accepted values,
#      matched case-insensitively: CRITICAL, FATAL, ERROR, WARNING, WARN,
#      INFO, DEBUG, NOTSET. An unset, empty or whitespace-only value
#      falls back to INFO. Any other value is refused rather than read
#      as INFO.
#  - PORT
#      Port used by the development server and the Procfile gunicorn
#      bind. Defaults to 8090. Bundled deployment examples use explicit
#      matching port values.
#  - REQUIRE_SAME_ORIGIN
#      Whether Web POST /generate must carry an Origin whose authority
#      matches the request Host. Defaults to true. Accepted booleans are
#      1/0, true/false, yes/no and on/off, case-insensitively.
#
#  Version History:
#  v1.4 2026-09-21
#       Add MAX_POLICY_CHARS and default-on REQUIRE_SAME_ORIGIN with strict
#       boolean parsing for Web generation protection.
#  v1.3 2026-09-10
#       Refuse malformed generation base URLs before they reach the client.
#  v1.2 2026-09-06
#       Refuse an unsupported LOG_LEVEL instead of falling back to INFO.
#  v1.1 2026-08-19
#       Refuse non-finite numeric settings before they reach the client
#       or an integer conversion.
#  v1.0 2026-08-05
#       Replace OPENAI_* with provider-neutral GENERATION_* settings, require
#       the backend/token/base URL/model, and default the timeout to 120s.
#  v0.1 2026-08-04
#       Initial release.
#
########################################################################

import math
import os
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# This version supports the following wire protocols. To add a backend,
# write a provider module and name it here and in sizu_writer/providers.
# See doc/DETAILED_DESIGN_GENERATION_API.md.
GENERATION_BACKENDS = ("openai-compatible",)

# These modes determine how to request a structured response. There is no
# 'auto' mode because trying one mode and retrying with the other would
# turn one operation into two requests.
RESPONSE_MODES = ("json-object", "prompt-json")

# Accepted values of LOG_LEVEL, matched case-insensitively. An unknown
# value is rejected instead of being treated as INFO, so a typo in the
# setting is reported instead of silently changing the log output.
LOG_LEVELS = ("CRITICAL", "FATAL", "ERROR", "WARNING", "WARN", "INFO",
              "DEBUG", "NOTSET")

TRUE_VALUES = ("1", "true", "yes", "on")
FALSE_VALUES = ("0", "false", "no", "off")

# The previous setting names are rejected rather than mapped to their
# replacements, because a host with an old OPENAI_API_KEY still exported
# would otherwise continue using an endpoint that was not explicitly chosen.
LEGACY_VARIABLES = {
    "OPENAI_API_KEY": "GENERATION_API_TOKEN",
    "OPENAI_BASE_URL": "GENERATION_BASE_URL",
    "OPENAI_MODEL": "GENERATION_MODEL",
    "OPENAI_TIMEOUT": "GENERATION_TIMEOUT",
    "OPENAI_MAX_RETRIES": "GENERATION_MAX_RETRIES",
    "OPENAI_TEMPERATURE": "GENERATION_TEMPERATURE",
}

# Resource path the SDK appends itself. A base URL carrying it would
# produce '/chat/completions/chat/completions' at the first request.
RESOURCE_SUFFIX = "/chat/completions"


class ConfigError(ValueError):
    """ Raised when a setting is missing, malformed or no longer used. """


@dataclass
class Config:
    """ Runtime settings of sizu-writer. """

    generation_backend: str = ""
    generation_api_token: str = field(repr=False, default="")
    generation_base_url: str = ""
    generation_model: str = ""
    generation_response_mode: str = "prompt-json"
    generation_timeout: float = 120.0
    generation_max_retries: int = 0
    generation_temperature: Optional[float] = None
    max_output_tokens: int = 6000
    max_input_chars: int = 4000
    max_policy_chars: int = 2000
    require_same_origin: bool = True
    max_alt_titles: int = 4
    prompt_dir: str = "prompts"
    log_level: str = "INFO"
    port: int = 8090

    @property
    def endpoint_host(self) -> str:
        """ Return the host of the base URL, for the log. """
        return urlsplit(self.generation_base_url).hostname or ""


def _text(name: str, default: str) -> str:
    """ Read a setting and fall back to the default when it is blank. """
    value = os.environ.get(name, "")
    value = value.strip()
    return value if value else default


def _number(name: str, default: float) -> float:
    """ Read a numeric setting, using the default only when it is blank. """
    raw = _text(name, "")
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(
            "{0} must be a number. The supplied value is '{1}'.".format(
                name, raw))
    if not math.isfinite(value):
        raise ConfigError(
            "{0} must be a finite number. The supplied value is '{1}'.".format(
                name, raw))
    return value


def _whole(name: str, default: int, minimum: int) -> int:
    """ Read a whole number and refuse one below the given minimum. """
    raw = _text(name, "")
    value = _number(name, float(default))
    if raw and value != int(value):
        raise ConfigError(
            "{0} is '{1}'. It must be a whole number.".format(name, raw))
    if value < minimum:
        expected = ("zero or a positive integer" if minimum == 0
                    else "an integer of {0} or more".format(minimum))
        raise ConfigError(
            "{0} is {1}. It must be {2}.".format(name, raw, expected))
    return int(value)


def _boolean(name: str, default: bool) -> bool:
    """ Read a strict boolean setting, using the default only when blank. """
    raw = _text(name, "")
    if not raw:
        return default

    value = raw.lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False

    raise ConfigError(
        "{0} is '{1}'. It must be one of the following values: {2}.".format(
            name, raw, ", ".join(TRUE_VALUES + FALSE_VALUES)))


def _validate_timeout(name: str, value: float) -> None:
    """ Refuse a timeout that is not a finite number greater than zero.

    Shared by load_config() and the CLI --timeout override, so a value
    GENERATION_TIMEOUT would refuse cannot reach the client through the
    command line instead.
    """
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(
            "{0} must be a finite number greater than zero. "
            "The supplied value is {1}.".format(name, value))


def _refuse_legacy_variables() -> None:
    """ Refuse a legacy setting instead of reading it as its successor. """
    for name in sorted(LEGACY_VARIABLES):
        # Presence is what is refused, not the value: an exported but
        # empty OPENAI_BASE_URL still says the host was set up for v1.
        if name in os.environ:
            raise ConfigError(
                "{0} is no longer supported. Use {1} instead.".format(
                    name, LEGACY_VARIABLES[name]))


def load_config() -> Config:
    """ Build a Config from the environment and an optional .env file. """
    if load_dotenv is not None:
        load_dotenv()

    _refuse_legacy_variables()

    # Read through _number so that a bad value is refused with the same
    # message as every other numeric setting, not a bare float() error.
    temperature_raw = _text("GENERATION_TEMPERATURE", "")
    temperature = (_number("GENERATION_TEMPERATURE", 0.0)
                   if temperature_raw else None)

    response_mode = _text("GENERATION_RESPONSE_MODE", "prompt-json")
    if response_mode not in RESPONSE_MODES:
        raise ConfigError(
            "GENERATION_RESPONSE_MODE is '{0}'. "
            "It must be one of the following values: {1}.".format(
                response_mode, ", ".join(RESPONSE_MODES)))

    timeout = _number("GENERATION_TIMEOUT", 120.0)
    _validate_timeout("GENERATION_TIMEOUT", timeout)

    port = _whole("PORT", 8090, 1)
    if port > 65535:
        raise ConfigError(
            "PORT is {0}. It must be an integer from 1 to 65535.".format(
                port))

    log_level_raw = _text("LOG_LEVEL", "INFO")
    log_level = log_level_raw.upper()
    if log_level not in LOG_LEVELS:
        raise ConfigError(
            "LOG_LEVEL is '{0}'. It must be one of the following values: "
            "{1}.".format(
                log_level_raw, ", ".join(LOG_LEVELS)))

    return Config(
        generation_backend=_text("GENERATION_BACKEND", ""),
        generation_api_token=_text("GENERATION_API_TOKEN", ""),
        generation_base_url=_text("GENERATION_BASE_URL", ""),
        generation_model=_text("GENERATION_MODEL", ""),
        generation_response_mode=response_mode,
        generation_timeout=timeout,
        generation_max_retries=_whole("GENERATION_MAX_RETRIES", 0, 0),
        generation_temperature=temperature,
        max_output_tokens=_whole("MAX_OUTPUT_TOKENS", 6000, 1),
        max_input_chars=_whole("MAX_INPUT_CHARS", 4000, 1),
        max_policy_chars=_whole("MAX_POLICY_CHARS", 2000, 1),
        require_same_origin=_boolean("REQUIRE_SAME_ORIGIN", True),
        max_alt_titles=_whole("MAX_ALT_TITLES", 4, 0),
        prompt_dir=_text("PROMPT_DIR", "prompts"),
        log_level=log_level,
        port=port,
    )


def _validate_base_url(url: str) -> None:
    """ Refuse a base URL that cannot be addressed safely or at all. """
    if not url:
        raise ConfigError("GENERATION_BASE_URL is required.")

    if any(character.isspace() for character in url):
        raise ConfigError(
            "GENERATION_BASE_URL must not contain embedded whitespace.")

    try:
        parts = urlsplit(url)
    except ValueError:
        raise ConfigError("GENERATION_BASE_URL is malformed.")

    if parts.scheme == "http":
        raise ConfigError("GENERATION_BASE_URL must use https.")
    if parts.scheme != "https" or not parts.netloc:
        raise ConfigError(
            "GENERATION_BASE_URL must be an absolute https URL, "
            "for example https://api.ai.sakura.ad.jp/v1.")
    if "@" in parts.netloc:
        raise ConfigError(
            "GENERATION_BASE_URL must not carry user information.")
    if parts.query or parts.fragment:
        raise ConfigError(
            "GENERATION_BASE_URL must not carry a query or a fragment.")

    try:
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        raise ConfigError(
            "GENERATION_BASE_URL must have a valid host and a port from "
            "1 to 65535 when a port is given.")

    if not hostname or parts.netloc.endswith(":") or port == 0:
        raise ConfigError(
            "GENERATION_BASE_URL must have a valid host and a port from "
            "1 to 65535 when a port is given.")

    if parts.path.rstrip("/").endswith(RESOURCE_SUFFIX):
        raise ConfigError(
            "GENERATION_BASE_URL must not end with {0}; the SDK appends "
            "the resource path itself.".format(RESOURCE_SUFFIX))


def validate_generation_config(config: Config) -> None:
    """
    Refuse a configuration that cannot address a generation endpoint.

    This runs before any request, at process start and before a CLI
    subcommand, so that a misconfiguration surfaces as a message naming
    the setting rather than as an authentication failure minutes later.
    No message carries a secret: a token is reported as present or
    absent and never quoted.
    """
    if not config.generation_backend:
        raise ConfigError(
            "GENERATION_BACKEND is required. Specify a supported value: "
            "{0}.".format(
                ", ".join(GENERATION_BACKENDS)))
    if config.generation_backend not in GENERATION_BACKENDS:
        raise ConfigError(
            "GENERATION_BACKEND is '{0}'. Specify a supported value: "
            "{1}.".format(
                config.generation_backend, ", ".join(GENERATION_BACKENDS)))

    if not config.generation_api_token:
        raise ConfigError("GENERATION_API_TOKEN is required.")
    if any(character.isspace() for character in config.generation_api_token):
        # The token travels in an Authorization header, which cannot
        # carry a line break. The value itself stays out of the message.
        raise ConfigError(
            "GENERATION_API_TOKEN must not contain whitespace or a line "
            "break.")

    _validate_base_url(config.generation_base_url)

    if not config.generation_model:
        raise ConfigError("GENERATION_MODEL is required.")

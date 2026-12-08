"""Isolate all offline tests from any local .env file or real mail archive."""

import os

from postscanmail import config

# Prevent importing modules like mcp_server from reading the developer's real .env.
os.environ.setdefault("POSTSCANMAIL_API_KEY", "test-offline-key")
os.environ.setdefault("PSM_DATA_DIR", "/tmp/postscanmail-test-unused")
config._ORIG_LOAD_DOTENV = config.load_dotenv  # type: ignore[attr-defined]
config.load_dotenv = lambda: None

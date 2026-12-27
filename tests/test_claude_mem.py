"""Offline tests for skills/tastemaker/scripts/claude_mem.py."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "tastemaker" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from claude_mem import (  # noqa: E402
    HOSTED_MCP_URL,
    HOSTED_OAUTH_REGISTER_URL,
    LOCAL_MCP_COMMAND,
    MAX_JSON_DEPTH,
    MAX_RESPONSE_BYTES,
    USER_AGENT,
    ClaudeMemClient,
    ClaudeMemConfig,
    build_mcp_preset,
    derive_project_id,
    format_design_observation,
    is_loopback_host,
    redact_metadata,
    redact_secrets,
    resolve_config,
    scrub_private_tags,
    strip_private_tags,
    validate_worker_url,
)


class _RecordedRequest:
    def __init__(
        self,
        method: str,
        path: str,
        headers: dict[str, str],
        body: bytes,
    ) -> None:
        self.method = method
        self.path = path
        self.headers = headers
        self.body = body


class _MockWorkerState:
    def __init__(self) -> None:
        self.requests: list[_RecordedRequest] = []
        self.handler: Any = None


def _start_mock_server() -> tuple[ThreadingHTTPServer, _MockWorkerState, str]:
    state = _MockWorkerState()

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _handle(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length) if length > 0 else b""
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            state.requests.append(_RecordedRequest(method, self.path, hdrs, body))

            if state.handler is not None:
                status, extra_headers, raw_body = state.handler(
                    method, self.path, hdrs, body
                )
            else:
                status, extra_headers, raw_body = 200, {}, b'{"ok": true}'

            self.send_response(status)
            if isinstance(extra_headers, list):
                has_cl = any(hk.lower() == "content-length" for hk, _ in extra_headers)
                for hk, hv in extra_headers:
                    self.send_header(hk, hv)
            else:
                has_cl = "Content-Length" in extra_headers
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            if raw_body is not None and not has_cl:
                self.send_header("Content-Length", str(len(raw_body)))
            self.end_headers()
            if raw_body:
                self.wfile.write(raw_body)

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host_raw, port = server.server_address[:2]
    host = host_raw.decode("ascii") if isinstance(host_raw, bytes) else str(host_raw)
    return server, state, f"http://{host}:{port}"


class ClaudeMemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server, self.state, self.base_url = _start_mock_server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)

    def test_disabled_by_default_and_repr_masks_token(self) -> None:
        cfg = resolve_config(workspace_dir=self.tmp_path, environ={})
        self.assertFalse(cfg.enabled)
        self.assertFalse(cfg.allow_save)
        self.assertFalse(hasattr(cfg, "allow_remote"))

        secret_cfg = ClaudeMemConfig(
            enabled=False,
            worker_url=self.base_url,
            project="tm-proj",
            token="super-secret-token-xyz",
        )
        self.assertNotIn("super-secret-token-xyz", repr(secret_cfg))

        client = ClaudeMemClient(secret_cfg)
        self.assertNotIn("super-secret-token-xyz", repr(client))
        self.assertEqual(client.health()["error"], "disabled")
        self.assertEqual(client.search("palette")["error"], "disabled")
        self.assertEqual(
            client.semantic_context("a query longer than twenty chars")["error"],
            "disabled",
        )
        self.assertEqual(client.timeline(query="palette")["error"], "disabled")
        self.assertEqual(client.get_observations([1])["error"], "disabled")
        self.assertEqual(client.save_memory("note")["error"], "disabled")
        self.assertEqual(
            client.record_design_decision(mood="warm", palette={"bg": "#fff"})["error"],
            "disabled",
        )
        self.assertEqual(self.state.requests, [])

    def test_health_sends_zero_auth_headers_and_clean_user_agent(self) -> None:
        self.state.handler = lambda _m, _p, _h, _b: (200, {}, b'{"status": "ok"}')
        client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True,
                worker_url=self.base_url,
                project="tm-proj",
                token="secret-tok-123",
            )
        )
        res = client.health()
        self.assertTrue(res["ok"])
        self.assertEqual(res["health"], {"status": "ok"})
        self.assertEqual(len(self.state.requests), 1)
        req = self.state.requests[0]
        self.assertEqual(req.headers.get("user-agent"), USER_AGENT)
        self.assertNotIn("authorization", req.headers)
        self.assertNotIn("x-claude-mem-token", req.headers)
        self.assertNotIn("origin", req.headers)
        self.assertNotIn("referer", req.headers)
        self.assertFalse(any(k.startswith("sec-fetch-") for k in req.headers))

        for bad_health in (b'{"isError": true}', b'{"ok": false}', b"[]"):
            self.state.handler = lambda _m, _p, _h, _b, bh=bad_health: (200, {}, bh)
            bad = client.health()
            self.assertFalse(bad["ok"])

    def test_search_routes_types_refusals_and_project_filter(self) -> None:
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {},
            json.dumps(
                {
                    "observations": [
                        {"id": 1, "project": "p1", "title": "hit"},
                        {"id": 2, "project": "other", "title": "foreign"},
                    ]
                }
            ).encode(),
        )
        client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True, worker_url=self.base_url, project="p1", token="tok-abc"
            )
        )
        res = client.search("hit", obs_type="decision", result_type="observations")
        self.assertTrue(res["ok"])
        self.assertEqual([r["id"] for r in res["observations"]], [1])
        req = self.state.requests[0]
        self.assertEqual(req.headers.get("x-claude-mem-token"), "tok-abc")
        self.assertEqual(req.headers.get("authorization"), "Bearer tok-abc")
        self.assertIn("obs_type=decision", req.path)
        self.assertIn("type=observations", req.path)

        for refusal in (b'{"isError": true}', b'{"ok": false}', b'{"success": false}', b'{"observations": "bad"}'):
            self.state.handler = lambda _m, _p, _h, _b, rb=refusal: (200, {}, rb)
            bad = client.search("hit")
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["observations"], [])

    def test_semantic_codepoint_threshold_and_fallback_rules(self) -> None:
        def _handler(
            _method: str, path: str, _hdrs: dict[str, str], _body: bytes
        ) -> tuple[int, dict[str, str], bytes]:
            if path.startswith("/api/search"):
                return (
                    200,
                    {},
                    json.dumps(
                        {
                            "observations": [
                                {"id": 10, "project": "proj-a", "title": "short match"},
                                {"id": 11, "project": "other-proj", "title": "leak"},
                            ]
                        }
                    ).encode(),
                )
            if path == "/api/context/semantic":
                payload = {
                    "context": (
                        "## User Prompt #99\n"
                        "User quoted line #444\n"
                        "See issue #42 in prose.\n"
                        "| #77 | 2026-12-26 | Real structural observation |\n"
                    ),
                    "count": 1,
                }
                return 200, {}, json.dumps(payload).encode()
            return 404, {}, b"{}"

        self.state.handler = _handler
        client = ClaudeMemClient(
            ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="proj-a")
        )

        blank = client.semantic_context("   ")
        self.assertTrue(blank["ok"])
        self.assertTrue(blank["empty"])
        self.assertEqual(self.state.requests, [])

        # 19 Unicode code points (including non-BMP emoji) -> lexical fallback
        short_res = client.semantic_context("🎨" * 19)
        self.assertTrue(short_res["ok"])
        self.assertEqual(short_res["fallback"], "search")
        self.assertEqual([r["id"] for r in short_res["observations"]], [10])
        self.assertTrue(self.state.requests[-1].path.startswith("/api/search?format=json"))

        # 20 Unicode code points -> POST /api/context/semantic
        self.state.requests.clear()
        long_res = client.semantic_context("🎨" * 20)
        self.assertTrue(long_res["ok"])
        self.assertEqual(long_res["count"], 1)
        self.assertIn("Real structural observation", long_res["context"])
        self.assertEqual(long_res["observation_ids"], [77])
        self.assertEqual(self.state.requests[0].method, "POST")
        self.assertEqual(self.state.requests[0].path, "/api/context/semantic")
        sent = json.loads(self.state.requests[0].body.decode())
        self.assertEqual(sent["q"], "🎨" * 20)

        # Non-security 500 error falls back to /api/search
        self.state.requests.clear()
        self.state.handler = lambda _m, p, _h, _b: (
            (500, {}, b'{"error": "boom"}')
            if p == "/api/context/semantic"
            else (200, {}, json.dumps({"observations": [{"id": 5, "project": "proj-a"}]}).encode())
        )
        fb_res = client.semantic_context("this query is definitely twenty chars or longer")
        self.assertTrue(fb_res["ok"])
        self.assertEqual(fb_res["fallback"], "search")
        self.assertEqual([r["id"] for r in fb_res["observations"]], [5])

        # Security refusals (302 redirect, >1 MiB, invalid JSON) -> ZERO fallback
        for sec_handler in (
            lambda _m, _p, _h, _b: (302, {"Location": f"{self.base_url}/api/search"}, b""),
            lambda _m, _p, _h, _b: (200, {"Content-Length": str(MAX_RESPONSE_BYTES + 1)}, b""),
            lambda _m, _p, _h, _b: (200, {}, b"{bad json"),
        ):
            self.state.requests.clear()
            self.state.handler = sec_handler
            sec_res = client.semantic_context("this query is definitely twenty chars or longer")
            self.assertFalse(sec_res["ok"])
            self.assertNotIn("fallback", sec_res)
            self.assertEqual(len(self.state.requests), 1)
            self.assertEqual(self.state.requests[0].path, "/api/context/semantic")

    def test_timeline_xor_is_error_and_structural_id_parsing(self) -> None:
        client = ClaudeMemClient(
            ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="proj-a")
        )

        self.assertEqual(
            client.timeline(anchor=1, query="q")["error"], "anchor_xor_query_required"
        )
        self.assertEqual(client.timeline()["error"], "anchor_xor_query_required")
        self.assertEqual(
            client.timeline(anchor=0)["error"], "anchor_xor_query_required"
        )
        self.assertEqual(self.state.requests, [])

        # isError: true must fail closed before parsing any IDs
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {},
            json.dumps(
                {
                    "isError": True,
                    "content": [{"type": "text", "text": "| #888 | should not parse |"}],
                }
            ).encode(),
        )
        err_res = client.timeline(anchor=50)
        self.assertFalse(err_res["ok"])
        self.assertTrue(err_res["is_error"])
        self.assertEqual(err_res["observation_ids"], [])

        # Ignores User Prompt headings, bold **User Prompt #n**, multiline blocks, and prose #n
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {},
            json.dumps(
                {
                    "observations": [
                        {"id": 101, "project": "proj-a"},
                        {"obs_id": 104, "project": "proj-a"},
                        {"id": 102, "project": "other-proj"},
                        {"id": 103, "project": None},
                    ],
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "## User Prompt #999\n"
                                "Investigate issue #998 on line start:\n"
                                "#997 multiline prompt line\n"
                                "- #996 bullet inside prompt block\n"
                                "**User Prompt #995**\n"
                                "- #994 bullet inside bold prompt block\n"
                                "## Observations\n"
                                "Investigated bug #404 and PR #555 inline.\n"
                                "| #201 | 2026-12-26 | Structural row |\n"
                                "| #" + ("9" * 25) + " | 2026-12-26 | Oversized ID ignored |\n"
                                "- #203 List item observation\n"
                                "### Observation #202: Structured heading\n"
                                "**Observation #204**: Bold observation\n"
                            ),
                        }
                    ],
                }
            ).encode(),
        )
        ok_res = client.timeline(query="bug")
        self.assertTrue(ok_res["ok"])
        self.assertEqual(len(ok_res["observations"]), 2)
        self.assertEqual(ok_res["observation_ids"], [101, 104, 201, 203, 202, 204])

    def test_observations_batch_count_access_false_and_safe_id_intersection(self) -> None:
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {},
            json.dumps(
                {
                    "observations": [
                        {"id": 1, "project": "proj-a", "text": "ok"},
                        {"id": 2, "project": "proj-b", "text": "foreign"},
                        {"id": 3, "text": "missing project"},
                        {"project": "proj-a", "text": "missing id field"},
                        {"id": 999, "project": "proj-a", "text": "unrequested id"},
                    ]
                }
            ).encode(),
        )
        client = ClaudeMemClient(
            ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="proj-a")
        )
        res = client.get_observations([1, 2, 3])
        self.assertTrue(res["ok"])
        self.assertEqual([r["id"] for r in res["observations"]], [1])
        body = json.loads(self.state.requests[0].body.decode())
        self.assertIs(body["countAccess"], False)

    def test_save_memory_defaults_refusal_flags_and_redaction(self) -> None:
        client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True, worker_url=self.base_url, project="proj-a", allow_save=False
            )
        )
        self.assertEqual(client.save_memory("hello")["error"], "save_disabled")
        self.assertEqual(self.state.requests, [])

        client.config.allow_save = True
        self.assertEqual(
            client.save_memory("<private>secret</private>   ")["error"],
            "empty_after_redaction",
        )
        self.assertEqual(self.state.requests, [])

        for refusal_body in (
            b'{"success": false, "error": "quota"}',
            b'{"saved": false}',
            b'{"ok": false}',
            b'{"isError": true}',
            b"[]",
        ):
            self.state.handler = lambda _m, _p, _h, _b, rb=refusal_body: (200, {}, rb)
            refused = client.save_memory("valid note")
            self.assertFalse(refused["ok"])
            self.assertFalse(refused["saved"])

        self.state.handler = lambda _m, _p, _h, _b: (200, {}, b'{"success": true, "id": 42}')
        saved = client.save_memory(
            "keep <private>hidden</private> token bearer abcdef123456 sk-proj-1234567890ab",
            title="Auth ghp_1234567890abcdef",
            metadata={
                "api_key": "AIzaSyA1234567890abcdefg",
                "note": "xoxb-1234567890-abcdef <private>secret</private>",
            },
        )
        self.assertTrue(saved["ok"])
        self.assertTrue(saved["saved"])
        posted = json.loads(self.state.requests[-1].body.decode())
        self.assertNotIn("hidden", posted["text"])
        self.assertNotIn("abcdef123456", posted["text"])
        self.assertNotIn("sk-proj-1234567890ab", posted["text"])
        self.assertNotIn("ghp_1234567890abcdef", posted["title"])
        self.assertEqual(posted["metadata"]["api_key"], "[REDACTED]")
        self.assertNotIn("xoxb-1234567890-abcdef", posted["metadata"]["note"])
        self.assertNotIn("secret", posted["metadata"]["note"])

    def test_private_scrubber_linear_time_quotes_reconstructed_and_unmonkeypatched_caps(self) -> None:
        # Quoted attributes and unquoted '<' inside attributes
        self.assertEqual(strip_private_tags('a<private attr="x>y">secret</private>b'), "ab")
        self.assertEqual(strip_private_tags("a<private attr='1<2>3'>secret</private>b"), "ab")
        self.assertEqual(strip_private_tags("a<private attr=<x>secret</private>b"), "ab")
        self.assertEqual(strip_private_tags('a<private note="x/">secret</private>b'), "ab")
        self.assertEqual(strip_private_tags('a<private note="x"/>b'), "ab")
        # Nested & unclosed to EOF & stray closer
        self.assertEqual(
            strip_private_tags("a<private>outer <private>inner</private> tail"), "a"
        )
        self.assertEqual(strip_private_tags("a<private attr='unclosed>tail"), "a")
        self.assertEqual(strip_private_tags("a</private>b"), "ab")
        # Nested <private inside unclosed opener header must not leak past outer closer
        self.assertEqual(
            strip_private_tags("<private <private>inner</private>>SECRET</private>"), ""
        )
        self.assertEqual(
            strip_private_tags("<private x='1'<private>2</private>>SECRET</private>"), ""
        )
        # Reconstructed closer provenance via orig_index
        self.assertEqual(
            strip_private_tags("<private>outer </priv<private>x</private>ate> LEAK</private>ok"),
            "ok",
        )
        self.assertEqual(
            strip_private_tags("<private>outer </priv<private>x</private>ate> LEAK"),
            "",
        )
        self.assertEqual(
            strip_private_tags(
                "<priv<private>x</private>ate>inner </priv<private>y</private>ate> ok</private>"
            ),
            " ok",
        )

        # Pass exhaustion & max_ops fail closed
        exhausted = scrub_private_tags(
            "ok <priv<private>x</private>ate>secret</private>", max_passes=1
        )
        self.assertTrue(exhausted.pass_exhausted)
        self.assertEqual(exhausted.text, "")

        op_capped = scrub_private_tags("abcdef", max_scan_ops=3)
        self.assertTrue(op_capped.truncated)
        self.assertEqual(op_capped.text, "")

        # Linear-time performance on 5,000 malformed <private  tokens (<250ms)
        malformed = "<private " * 5000 + "tail"
        t0 = time.monotonic()
        self.assertEqual(strip_private_tags(malformed), "")
        self.assertLess(time.monotonic() - t0, 0.25)

        # Real un-monkeypatched oversized inputs (600,000 chars + 250k cumulative metadata)
        default_client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True,
                allow_save=True,
                worker_url=self.base_url,
                project="proj-a",
            )
        )
        oversized_cases: list[tuple[str, str, str, dict[str, Any] | None]] = [
            ("text_600k", "x" * 600_000, "ok", None),
            ("title_600k", "valid body", "t" * 600_000, None),
            ("meta_key_600k", "valid body", "ok", {"k" * 600_000: "v"}),
            ("meta_val_600k", "valid body", "ok", {"k": "v" * 600_000}),
            ("meta_cum_300k", "valid body", "ok", {"a": "x" * 150_000, "b": "y" * 150_000}),
        ]
        for label, text_val, title_val, meta_val in oversized_cases:
            res = default_client.save_memory(text_val, title=title_val, metadata=meta_val)
            self.assertFalse(res["ok"], label)
            self.assertFalse(res["saved"], label)
            self.assertTrue(res["truncated"], label)
            self.assertEqual(res["error"], "private_scan_refused", label)
        self.assertEqual(self.state.requests, [])

    def test_secret_redaction_and_metadata_patterns(self) -> None:
        sample = (
            "bearer tok123456 "
            "sk-ant-1234567890abcd "
            "github_pat_1234567890abcdef "
            "AKIAIOSFODNN7EXAMPLE "
            "-----BEGIN RSA PRIVATE KEY-----\nABC\n-----END RSA PRIVATE KEY-----"
        )
        redacted = redact_secrets(sample)
        for leak in (
            "tok123456",
            "sk-ant-1234567890abcd",
            "github_pat_1234567890abcdef",
            "AKIAIOSFODNN7EXAMPLE",
            "ABC",
        ):
            self.assertNotIn(leak, redacted)

        meta, aborted = redact_metadata(
            {
                "Authorization": "Bearer xyz12345",
                "nested": [{"k": "AIzaSyA1234567890abcdefg"}],
            }
        )
        self.assertFalse(aborted)
        self.assertEqual(meta["Authorization"], "[REDACTED]")
        self.assertEqual(meta["nested"][0]["k"], "[REDACTED]")

    def test_strict_loopback_validation_revalidation_and_project_lock(self) -> None:
        self.assertTrue(is_loopback_host("localhost"))
        self.assertTrue(is_loopback_host("127.0.0.42"))
        self.assertTrue(is_loopback_host("::1"))
        self.assertTrue(is_loopback_host("::ffff:127.0.0.1"))
        self.assertFalse(is_loopback_host("192.168.1.5"))
        self.assertFalse(is_loopback_host("2130706433"))
        self.assertFalse(is_loopback_host("127.0.0.1%2eexample.com"))
        self.assertFalse(is_loopback_host("localhost%2eevil.com"))
        self.assertFalse(is_loopback_host("::1%2eexample.com"))

        for bad_pct_url in (
            "http://127.0.0.1%2eexample.com:37777",
            "http://localhost%2eevil.com:37777",
            "http://[::1%2eexample.com]:37777",
        ):
            self.assertEqual(validate_worker_url(bad_pct_url)[1], "invalid_worker_url")

        self.assertEqual(
            validate_worker_url("http://user:pass@127.0.0.1:37777")[1],
            "invalid_worker_url",
        )
        self.assertEqual(
            validate_worker_url("http://127.0.0.1:37777?x=1")[1],
            "invalid_worker_url",
        )
        self.assertEqual(
            validate_worker_url("http://127.0.0.1:37777\n")[1],
            "invalid_worker_url",
        )
        # Strict loopback carve-out: both http and https non-loopback hosts refused
        self.assertEqual(
            validate_worker_url("http://192.168.1.5:37777")[1],
            "remote_worker_disallowed",
        )
        self.assertEqual(
            validate_worker_url("https://203.0.113.10:37777")[1],
            "remote_worker_disallowed",
        )

        # Post-init mutation bypass resistance
        client = ClaudeMemClient(
            ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="proj-a")
        )
        client.config.worker_url = "https://203.0.113.10:37777"
        self.assertEqual(client.health()["error"], "remote_worker_disallowed")
        client.config.worker_url = self.base_url
        client.config.token = "bad\ntoken"
        self.assertEqual(client.search("test")["error"], "invalid_token")
        self.assertEqual(self.state.requests, [])

        # Project locking via CLAUDE_MEM_PROJECT cannot be overridden by caller
        locked_cfg = resolve_config(
            workspace_dir=self.tmp_path,
            environ={
                "CLAUDE_MEM_ENABLED": "1",
                "CLAUDE_MEM_PROJECT": "locked-proj",
                "CLAUDE_MEM_WORKER_URL": self.base_url,
            },
        )
        locked_client = ClaudeMemClient(locked_cfg)
        mismatch = locked_client.search("test", project="other-proj")
        self.assertFalse(mismatch["ok"])
        self.assertEqual(mismatch["error"], "project_mismatch")
        self.assertEqual(self.state.requests, [])

        bad_cfg = resolve_config(
            workspace_dir=self.tmp_path,
            environ={
                "CLAUDE_MEM_ENABLED": "1",
                "CLAUDE_MEM_PROJECT": "   ",
                "CLAUDE_MEM_WORKER_URL": self.base_url,
            },
        )
        self.assertEqual(ClaudeMemClient(bad_cfg).search("test")["error"], "invalid_project")

        # Live os.environ["CLAUDE_MEM_PROJECT"] cannot be bypassed by direct ClaudeMemConfig
        with mock.patch.dict(os.environ, {"CLAUDE_MEM_PROJECT": "env-locked-proj"}):
            direct_override = ClaudeMemClient(
                ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="other-proj")
            )
            self.assertEqual(direct_override.search("test")["error"], "project_mismatch")
            direct_caller = ClaudeMemClient(
                ClaudeMemConfig(enabled=True, worker_url=self.base_url)
            )
            self.assertEqual(
                direct_caller.search("test", project="other-proj")["error"],
                "project_mismatch",
            )
            self.assertEqual(self.state.requests, [])

    def test_redirects_proxies_size_caps_and_json_limits(self) -> None:
        client = ClaudeMemClient(
            ClaudeMemConfig(enabled=True, worker_url=self.base_url, project="proj-a")
        )

        # Redirects blocked
        self.state.handler = lambda _m, _p, _h, _b: (
            302,
            {"Location": f"{self.base_url}/api/health"},
            b"",
        )
        redir = client.health()
        self.assertFalse(redir["ok"])
        self.assertEqual(redir["error"], "redirect_blocked")

        # Env proxy ignored (ProxyHandler({}))
        with mock.patch.dict(
            os.environ,
            {"HTTP_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"},
        ):
            self.state.handler = lambda _m, _p, _h, _b: (200, {}, b'{"status": "ok"}')
            self.assertTrue(client.health()["ok"])

        # Content-Length with >20 leading zeros accepted after normalizing
        padded_payload = json.dumps({"status": "ok", "pad": "x" * 46}).encode()
        self.assertEqual(len(padded_payload), 73)
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {"Content-Length": ("0" * 21) + "73"},
            padded_payload,
        )
        padded_res = client.health()
        self.assertTrue(padded_res["ok"])
        self.assertEqual(padded_res["health"]["status"], "ok")

        # Signed, conflicting, or non-digit Content-Length rejected
        for bad_headers in (
            {"Content-Length": "+10"},
            {"Content-Length": "-1"},
            [("Content-Length", "10"), ("Content-Length", "20")],
        ):
            self.state.handler = lambda _m, _p, _h, _b, bh=bad_headers: (
                200,
                bh,
                b'{"ok": 1}',
            )
            self.assertEqual(client.health()["error"], "invalid_content_length")

        # >1 MiB Content-Length refused
        self.state.handler = lambda _m, _p, _h, _b: (
            200,
            {"Content-Length": str(MAX_RESPONSE_BYTES + 1)},
            b"",
        )
        self.assertEqual(client.health()["error"], "response_too_large")

        # JSON depth > 64 refused (both moderate >64 and extreme RecursionError)
        shallow_over = "[" * (MAX_JSON_DEPTH + 1) + "]" * (MAX_JSON_DEPTH + 1)
        self.state.handler = lambda _m, _p, _h, _b: (200, {}, shallow_over.encode())
        self.assertEqual(client.health()["error"], "invalid_json")

        deep = "[" * 100_000 + "]" * 100_000
        self.state.handler = lambda _m, _p, _h, _b: (200, {}, deep.encode())
        self.assertEqual(client.health()["error"], "invalid_json")

        # >4,300-digit integer refused even under PYTHONINTMAXSTRDIGITS=0
        huge_int = ('{"n": ' + ("9" * 4500) + "}").encode()
        self.state.handler = lambda _m, _p, _h, _b: (200, {}, huge_int)
        self.assertEqual(client.health()["error"], "invalid_json")

        prev_limit = sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(0)
            self.assertEqual(client.health()["error"], "invalid_json")
        finally:
            sys.set_int_max_str_digits(prev_limit)

    def test_truncated_stream_and_incomplete_read(self) -> None:
        class _TruncatedResp:
            status = 200
            headers = {"Content-Length": "100"}

            def __enter__(self) -> _TruncatedResp:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self, _limit: int) -> bytes:
                return b'{"partial": true}'

        class _FakeOpener:
            def open(self, _req: object, timeout: float = 1.0) -> _TruncatedResp:
                return _TruncatedResp()

        with mock.patch.object(urllib.request, "build_opener", lambda *_args: _FakeOpener()):
            client = ClaudeMemClient(ClaudeMemConfig(enabled=True, project="proj-a"))
            self.assertEqual(client.health()["error"], "truncated_response")

        class _IncompleteOpener:
            def open(self, _req: object, timeout: float = 1.0) -> Any:
                raise http.client.IncompleteRead(b'{"partial":')

        with mock.patch.object(urllib.request, "build_opener", lambda *_args: _IncompleteOpener()):
            client = ClaudeMemClient(ClaudeMemConfig(enabled=True, project="proj-a"))
            self.assertEqual(client.health()["error"], "truncated_response")

        class _HttpExceptionOpener:
            def open(self, _req: object, timeout: float = 1.0) -> Any:
                raise http.client.BadStatusLine("bad")

        with mock.patch.object(urllib.request, "build_opener", lambda *_args: _HttpExceptionOpener()):
            client = ClaudeMemClient(ClaudeMemConfig(enabled=True, project="proj-a"))
            self.assertEqual(client.health()["error"], "http_protocol_error")

    def test_offline_worker_and_mcp_presets(self) -> None:
        dead_server, _, _ = _start_mock_server()
        _, dead_port = dead_server.server_address
        dead_server.shutdown()
        dead_server.server_close()

        client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True,
                worker_url=f"http://127.0.0.1:{dead_port}",
                project=derive_project_id(self.tmp_path),
                timeout_seconds=1.0,
            )
        )
        res = client.health()
        self.assertFalse(res["ok"])
        self.assertTrue(res["offline"])

        stdio = build_mcp_preset("stdio", project="my-proj")
        self.assertEqual(stdio["mcpServers"]["claude-mem"]["command"], LOCAL_MCP_COMMAND[0])
        self.assertEqual(stdio["mcpServers"]["claude-mem"]["args"], list(LOCAL_MCP_COMMAND[1:]))
        self.assertEqual(stdio["mcpServers"]["claude-mem"]["env"]["CLAUDE_MEM_PROJECT"], "my-proj")

        http_preset = build_mcp_preset("http")
        self.assertEqual(http_preset["mcpServers"]["claude-mem"]["url"], HOSTED_MCP_URL)
        self.assertEqual(
            http_preset["mcpServers"]["claude-mem"]["oauth"]["registrationUrl"],
            HOSTED_OAUTH_REGISTER_URL,
        )

    def test_design_decision_bridge_and_progressive_recall(self) -> None:
        title, text, meta = format_design_observation(
            mood="technical",
            palette={"bg": "#0b0d12", "text": "#e6e6ea"},
            macrostructure="split-editorial",
            taste_score=96,
            notes="Keep <private>draft token bearer abcdef123</private> high-contrast.",
        )
        self.assertIn("technical", title)
        self.assertIn("taste_score=96", text)
        self.assertEqual(meta["mood"], "technical")

        def _handler(
            _method: str, path: str, _hdrs: dict[str, str], _body: bytes
        ) -> tuple[int, dict[str, str], bytes]:
            if path == "/api/memory/save":
                return 200, {}, b'{"success": true, "id": 7}'
            if path == "/api/context/semantic":
                return (
                    200,
                    {},
                    json.dumps(
                        {"context": "| #7 | 2026-12-26 | design lock |", "count": 1}
                    ).encode(),
                )
            if path == "/api/observations/batch":
                return (
                    200,
                    {},
                    json.dumps(
                        {"observations": [{"id": 7, "project": "p1", "title": "Detail"}]}
                    ).encode(),
                )
            return 200, {}, b"{}"

        self.state.handler = _handler
        client = ClaudeMemClient(
            ClaudeMemConfig(
                enabled=True, allow_save=True, worker_url=self.base_url, project="p1"
            )
        )
        save_res = client.record_design_decision(
            mood="technical",
            palette={"bg": "#0b0d12", "text": "#e6e6ea"},
            macrostructure="split-editorial",
            taste_score=96,
            notes="Keep <private>draft secret</private> high-contrast.",
        )
        self.assertTrue(save_res["ok"])
        self.assertTrue(save_res["saved"])
        posted = json.loads(self.state.requests[-1].body.decode())
        self.assertNotIn("draft secret", posted["text"])

        recall_res = client.recall("technical split-editorial palette lock over twenty chars")
        self.assertTrue(recall_res["ok"])
        self.assertEqual([r["id"] for r in recall_res["observations"]], [7])


if __name__ == "__main__":
    unittest.main()

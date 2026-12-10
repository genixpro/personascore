"""Execute the published quickstart against a local fixture so shell, Python and Node examples stay runnable."""

import json
import os
import re
import subprocess
import sys
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import UUID

import pytest

from personascore.general.backend.api.developers import GUIDE

pytestmark = [pytest.mark.integration, pytest.mark.subprocess, pytest.mark.network]


def test_published_examples_submit_the_quoted_url_and_read_its_finished_score():
    """Execute the exact guide blocks with a fixture origin and synthetic credentials."""
    requests = []
    summaries = [{"scorecard_revision_id": "scorecard:pricing@1", "score": 72}]
    resources = {
        ("GET", "/projects/proj_ci"): {"id": "proj_ci"},
        ("GET", "/projects/proj_ci/runnable-scorecard-revisions"): [
            {"scorecard_revision_id": "scorecard:pricing@1", "name": "Pricing", "revision_number": 1}
        ],
        ("POST", "/projects/proj_ci/quotes"): {"id": "quote_ci", "maximum_credits": "2", "shortfall_credits": "0"},
        ("POST", "/projects/proj_ci/score-runs"): {"id": "run_ci", "job": {"id": "job_ci", "state": "queued"}},
        ("GET", "/projects/proj_ci/jobs/job_ci"): {"id": "job_ci", "state": "done"},
        ("GET", "/projects/proj_ci/score-runs/run_ci"): {"evaluation_summaries": summaries, "evaluations": []},
    }

    class Fixture(BaseHTTPRequestHandler):
        """Answer only the guide's expected authenticated requests."""

        def serve(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            requests.append((self.command, self.path, body, self.headers))
            answer = resources.get((self.command, self.path.removeprefix("/api/v1")))
            status = 200 if self.command == "GET" else 201
            self.send_response(status if answer and self.headers.get("Authorization") == "Bearer test-key" else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(answer).encode())

        do_GET = serve  # noqa: N815 - stdlib dispatch looks up the literal HTTP method.
        do_POST = serve  # noqa: N815 - stdlib dispatch looks up the literal HTTP method.

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            local = f"http://127.0.0.1:{server.server_port}"
            snippets = [
                unescape(code).replace("https://app.personascore.app", local)
                for code in re.findall(r"<pre><code>(.*?)</code></pre>", GUIDE.read_text(), re.DOTALL)
            ]
            *shell, python, node = snippets
            environment = {
                **os.environ,
                "PERSONASCORE_API_KEY": "test-key",
                "PERSONASCORE_PROJECT_ID": "proj_ci",
                "PERSONASCORE_RUN_ID": "run_ci",
                "NO_PROXY": "127.0.0.1",
            }
            for command in (
                ["bash", "-e", "-o", "pipefail", "-c", "\n".join(shell)],
                [sys.executable, "-c", python],
                ["node", "--input-type=module", "-e", node],
            ):
                result = subprocess.run(  # noqa: S603 - executes the checked-in guide against a loopback fixture.
                    command, env=environment, capture_output=True, text=True, timeout=15, check=False
                )
                assert result.returncode == 0, result.stderr
                assert "72" in result.stdout
        finally:
            server.shutdown()
            thread.join()
    submissions = [
        (json.loads(body), UUID(headers["Idempotency-Key"])) for method, _, body, headers in requests if method == "POST"
    ]
    (quote, quote_request), (score, score_request) = submissions
    assert (
        quote["pricing_target"]["scoring_input"] == score["scoring_input"] == {"kind": "web", "url": "https://example.com"}
    )
    assert score["quote_id"] == "quote_ci"
    assert quote["scorecard_revision_ids"] == score["scorecard_revision_ids"] == ["scorecard:pricing@1"]
    assert quote_request != score_request

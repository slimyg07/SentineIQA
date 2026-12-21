from __future__ import annotations

import pytest

from sentinelqa.analysis.sanitizer import Sanitizer, truncate_middle

S = Sanitizer()


@pytest.mark.parametrize(
    ("secret", "kind"),
    [
        ("AKIAIOSFODNN7EXAMPLE", "aws_key"),
        ("ghp_abcdefghijklmnopqrstuvwxyz0123456789", "github_token"),
        ("sk-ant-api03-abcdefghijklmnop1234567890", "api_key"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r", "jwt"),
        ("xoxb-123456789012-abcdefghijkl", "slack_token"),
    ],
)
def test_known_token_formats_are_redacted(secret, kind):
    result = S.redact(f"call failed using {secret} for user")
    assert secret not in result.text
    assert result.redactions.get(kind) == 1


@pytest.mark.parametrize(
    "line",
    ["password=hunter2", 'DB_PASSWORD: "hunter2"', "api_key = hunter2", "client_secret=hunter2", "'token': 'hunter2'"],
)
def test_secret_assignments_keep_the_key_but_drop_the_value(line):
    result = S.redact(line)
    assert "hunter2" not in result.text
    assert "<REDACTED:secret>" in result.text
    assert result.text.lower().startswith(line.split("=")[0].split(":")[0].lower()[:5])


def test_authorization_headers_and_bearer_tokens():
    text = "Authorization: Bearer abc123def456ghi789\nsent Bearer zzzzzzzzzzzz"
    result = S.redact(text)
    assert "abc123def456" not in result.text and "zzzzzzzzzzzz" not in result.text
    assert "Authorization: <REDACTED:auth_header>" in result.text


def test_credentials_in_urls():
    result = S.redact("connecting to postgres://admin:s3cr3t@db.internal:5432/app")
    assert "s3cr3t" not in result.text and "admin" not in result.text
    assert "db.internal:5432/app" in result.text  # host is useful diagnostic context and kept


def test_private_key_blocks_are_removed_whole():
    block = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----"
    result = S.redact(f"before\n{block}\nafter")
    assert "MIIEow" not in result.text
    assert result.text.startswith("before") and result.text.endswith("after")


def test_emails_and_home_directories_are_anonymised():
    result = S.redact("owner jane.doe@example.com at /home/jane/proj and C:\\Users\\Jane\\proj and /Users/jane/x")
    assert "jane.doe" not in result.text and "/home/jane" not in result.text
    assert "C:\\Users\\<user>\\proj" in result.text
    assert "/home/<user>/proj" in result.text


def test_ansi_and_control_characters_are_stripped_and_newlines_normalised():
    result = S.redact("\x1b[31mFAILED\x1b[0m\x00 ok\r\nnext\rline")
    assert result.text == "FAILED ok\nnext\nline"


def test_harmless_text_is_untouched_and_reports_no_redactions():
    text = "ZeroDivisionError: division by zero\n  File app.py, line 3"
    result = S.redact(text)
    assert result.text == text and result.redactions == {} and result.redaction_count == 0


def test_redaction_is_idempotent():
    once = S.redact("password=hunter2 AKIAIOSFODNN7EXAMPLE a@b.co").text
    assert S.redact(once).text == once


def test_redaction_counts_are_reported_per_kind():
    result = S.redact("a@b.co and c@d.co with password=x")
    assert result.redactions == {"secret_assignment": 1, "email": 2}


def test_custom_patterns_can_be_added():
    import re
    custom = Sanitizer(extra_patterns=[("ticket", re.compile(r"ACME-\d+"), "<ticket>")])
    assert custom.redact("see ACME-1234").text == "see <ticket>"


def test_secret_is_redacted_before_truncation_so_it_cannot_survive_by_being_cut():
    text = "x" * 50 + "password=hunter2" + "y" * 50
    out = S.sanitize(text, max_chars=60)
    assert "hunter" not in out.text and out.truncated


def test_truncation_keeps_both_ends_and_respects_the_limit():
    text = "HEAD" + "m" * 1000 + "TAIL"
    out = truncate_middle(text, 200)
    assert len(out) <= 200
    assert out.startswith("HEAD") and out.endswith("TAIL")
    assert "characters truncated" in out


def test_short_text_is_not_truncated_and_tiny_limits_do_not_crash():
    assert truncate_middle("short", 100) == "short"
    assert len(truncate_middle("z" * 500, 5)) == 5
    assert S.sanitize("short", max_chars=100).truncated is False


V = "SECRETVALUE123"


@pytest.mark.parametrize(
    "text",
    [
        f'password = "my {V} passphrase"',
        f'{{"password": "p@ss {V} 1"}}',
        f"PRIVATE_KEY={V}MIIEvQIBADANBgkqhkiG9w0BAQEFAASC",
        f"Cookie: sessionid={V}abcdef; csrftoken=zzzz",
        f"Set-Cookie: session={V}; Path=/; HttpOnly",
        f"DefaultEndpointsProtocol=https;AccountName=x;AccountKey={V}abc==;EndpointSuffix=core.windows.net",
        f"charge failed for sk_live_51H{V}xx",
        f"GET https://maps.googleapis.com/x?key=AIzaSyD-{V}_abcdefghijklmnopq",
        f"POST https://hooks.slack.com/services/T000/B000/{V}",
        f"running: tool --password {V} --user bob",
        f"running: tool --token={V}",
        f"curl -u admin:{V} http://internal/api",
        f"ACCESS_KEY={V}",
        f"session_id: {V}",
        f"jdbc:mysql://host/db?user=root&password={V}",
    ],
)
def test_credentials_in_real_world_formats_are_redacted(text):
    assert V not in S.redact(text).text


@pytest.mark.parametrize(
    "text",
    [
        "ValueError: invalid literal for int() with base 10: 'abc'",
        "assert response.status_code == 200",
        "the author of the token bucket is unknown",     # words merely containing 'token' with no assignment
        "Connecting to db.internal:5432 as user bob",
        "tests/test_session.py:12: AssertionError",
        "max retries exceeded after 3 attempts",
    ],
)
def test_ordinary_failure_text_is_not_mangled(text):
    assert S.redact(text).text == text


def test_redaction_stays_idempotent_with_the_new_patterns():
    once = S.redact(f'Cookie: a={V}; password="x y z"; --token {V}; AccountKey={V}').text
    assert S.redact(once).text == once and V not in once


def test_text_exactly_at_the_limit_is_not_truncated_and_one_over_is():
    assert S.sanitize("x" * 100, max_chars=100).truncated is False
    over = S.sanitize("x" * 101, max_chars=100)
    assert over.truncated and len(over.text) <= 100 and "[1 characters truncated]" in over.text


def test_sanitized_results_are_immutable():
    result = S.redact("x")
    with pytest.raises(Exception):
        result.text = "changed"

import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

main = importlib.import_module("fundacjaautomatyzacja.main")
from fundacjaautomatyzacja.main import build_digest_html
from fundacjaautomatyzacja.services.gov_service import GovService


FAKE_COLLECTED = {
    "items": [
        {
            "source": "rcl",
            "title": "Projekt ustawy o ochronie zdrowia psychicznego",
            "url": "https://legislacja.rcl.gov.pl/projekt/1",
            "date": "2026-12-15",
        }
    ],
    "errors": {},
}


class DigestEmailTests(unittest.TestCase):
    def test_html_escapes_title_and_url(self):
        items = [
            {
                "title": "<script>alert(1)</script> zdrowie psychiczne",
                "url": "https://example.com/?a=1&b=2",
                "source": "rcl",
                "date": "2026-12-15",
                "relevance_score": 5,
            }
        ]
        html_body = build_digest_html(items)

        self.assertIn("&lt;script&gt;", html_body)
        self.assertNotIn("<script>", html_body)
        self.assertIn("a=1&amp;b=2", html_body)

    def test_send_digest_email_sends_html_and_marks_seen_after_success(self):
        fake_service = MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_state = Path(tmpdir) / "seen_state.json"
            with (
                patch.object(GovService, "collect_news", return_value=FAKE_COLLECTED),
                patch.object(main, "EmailService", return_value=fake_service),
                patch.object(main, "SEEN_STATE_PATH", temp_state),
            ):
                self.assertTrue(main.send_digest_email())
                # Drugie wywołanie: pozycja oznaczona jako widziana — brak maila.
                self.assertFalse(main.send_digest_email())

        self.assertEqual(fake_service.send_email.call_count, 1)
        kwargs = fake_service.send_email.call_args.kwargs
        self.assertEqual(kwargs["recipient"], main.EMAIL_RECIPIENT)
        self.assertIn("Projekt ustawy o ochronie zdrowia psychicznego", kwargs["html_body"])
        self.assertIn("Projekt ustawy o ochronie zdrowia psychicznego", kwargs["body"])

    def test_email_service_adds_html_alternative(self):
        from fundacjaautomatyzacja.services.email_service import EmailService

        fake_server = MagicMock()
        fake_server.__enter__.return_value = fake_server
        service = EmailService(smtp_key="test-key")

        with patch(
            "fundacjaautomatyzacja.services.email_service.smtplib.SMTP",
            return_value=fake_server,
        ):
            service.send_email(
                recipient="a@b.pl",
                subject="Temat",
                body="wersja tekstowa",
                html_body="<p>wersja html</p>",
            )

        msg = fake_server.send_message.call_args.args[0]
        parts = {part.get_content_type(): part for part in msg.walk()}
        self.assertIn("text/plain", parts)
        self.assertIn("wersja tekstowa", parts["text/plain"].get_content())
        self.assertIn("text/html", parts)
        self.assertIn("<p>wersja html</p>", parts["text/html"].get_content())

    def test_failed_send_does_not_mark_seen(self):
        failing_service = MagicMock()
        failing_service.send_email.side_effect = RuntimeError("SMTP down")
        ok_service = MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_state = Path(tmpdir) / "seen_state.json"
            with (
                patch.object(GovService, "collect_news", return_value=FAKE_COLLECTED),
                patch.object(main, "SEEN_STATE_PATH", temp_state),
            ):
                with patch.object(main, "EmailService", return_value=failing_service):
                    with self.assertRaises(RuntimeError):
                        main.send_digest_email()
                with patch.object(main, "EmailService", return_value=ok_service):
                    self.assertTrue(main.send_digest_email())


if __name__ == "__main__":
    unittest.main()

import os
import smtplib
from email.message import EmailMessage
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

class EmailService:
    """Usługa do wysyłania wiadomości e-mail przez SMTP Brevo."""

    def __init__(
        self,
        smtp_server: str = "smtp-relay.brevo.com",
        smtp_port: int = 587,
        smtp_login: str = "c8cc49001@smtp-brevo.com",
        smtp_key: str | None = None,
        default_sender: str = "krzysztof.sokolowski.biz@gmail.com",
    ) -> None:
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.smtp_login = smtp_login
        self.smtp_key = smtp_key or os.environ.get("BREVO_SMTP_KEY")
        self.default_sender = default_sender

        if not self.smtp_key:
            raise ValueError(
                "Brak klucza SMTP. Ustaw zmienną środowiskową BREVO_SMTP_KEY "
                "lub przekaż smtp_key do EmailService."
            )

    def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        sender: str | None = None,
        html_body: str | None = None,
    ) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender or self.default_sender
        msg["To"] = recipient
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
            server.ehlo()
            server.starttls()
            server.login(self.smtp_login, self.smtp_key)
            server.send_message(msg)


if __name__ == "__main__":
    service = EmailService()
    service.send_email(
        recipient="krzysztof.sokolowski.biz@gmail.com",
        subject="Test z Pythona przez Brevo",
        body="Cześć! Wiadomość wysłana z Pythona przez SMTP Brevo.",
    )
    print("Wysłano!")
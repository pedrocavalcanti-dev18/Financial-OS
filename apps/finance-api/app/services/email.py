from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr
import ssl
import smtplib
from pathlib import Path
from uuid import uuid4

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmailUnavailableError(Exception):
    """SMTP/transporte de e-mail não configurado."""


class EmailDeliveryError(Exception):
    """Falha controlada ao entregar e-mail."""


class EmailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def mode(self) -> str | None:
        if self.settings.smtp_configured:
            return "smtp"
        if self.settings.dev_outbox_allowed:
            return "dev_outbox"
        return None

    @property
    def available(self) -> bool:
        return self.mode is not None

    def require_available(self) -> str:
        mode = self.mode
        if mode is None:
            raise EmailUnavailableError(
                "Verificação/redefinição por e-mail ainda não está disponível: "
                "configure SMTP (FINANCE_SMTP_HOST/FROM_EMAIL) ou, apenas em "
                "desenvolvimento, o outbox local."
            )
        return mode

    def send_verification_code(
        self, *, to_email: str, name: str, code: str, ttl_minutes: int
    ) -> str:
        subject = "Seu código de verificação — Finance PIX"
        text = (
            f"Olá {name},\n\n"
            f"Seu código de verificação do Finance PIX é: {code}\n\n"
            f"O código é de uso único e expira em {ttl_minutes} minutos.\n"
            "Se você não solicitou este cadastro, ignore este e-mail.\n\n"
            "Finance PIX"
        )
        message = self._build_message(to_email, subject, text)
        return self._deliver(message, purpose="email_verification")

    def send_password_reset(
        self, *, to_email: str, name: str, reset_link: str, ttl_minutes: int
    ) -> str:
        subject = "Redefinição de senha — Finance PIX"
        text = (
            f"Olá {name},\n\n"
            "Recebemos uma solicitação de redefinição de senha da sua conta Finance PIX.\n"
            f"Use o link abaixo (uso único, válido por {ttl_minutes} minutos):\n\n"
            f"{reset_link}\n\n"
            "Se você não solicitou a redefinição, ignore este e-mail; sua senha atual "
            "permanece válida.\n\n"
            "Finance PIX"
        )
        message = self._build_message(to_email, subject, text)
        return self._deliver(message, purpose="password_reset")

    def send_workspace_invite(
        self,
        *,
        to_email: str,
        workspace_name: str,
        inviter_name: str,
        invite_link: str,
        expires_hours: int,
    ) -> str:
        subject = f"Convite para o workspace {workspace_name} — Finance OS"
        text = (
            f"Olá,\n\n"
            f"{inviter_name} convidou você para participar do workspace "
            f"\"{workspace_name}\" no Finance OS.\n\n"
            f"Acesse o link abaixo para aceitar o convite (válido por {expires_hours} horas):\n\n"
            f"{invite_link}\n\n"
            "Se você não esperava este convite, pode ignorar este e-mail com segurança.\n\n"
            "Finance OS"
        )
        message = self._build_message(to_email, subject, text)
        return self._deliver(message, purpose="workspace_invite")

    def _build_message(self, to_email: str, subject: str, body: str) -> EmailMessage:
        from_email = self.settings.smtp_from_email or "no-reply@financepix.local"
        message = EmailMessage()
        message["From"] = formataddr(
            (self.settings.smtp_from_name, from_email)
        )
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body)
        return message

    def _deliver(self, message: EmailMessage, *, purpose: str) -> str:
        mode = self.require_available()
        recipient = str(message["To"])
        if mode == "dev_outbox":
            outbox = Path(self.settings.storage_dir) / "outbox"
            outbox.mkdir(parents=True, exist_ok=True)
            path = outbox / f"{uuid4().hex}.eml"
            path.write_bytes(message.as_bytes())
            logger.info(
                "E-mail gravado no outbox de desenvolvimento",
                extra={
                    "context": {
                        "purpose": purpose,
                        "delivery_mode": "dev_outbox",
                        "recipient": recipient,
                        "file": path.name,
                    }
                },
            )
            return "dev_outbox"

        try:
            self._send_smtp(message)
        except EmailDeliveryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Falha ao enviar e-mail por SMTP",
                extra={
                    "context": {
                        "purpose": purpose,
                        "delivery_mode": "smtp",
                        "error_type": type(exc).__name__,
                    }
                },
            )
            raise EmailDeliveryError(
                "Não foi possível enviar o e-mail. Tente novamente mais tarde."
            ) from exc
        logger.info(
            "E-mail enviado por SMTP",
            extra={
                "context": {
                    "purpose": purpose,
                    "delivery_mode": "smtp",
                    "recipient": recipient,
                }
            },
        )
        return "smtp"

    def _send_smtp(self, message: EmailMessage) -> None:
        s = self.settings
        host = s.smtp_host or ""
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context
            )
        else:
            client = smtplib.SMTP(
                host, s.smtp_port, timeout=s.smtp_timeout_seconds
            )
        try:
            client.ehlo()
            if s.smtp_security == "starttls":
                client.starttls(context=context)
                client.ehlo()
            if s.smtp_username:
                client.login(s.smtp_username, s.smtp_password or "")
            client.send_message(message)
            try:
                client.quit()
            except Exception:  # noqa: BLE001
                client.close()
        except Exception:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
            raise

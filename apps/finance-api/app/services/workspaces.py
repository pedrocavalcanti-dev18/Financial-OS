"""Serviço de Workspaces (pessoais e empresariais), membros, convites e auditoria (Ordem 033)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as time_cls, timedelta
from hashlib import sha256
import secrets
import string
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import Settings
from app.core.errors import AppError, ForbiddenError
from app.core.logging import get_logger
from app.core.rate_limit import RateLimiter
from app.core.security import utcnow
from app.models import (
    AppUser,
    AuditLog,
    UserSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)
from app.services.audit import record_audit
from app.services.email import EmailDeliveryError, EmailService, EmailUnavailableError

logger = get_logger(__name__)

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_FINANCIAL_AUDIT_PREFIXES = (
    "document.",
    "financial_entry.",
    "entry.",
    "debt.",
    "export.",
    "spreadsheet.",
)
DEFAULT_ACCESS_SCHEDULE: dict[str, Any] = {
    "enabled": False,
    "start_time": "08:00",
    "end_time": "18:00",
    "intervals": [{"start_time": "08:00", "end_time": "18:00"}],
    "timezone": "America/Recife",
    "allowed_days": [0, 1, 2, 3, 4, 5, 6],
}


_WEEKDAY_FULL_PT = (
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
)
_WEEKDAY_SHORT_PT = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")


def _parse_hhmm(raw: str) -> time_cls:
    cleaned = raw.strip()
    upper = cleaned.upper()
    if "AM" in upper or "PM" in upper:
        raise AppError(
            400,
            "INVALID_SCHEDULE_TIME",
            "Use exclusivamente o formato 24 horas (HH:MM, ex.: 08:00, 13:30, 18:00)",
        )
    parts = cleaned.split(":")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise AppError(400, "INVALID_SCHEDULE_TIME", "Horário deve estar no formato 24h HH:MM")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        return time_cls(hour, minute)
    except ValueError as exc:
        raise AppError(400, "INVALID_SCHEDULE_TIME", "Horário inválido (use 24h HH:MM)") from exc


def _format_hhmm(value: time_cls) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def _normalize_intervals(raw: dict[str, Any]) -> list[dict[str, str]]:
    raw_intervals = raw.get("intervals")
    if raw_intervals is None:
        raw_intervals = [
            {
                "start_time": str(raw.get("start_time") or "08:00"),
                "end_time": str(raw.get("end_time") or "18:00"),
            }
        ]
    if not isinstance(raw_intervals, list) or len(raw_intervals) == 0:
        raise AppError(
            400,
            "INVALID_SCHEDULE_INTERVALS",
            "Configure pelo menos um intervalo de horário válido.",
        )

    parsed_pairs: list[tuple[time_cls, time_cls]] = []
    seen: set[tuple[time_cls, time_cls]] = set()
    for item in raw_intervals:
        if not isinstance(item, dict):
            raise AppError(
                400,
                "INVALID_SCHEDULE_INTERVALS",
                "Intervalo de horário inválido.",
            )
        start_t = _parse_hhmm(str(item.get("start_time") or ""))
        end_t = _parse_hhmm(str(item.get("end_time") or ""))
        if start_t >= end_t:
            raise AppError(
                400,
                "INVALID_SCHEDULE_INTERVAL",
                (
                    f"O horário inicial ({_format_hhmm(start_t)}) deve ser anterior "
                    f"ao horário final ({_format_hhmm(end_t)})."
                ),
            )
        pair = (start_t, end_t)
        if pair in seen:
            raise AppError(
                400,
                "DUPLICATE_SCHEDULE_INTERVAL",
                (
                    f"Intervalo duplicado: {_format_hhmm(start_t)} às "
                    f"{_format_hhmm(end_t)}."
                ),
            )
        seen.add(pair)
        parsed_pairs.append(pair)

    parsed_pairs.sort(key=lambda p: (p[0], p[1]))
    for idx in range(1, len(parsed_pairs)):
        prev_start, prev_end = parsed_pairs[idx - 1]
        curr_start, curr_end = parsed_pairs[idx]
        if curr_start < prev_end:
            raise AppError(
                400,
                "OVERLAPPING_SCHEDULE_INTERVALS",
                (
                    f"Os intervalos {_format_hhmm(prev_start)}–{_format_hhmm(prev_end)} e "
                    f"{_format_hhmm(curr_start)}–{_format_hhmm(curr_end)} estão sobrepostos."
                ),
            )

    return [
        {"start_time": _format_hhmm(s), "end_time": _format_hhmm(e)}
        for s, e in parsed_pairs
    ]


def normalize_access_schedule(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {
            **DEFAULT_ACCESS_SCHEDULE,
            "intervals": [dict(i) for i in DEFAULT_ACCESS_SCHEDULE["intervals"]],
        }
    enabled = bool(raw.get("enabled", False))
    intervals = _normalize_intervals(raw)
    tz_name = str(raw.get("timezone") or "America/Recife").strip() or "America/Recife"
    try:
        ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise AppError(400, "INVALID_TIMEZONE", f"Fuso horário IANA inválido: {tz_name}") from exc
    raw_days = raw.get("allowed_days")
    if raw_days is None:
        allowed_days = [0, 1, 2, 3, 4, 5, 6]
    elif isinstance(raw_days, list):
        parsed_days: set[int] = set()
        for d in raw_days:
            if isinstance(d, bool):
                continue
            try:
                day_int = int(d)
            except (TypeError, ValueError):
                continue
            if 0 <= day_int <= 6:
                parsed_days.add(day_int)
        allowed_days = sorted(parsed_days)
    else:
        raise AppError(400, "INVALID_ALLOWED_DAYS", "Dias da semana permitidos inválidos")
    return {
        "enabled": enabled,
        "start_time": intervals[0]["start_time"],
        "end_time": intervals[-1]["end_time"],
        "intervals": intervals,
        "timezone": tz_name,
        "allowed_days": allowed_days,
    }


def _compute_next_allowed_datetime(
    local_dt: datetime,
    intervals: list[tuple[time_cls, time_cls]],
    allowed_days: list[int],
    tz: ZoneInfo,
) -> datetime | None:
    if not allowed_days or not intervals:
        return None
    for offset_days in range(0, 8):
        candidate_date = local_dt.date() + timedelta(days=offset_days)
        if candidate_date.weekday() not in allowed_days:
            continue
        for start_t, _ in intervals:
            candidate_dt = datetime.combine(candidate_date, start_t, tzinfo=tz)
            if candidate_dt > local_dt:
                return candidate_dt
    return None


def _format_days_pt(allowed_days: list[int]) -> str:
    if not allowed_days:
        return "nenhum dia"
    if allowed_days == [0, 1, 2, 3, 4]:
        return "Seg a Sex"
    if allowed_days == [0, 1, 2, 3, 4, 5, 6]:
        return "todos os dias"
    return ", ".join(_WEEKDAY_SHORT_PT[d] for d in allowed_days)


@dataclass
class WorkspaceContext:
    user: AppUser
    session: UserSession
    workspace: Workspace
    membership: WorkspaceMember
    auth_method: str = "bearer"

    @property
    def role(self) -> str:
        return self.membership.role

    @property
    def workspace_id(self) -> UUID:
        return self.workspace.id


def _hash_invite_secret(raw: str) -> str:
    return sha256(raw.encode("utf-8")).hexdigest()


def _normalize_code(raw: str) -> str:
    cleaned = "".join(ch for ch in raw.strip().upper() if ch.isalnum())
    return cleaned


def _generate_invite_code() -> str:
    chars = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(12))
    return f"{chars[0:4]}-{chars[4:8]}-{chars[8:12]}"


def _invitation_status(inv: WorkspaceInvitation, now: datetime) -> str:
    if inv.revoked_at is not None:
        return "revoked"
    if inv.use_count >= inv.max_uses:
        return "accepted" if inv.invite_type == "email" else "exhausted"
    if inv.expires_at <= now:
        return "expired"
    return "pending"


class WorkspaceService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.email_service = EmailService(settings)
        self.rate_limiter = RateLimiter()

    def ensure_personal_workspace(
        self, db: Session, user: AppUser
    ) -> tuple[Workspace, WorkspaceMember]:
        ws = db.scalar(
            select(Workspace).where(
                Workspace.owner_user_id == user.id,
                Workspace.type == "personal",
            )
        )
        if ws is None:
            ws = Workspace(
                id=uuid4(),
                name="Meu espaço pessoal",
                type="personal",
                owner_user_id=user.id,
                settings={},
            )
            db.add(ws)
            db.flush()

        member = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user.id,
            )
        )
        if member is None:
            member = WorkspaceMember(
                id=uuid4(),
                workspace_id=ws.id,
                user_id=user.id,
                role="owner",
            )
            db.add(member)
            db.flush()
        elif member.removed_at is not None:
            member.removed_at = None
            member.role = "owner"
            db.flush()

        if user.active_workspace_id is None:
            user.active_workspace_id = ws.id
            db.flush()
        return ws, member

    def resolve_workspace_context(
        self,
        db: Session,
        *,
        user: AppUser,
        session: UserSession,
        auth_method: str,
        requested_workspace_id: UUID | None = None,
    ) -> WorkspaceContext:
        if requested_workspace_id is not None:
            row = db.execute(
                select(Workspace, WorkspaceMember)
                .join(
                    WorkspaceMember,
                    WorkspaceMember.workspace_id == Workspace.id,
                )
                .where(
                    Workspace.id == requested_workspace_id,
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.removed_at.is_(None),
                )
            ).first()
            if row is None:
                raise ForbiddenError(
                    "Você não tem permissão para acessar este workspace"
                )
            ws, member = row
            return WorkspaceContext(
                user=user,
                session=session,
                workspace=ws,
                membership=member,
                auth_method=auth_method,
            )

        if user.active_workspace_id is not None:
            row = db.execute(
                select(Workspace, WorkspaceMember)
                .join(
                    WorkspaceMember,
                    WorkspaceMember.workspace_id == Workspace.id,
                )
                .where(
                    Workspace.id == user.active_workspace_id,
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.removed_at.is_(None),
                )
            ).first()
            if row is not None:
                ws, member = row
                return WorkspaceContext(
                    user=user,
                    session=session,
                    workspace=ws,
                    membership=member,
                    auth_method=auth_method,
                )

        ws, member = self.ensure_personal_workspace(db, user)
        user.active_workspace_id = ws.id
        db.commit()
        return WorkspaceContext(
            user=user,
            session=session,
            workspace=ws,
            membership=member,
            auth_method=auth_method,
        )

    def _serialize_workspace(
        self,
        db: Session,
        ws: Workspace,
        member: WorkspaceMember,
        active_workspace_id: UUID | None,
    ) -> dict[str, Any]:
        count = int(
            db.scalar(
                select(func.count())
                .select_from(WorkspaceMember)
                .where(
                    WorkspaceMember.workspace_id == ws.id,
                    WorkspaceMember.removed_at.is_(None),
                )
            )
            or 1
        )
        return {
            "id": ws.id,
            "name": ws.name,
            "type": ws.type,
            "owner_user_id": ws.owner_user_id,
            "role": member.role,
            "member_count": count,
            "is_active_workspace": active_workspace_id == ws.id,
            "settings": ws.settings or {},
            "financial_access": self.evaluate_financial_access(ws, member),
            "created_at": ws.created_at,
        }

    def list_user_workspaces(
        self, db: Session, *, user: AppUser
    ) -> list[dict[str, Any]]:
        self.ensure_personal_workspace(db, user)
        db.commit()
        rows = db.execute(
            select(Workspace, WorkspaceMember)
            .join(
                WorkspaceMember,
                WorkspaceMember.workspace_id == Workspace.id,
            )
            .where(
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.removed_at.is_(None),
            )
            .order_by(Workspace.type.desc(), Workspace.created_at.asc())
        ).all()
        return [
            self._serialize_workspace(db, ws, m, user.active_workspace_id)
            for ws, m in rows
        ]

    def create_business_workspace(
        self,
        db: Session,
        *,
        user: AppUser,
        name: str,
        settings_payload: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        cleaned_name = name.strip()
        if len(cleaned_name) < 2:
            raise AppError(400, "INVALID_WORKSPACE_NAME", "Nome do workspace inválido")
        ws = Workspace(
            id=uuid4(),
            name=cleaned_name,
            type="business",
            owner_user_id=user.id,
            settings=settings_payload or {},
        )
        db.add(ws)
        db.flush()

        member = WorkspaceMember(
            id=uuid4(),
            workspace_id=ws.id,
            user_id=user.id,
            role="owner",
        )
        db.add(member)
        user.active_workspace_id = ws.id
        record_audit(
            db,
            action="workspace.created",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws.id,
            entity_type="workspace",
            entity_id=str(ws.id),
            metadata={"name": cleaned_name, "type": "business"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(ws)
        return self._serialize_workspace(db, ws, member, user.active_workspace_id)

    def switch_active_workspace(
        self, db: Session, *, user: AppUser, workspace_id: UUID
    ) -> dict[str, Any]:
        row = db.execute(
            select(Workspace, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(
                Workspace.id == workspace_id,
                WorkspaceMember.user_id == user.id,
                WorkspaceMember.removed_at.is_(None),
            )
        ).first()
        if row is None:
            raise ForbiddenError("Você não pertence a este workspace")
        ws, member = row
        user.active_workspace_id = ws.id
        db.commit()
        return self._serialize_workspace(db, ws, member, user.active_workspace_id)

    def evaluate_financial_access(
        self,
        ws: Workspace,
        member: WorkspaceMember,
        *,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Avalia (em fonte única de verdade no backend) se o acesso financeiro está liberado."""
        if ws.type != "business" or member.role == "owner":
            return {
                "allowed": True,
                "enforced": False,
                "reason": None,
                "next_allowed_at": None,
                "next_allowed_label": None,
            }
        raw_settings = ws.settings or {}
        raw_schedule = raw_settings.get("access_schedule")
        if not isinstance(raw_schedule, dict) or not raw_schedule.get("enabled"):
            return {
                "allowed": True,
                "enforced": False,
                "reason": None,
                "next_allowed_at": None,
                "next_allowed_label": None,
            }
        schedule = normalize_access_schedule(raw_schedule)
        tz = ZoneInfo(schedule["timezone"])
        current_utc = now_utc or utcnow()
        local_dt = current_utc.astimezone(tz)
        now_t = local_dt.time()
        allowed_days: list[int] = schedule["allowed_days"]
        parsed_intervals = [
            (_parse_hhmm(item["start_time"]), _parse_hhmm(item["end_time"]))
            for item in schedule["intervals"]
        ]

        allowed = (local_dt.weekday() in allowed_days) and any(
            start_t <= now_t <= end_t for start_t, end_t in parsed_intervals
        )

        if allowed:
            return {
                "allowed": True,
                "enforced": True,
                "reason": None,
                "next_allowed_at": None,
                "next_allowed_label": None,
            }

        next_dt = _compute_next_allowed_datetime(
            local_dt, parsed_intervals, allowed_days, tz
        )
        next_label: str | None = None
        if next_dt is not None:
            weekday_label = _WEEKDAY_FULL_PT[next_dt.weekday()].lower()
            next_label = f"{weekday_label}, às {next_dt.strftime('%H:%M')}"

        reason = (
            f"O acesso está bloqueado neste momento. Próximo acesso: {next_label}."
            if next_label
            else "O acesso está bloqueado neste momento."
        )

        return {
            "allowed": False,
            "enforced": True,
            "reason": reason,
            "next_allowed_at": next_dt,
            "next_allowed_label": next_label,
        }

    def enforce_financial_access_schedule(
        self,
        ws_ctx: WorkspaceContext,
        *,
        now_utc: datetime | None = None,
    ) -> None:
        """Bloqueia acesso financeiro de membros comuns fora da janela de horário configurada."""
        status = self.evaluate_financial_access(
            ws_ctx.workspace, ws_ctx.membership, now_utc=now_utc
        )
        if not status["allowed"]:
            details: dict[str, Any] = {}
            if status["next_allowed_at"] is not None:
                details["next_allowed_at"] = status["next_allowed_at"].isoformat()
            if status["next_allowed_label"] is not None:
                details["next_allowed_label"] = status["next_allowed_label"]
            raise AppError(
                403,
                "OUTSIDE_ACCESS_HOURS",
                status["reason"] or "Acesso financeiro bloqueado fora do horário permitido.",
                details=details or None,
            )

    def update_workspace(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        name: str | None = None,
        settings_payload: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        ws = ws_ctx.workspace
        changes: dict[str, Any] = {}
        if name is not None:
            cleaned = name.strip()
            if len(cleaned) < 2:
                raise AppError(400, "INVALID_WORKSPACE_NAME", "Nome do workspace inválido")
            if cleaned != ws.name:
                changes["name"] = {"before": ws.name, "after": cleaned}
                ws.name = cleaned
        if settings_payload is not None:
            merged = dict(ws.settings or {})
            prev_schedule = merged.get("access_schedule")
            for key, val in settings_payload.items():
                if key == "access_schedule":
                    normalized = normalize_access_schedule(val)
                    merged["access_schedule"] = normalized
                    if normalized != prev_schedule:
                        changes["access_schedule"] = {
                            "before": prev_schedule or DEFAULT_ACCESS_SCHEDULE,
                            "after": normalized,
                        }
                else:
                    merged[key] = val
            if "access_schedule" not in changes:
                changes["settings"] = {"updated_keys": sorted(settings_payload.keys())}
            ws.settings = merged
            flag_modified(ws, "settings")
        if changes:
            ws.updated_at = utcnow()
            record_audit(
                db,
                action="workspace.updated",
                actor_user_id=ws_ctx.user.id,
                actor_email=ws_ctx.user.email,
                actor_name=ws_ctx.user.name,
                workspace_id=ws.id,
                entity_type="workspace",
                entity_id=str(ws.id),
                metadata={"changes": changes},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(ws)
        return self._serialize_workspace(
            db, ws, ws_ctx.membership, ws_ctx.user.active_workspace_id
        )

    def list_members(
        self, db: Session, *, ws_ctx: WorkspaceContext
    ) -> list[dict[str, Any]]:
        rows = db.execute(
            select(WorkspaceMember, AppUser)
            .join(AppUser, AppUser.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == ws_ctx.workspace_id,
                WorkspaceMember.removed_at.is_(None),
            )
            .order_by(WorkspaceMember.role.desc(), WorkspaceMember.joined_at.asc())
        ).all()
        return [
            {
                "id": m.id,
                "workspace_id": m.workspace_id,
                "user_id": u.id,
                "name": u.name,
                "email": u.email,
                "role": m.role,
                "joined_at": m.joined_at,
            }
            for m, u in rows
        ]

    def remove_member(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        target_user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if ws_ctx.workspace.type == "personal":
            raise AppError(
                400,
                "PERSONAL_WORKSPACE_IMMUTABLE",
                "Não é possível remover membros do workspace pessoal",
            )
        target_member = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws_ctx.workspace_id,
                WorkspaceMember.user_id == target_user_id,
                WorkspaceMember.removed_at.is_(None),
            )
        )
        if target_member is None:
            raise AppError(404, "MEMBER_NOT_FOUND", "Membro não encontrado neste workspace")

        if target_member.role == "owner":
            owners_count = int(
                db.scalar(
                    select(func.count())
                    .select_from(WorkspaceMember)
                    .where(
                        WorkspaceMember.workspace_id == ws_ctx.workspace_id,
                        WorkspaceMember.role == "owner",
                        WorkspaceMember.removed_at.is_(None),
                    )
                )
                or 0
            )
            if owners_count <= 1:
                raise AppError(
                    409,
                    "LAST_OWNER_PROTECTED",
                    "Não é possível remover o último Dono sem transferir a propriedade",
                )

        target_user = db.get(AppUser, target_user_id)
        target_member.removed_at = utcnow()
        if target_user is not None and target_user.active_workspace_id == ws_ctx.workspace_id:
            personal_ws, _ = self.ensure_personal_workspace(db, target_user)
            target_user.active_workspace_id = personal_ws.id

        record_audit(
            db,
            action="workspace.member_removed",
            actor_user_id=ws_ctx.user.id,
            actor_email=ws_ctx.user.email,
            actor_name=ws_ctx.user.name,
            workspace_id=ws_ctx.workspace_id,
            entity_type="workspace_member",
            entity_id=str(target_user_id),
            metadata={
                "removed_user_email": target_user.email if target_user else None,
                "removed_user_name": target_user.name if target_user else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()

    def transfer_ownership(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        new_owner_user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        if ws_ctx.workspace.type == "personal":
            raise AppError(
                400,
                "PERSONAL_WORKSPACE_IMMUTABLE",
                "Não é possível transferir propriedade de um workspace pessoal",
            )
        if new_owner_user_id == ws_ctx.user.id:
            raise AppError(400, "SAME_OWNER", "Você já é o proprietário deste workspace")

        target_member = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws_ctx.workspace_id,
                WorkspaceMember.user_id == new_owner_user_id,
                WorkspaceMember.removed_at.is_(None),
            )
        )
        if target_member is None:
            raise AppError(
                404,
                "MEMBER_NOT_FOUND",
                "O novo proprietário precisa ser um membro ativo do workspace",
            )

        target_user = db.get(AppUser, new_owner_user_id)
        ws_ctx.membership.role = "member"
        target_member.role = "owner"
        ws_ctx.workspace.owner_user_id = new_owner_user_id
        ws_ctx.workspace.updated_at = utcnow()

        record_audit(
            db,
            action="workspace.ownership_transferred",
            actor_user_id=ws_ctx.user.id,
            actor_email=ws_ctx.user.email,
            actor_name=ws_ctx.user.name,
            workspace_id=ws_ctx.workspace_id,
            entity_type="workspace",
            entity_id=str(ws_ctx.workspace_id),
            metadata={
                "previous_owner_id": str(ws_ctx.user.id),
                "new_owner_id": str(new_owner_user_id),
                "new_owner_email": target_user.email if target_user else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        return self._serialize_workspace(
            db, ws_ctx.workspace, ws_ctx.membership, ws_ctx.user.active_workspace_id
        )

    def leave_workspace(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Permite que um membro convidado saia voluntariamente de um workspace empresarial."""
        if ws_ctx.workspace.type == "personal":
            raise AppError(
                400,
                "PERSONAL_WORKSPACE_CANNOT_LEAVE",
                "Não é possível sair do seu workspace pessoal",
            )
        if ws_ctx.role == "owner" or ws_ctx.workspace.owner_user_id == ws_ctx.user.id:
            raise AppError(
                403,
                "OWNER_CANNOT_LEAVE",
                "O Dono não pode sair do grupo empresarial. Transfira a propriedade antes.",
            )

        membership = db.scalar(
            select(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == ws_ctx.workspace_id,
                WorkspaceMember.user_id == ws_ctx.user.id,
                WorkspaceMember.removed_at.is_(None),
            )
            .with_for_update()
        )
        if membership is None:
            raise AppError(
                404,
                "MEMBER_NOT_FOUND",
                "Você não possui uma associação ativa neste workspace",
            )

        try:
            left_workspace_name = ws_ctx.workspace.name
            membership.removed_at = utcnow()
            personal_ws, personal_member = self.ensure_personal_workspace(
                db, ws_ctx.user
            )
            ws_ctx.user.active_workspace_id = personal_ws.id
            db.flush()

            record_audit(
                db,
                action="workspace.member.left",
                actor_user_id=ws_ctx.user.id,
                actor_email=ws_ctx.user.email,
                actor_name=ws_ctx.user.name,
                workspace_id=ws_ctx.workspace_id,
                entity_type="workspace_member",
                entity_id=str(ws_ctx.user.id),
                metadata={
                    "workspace_name": left_workspace_name,
                    "member_email": ws_ctx.user.email,
                    "member_name": ws_ctx.user.name,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(personal_ws)
            db.refresh(personal_member)
            return {
                "workspace": self._serialize_workspace(
                    db,
                    personal_ws,
                    personal_member,
                    ws_ctx.user.active_workspace_id,
                ),
                "message": f"Você saiu do grupo {left_workspace_name}.",
            }
        except Exception:
            db.rollback()
            raise

    # ------------------------------------------------------------------ #
    # Convites por e-mail e por código
    # ------------------------------------------------------------------ #
    def _serialize_invitation(
        self, inv: WorkspaceInvitation, now: datetime
    ) -> dict[str, Any]:
        return {
            "id": inv.id,
            "workspace_id": inv.workspace_id,
            "invite_type": inv.invite_type,
            "invited_email": inv.invited_email,
            "code_hint": inv.code_hint,
            "status": _invitation_status(inv, now),
            "max_uses": inv.max_uses,
            "use_count": inv.use_count,
            "expires_at": inv.expires_at,
            "accepted_at": inv.accepted_at,
            "revoked_at": inv.revoked_at,
            "created_at": inv.created_at,
            "created_by_name": inv.creator.name if inv.creator else None,
        }

    def create_email_invite(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        email: str,
        expires_hours: int = 72,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        if ws_ctx.workspace.type == "personal":
            raise AppError(
                400,
                "PERSONAL_WORKSPACE_NO_INVITES",
                "Workspaces pessoais são privados e não aceitam convites",
            )
        normalized_email = email.strip().lower()
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_invite_secret(raw_token)
        now = utcnow()
        expires_at = now + timedelta(hours=expires_hours)

        inv = WorkspaceInvitation(
            id=uuid4(),
            workspace_id=ws_ctx.workspace_id,
            invite_type="email",
            invited_email=normalized_email,
            token_hash=token_hash,
            code_hint=None,
            created_by_user_id=ws_ctx.user.id,
            max_uses=1,
            use_count=0,
            expires_at=expires_at,
        )
        db.add(inv)

        base = self.settings.public_base_url.rstrip("/")
        invite_link = f"{base}/invite?token={quote(raw_token)}"
        email_sent = False
        if self.email_service.available:
            try:
                self.email_service.send_workspace_invite(
                    to_email=normalized_email,
                    workspace_name=ws_ctx.workspace.name,
                    inviter_name=ws_ctx.user.name,
                    invite_link=invite_link,
                    expires_hours=expires_hours,
                )
                email_sent = True
            except (EmailUnavailableError, EmailDeliveryError):
                email_sent = False

        record_audit(
            db,
            action="workspace.invite_email_created",
            actor_user_id=ws_ctx.user.id,
            actor_email=ws_ctx.user.email,
            actor_name=ws_ctx.user.name,
            workspace_id=ws_ctx.workspace_id,
            entity_type="workspace_invitation",
            entity_id=str(inv.id),
            metadata={
                "invited_email": normalized_email,
                "expires_hours": expires_hours,
                "email_sent": email_sent,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(inv)
        payload = self._serialize_invitation(inv, now)
        payload["invite_link"] = invite_link
        payload["invite_code"] = None
        payload["email_sent"] = email_sent
        return payload

    def create_code_invite(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        max_uses: int = 10,
        expires_minutes: int = 15,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        if ws_ctx.workspace.type == "personal":
            raise AppError(
                400,
                "PERSONAL_WORKSPACE_NO_INVITES",
                "Workspaces pessoais são privados e não aceitam convites",
            )
        if expires_minutes < 1 or expires_minutes > 15:
            raise AppError(
                400,
                "INVALID_INVITE_EXPIRATION",
                "A validade máxima do código de convite é de 15 minutos",
            )
        raw_code = _generate_invite_code()
        normalized = _normalize_code(raw_code)
        token_hash = _hash_invite_secret(normalized)
        now = utcnow()
        expires_at = now + timedelta(minutes=expires_minutes)

        inv = WorkspaceInvitation(
            id=uuid4(),
            workspace_id=ws_ctx.workspace_id,
            invite_type="code",
            invited_email=None,
            token_hash=token_hash,
            code_hint=f"****-{raw_code[-4:]}",
            created_by_user_id=ws_ctx.user.id,
            max_uses=max_uses,
            use_count=0,
            expires_at=expires_at,
        )
        db.add(inv)
        record_audit(
            db,
            action="workspace.invite_code_created",
            actor_user_id=ws_ctx.user.id,
            actor_email=ws_ctx.user.email,
            actor_name=ws_ctx.user.name,
            workspace_id=ws_ctx.workspace_id,
            entity_type="workspace_invitation",
            entity_id=str(inv.id),
            metadata={"max_uses": max_uses, "expires_minutes": expires_minutes},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(inv)
        payload = self._serialize_invitation(inv, now)
        payload["invite_code"] = raw_code
        payload["invite_link"] = None
        payload["email_sent"] = False
        return payload

    def list_invitations(
        self, db: Session, *, ws_ctx: WorkspaceContext
    ) -> list[dict[str, Any]]:
        now = utcnow()
        rows = list(
            db.scalars(
                select(WorkspaceInvitation)
                .where(
                    WorkspaceInvitation.workspace_id == ws_ctx.workspace_id,
                    WorkspaceInvitation.revoked_at.is_(None),
                )
                .order_by(WorkspaceInvitation.created_at.desc())
            ).all()
        )
        visible: list[dict[str, Any]] = []
        for inv in rows:
            st = _invitation_status(inv, now)
            # Ordem 034: mostrar somente convites pendentes ou aceitos
            if st == "pending" or inv.use_count > 0:
                serialized = self._serialize_invitation(inv, now)
                if inv.use_count > 0 and st in ("expired", "exhausted"):
                    serialized["status"] = "accepted"
                visible.append(serialized)
        return visible

    def revoke_invitation(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        invitation_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        inv = db.scalar(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.id == invitation_id,
                WorkspaceInvitation.workspace_id == ws_ctx.workspace_id,
            )
        )
        if inv is None:
            raise AppError(404, "INVITE_NOT_FOUND", "Convite não encontrado")
        now = utcnow()
        if inv.revoked_at is None:
            inv.revoked_at = now
            inv.revoked_by_user_id = ws_ctx.user.id
            record_audit(
                db,
                action="workspace.invite_revoked",
                actor_user_id=ws_ctx.user.id,
                actor_email=ws_ctx.user.email,
                actor_name=ws_ctx.user.name,
                workspace_id=ws_ctx.workspace_id,
                entity_type="workspace_invitation",
                entity_id=str(inv.id),
                metadata={"invite_type": inv.invite_type},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(inv)
        return self._serialize_invitation(inv, now)

    def accept_invitation(
        self,
        db: Session,
        *,
        user: AppUser,
        token_or_code: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        # Rate limit contra força bruta de códigos/tokens de convite
        self.rate_limiter.enforce(
            f"invite:ip:{ip_address or 'unknown'}",
            limit=15,
            window_seconds=300,
            message="Muitas tentativas de convite. Aguarde alguns minutos.",
        )
        self.rate_limiter.enforce(
            f"invite:user:{user.id}",
            limit=10,
            window_seconds=300,
            message="Muitas tentativas de convite. Aguarde alguns minutos.",
        )

        raw = token_or_code.strip()
        candidate_hashes = [_hash_invite_secret(raw)]
        normalized_code = _normalize_code(raw)
        if normalized_code and normalized_code != raw:
            candidate_hashes.append(_hash_invite_secret(normalized_code))

        inv = db.scalar(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.token_hash.in_(candidate_hashes)
            )
        )
        now = utcnow()
        if (
            inv is None
            or inv.revoked_at is not None
            or inv.expires_at <= now
            or inv.use_count >= inv.max_uses
        ):
            raise AppError(400, "INVITE_INVALID", "Convite inválido ou expirado")

        if (
            inv.invite_type == "email"
            and inv.invited_email
            and inv.invited_email.lower() != user.email.lower()
        ):
            raise AppError(
                403,
                "INVITE_EMAIL_MISMATCH",
                "Este convite foi enviado para outro endereço de e-mail",
            )

        ws = db.get(Workspace, inv.workspace_id)
        if ws is None:
            raise AppError(400, "INVITE_INVALID", "Convite inválido ou expirado")

        member = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.user_id == user.id,
            )
        )
        if member is None:
            member = WorkspaceMember(
                id=uuid4(),
                workspace_id=ws.id,
                user_id=user.id,
                role="member",
                joined_at=now,
            )
            db.add(member)
        elif member.removed_at is not None:
            member.removed_at = None
            member.role = "member"
            member.joined_at = now

        inv.use_count += 1
        inv.accepted_at = now
        inv.accepted_by_user_id = user.id
        user.active_workspace_id = ws.id

        record_audit(
            db,
            action="workspace.member_joined",
            actor_user_id=user.id,
            actor_email=user.email,
            actor_name=user.name,
            workspace_id=ws.id,
            entity_type="workspace_member",
            entity_id=str(user.id),
            metadata={"invite_type": inv.invite_type, "invitation_id": str(inv.id)},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        return self._serialize_workspace(db, ws, member, user.active_workspace_id)

    # ------------------------------------------------------------------ #
    # Consulta de auditoria do workspace (todos os membros)
    # ------------------------------------------------------------------ #
    def list_audit_logs(
        self,
        db: Session,
        *,
        ws_ctx: WorkspaceContext,
        actor_user_id: UUID | None = None,
        action: str | None = None,
        entity_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        financial_only: bool = True,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = select(AuditLog).where(
            AuditLog.workspace_id == ws_ctx.workspace_id
        )
        if actor_user_id is not None:
            query = query.where(AuditLog.actor_user_id == actor_user_id)
        if action:
            query = query.where(AuditLog.action == action.strip())
        if entity_type:
            query = query.where(AuditLog.entity_type == entity_type.strip())
        if date_from is not None:
            query = query.where(AuditLog.created_at >= date_from)
        if date_to is not None:
            query = query.where(AuditLog.created_at <= date_to)

        if financial_only:
            query = query.where(
                or_(*(AuditLog.action.like(f"{p}%") for p in _FINANCIAL_AUDIT_PREFIXES))
            )

        rows = list(
            db.scalars(
                query.order_by(AuditLog.created_at.desc())
                .offset(offset)
                .limit(min(limit, 200))
            ).all()
        )

        items: list[dict[str, Any]] = []
        for row in rows:
            meta = row.metadata_ if isinstance(row.metadata_, dict) else {}
            ref = (
                meta.get("original_filename")
                or meta.get("filename")
                or meta.get("name")
                or meta.get("debt_name")
                or row.entity_id
            )
            items.append(
                {
                    "id": row.id,
                    "workspace_id": row.workspace_id,
                    "actor_user_id": row.actor_user_id,
                    "actor_name": row.actor_name or row.actor_email,
                    "actor_email": row.actor_email,
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "entity_reference": str(ref) if ref else None,
                    "result": row.result,
                    "metadata": row.metadata_,
                    "ip_address": row.ip_address,
                    "created_at": row.created_at,
                }
            )
        return items

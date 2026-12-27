"use client";

import * as React from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import {
  Building2,
  Check,
  Clock,
  Copy,
  KeyRound,
  LogOut,
  Mail,
  Plus,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useWorkspace } from "@/components/workspace-provider";
import {
  acceptWorkspaceInvitation,
  createWorkspace,
  createWorkspaceInviteCode,
  inviteWorkspaceMemberByEmail,
  leaveCurrentWorkspace,
  listWorkspaceAudit,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  removeWorkspaceMember,
  revokeWorkspaceInvitation,
  setActiveWorkspaceHeader,
  transferWorkspaceOwnership,
  updateCurrentWorkspace,
  type WorkspaceAuditItem,
  type WorkspaceInvitationItem,
  type WorkspaceMemberItem,
} from "@/lib/finance-api";

interface ScheduleInterval {
  start_time: string;
  end_time: string;
}

interface AccessScheduleConfig {
  enabled: boolean;
  intervals: ScheduleInterval[];
  timezone: string;
  allowed_days: number[];
}

const DEFAULT_SCHEDULE: AccessScheduleConfig = {
  enabled: false,
  intervals: [{ start_time: "08:00", end_time: "18:00" }],
  timezone: "America/Recife",
  allowed_days: [0, 1, 2, 3, 4, 5, 6],
};

const WEEK_DAYS = [
  { id: 0, label: "Seg" },
  { id: 1, label: "Ter" },
  { id: 2, label: "Qua" },
  { id: 3, label: "Qui" },
  { id: 4, label: "Sex" },
  { id: 5, label: "Sáb" },
  { id: 6, label: "Dom" },
];

const TIMEZONE_OPTIONS = [
  "America/Recife",
  "America/Sao_Paulo",
  "America/Manaus",
  "America/Fortaleza",
  "America/Bahia",
  "America/Belem",
  "America/Cuiaba",
  "America/Rio_Branco",
  "UTC",
];

const INVITE_STATUS_LABELS: Record<string, string> = {
  pending: "PENDENTE",
  accepted: "ACEITO",
  revoked: "CANCELADO",
  expired: "EXPIRADO",
  exhausted: "ACEITO",
};

const AUDIT_ACTION_LABELS: Record<string, string> = {
  "document.uploaded": "Enviou comprovante",
  "document.deleted": "Apagou comprovante",
  "document.confirmed": "Confirmou comprovante",
  "document.confirmation_blocked": "Confirmação bloqueada (duplicidade)",
  "document.processed": "Processou OCR do comprovante",
  "document.reprocessed": "Reprocessou OCR do comprovante",
  "document.processing_failed": "Falha no OCR do comprovante",
  "document.review_updated": "Editou revisão do comprovante",
  "financial_entry.created": "Criou lançamento financeiro",
  "financial_entry.updated": "Alterou lançamento financeiro",
  "financial_entry.deleted": "Apagou lançamento financeiro",
  "entry.exported": "Lançou comprovante na planilha",
  "entry.export_failed": "Falha ao lançar comprovante",
  "debt.created": "Cadastrou dívida/parcelamento",
  "debt.updated": "Alterou dívida",
  "debt.cancelled": "Cancelou dívida",
  "debt.installment_paid": "Marcou parcela como paga",
};

const INPUT_CLASS =
  "min-w-0 w-full rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3 py-2 text-sm text-[#1B2A38] placeholder:text-[#718096] outline-none transition-colors focus:border-[#263B4D] focus:bg-white";

function formatRemainingMinutes(expiresIso: string, nowMs: number): string {
  const diffSec = Math.max(
    0,
    Math.floor((new Date(expiresIso).getTime() - nowMs) / 1000)
  );
  if (diffSec <= 0) return "EXPIRADO";
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

const TIME_SLOTS_24H: string[] = [];
for (let h = 0; h < 24; h++) {
  for (let m = 0; m < 60; m += 5) {
    TIME_SLOTS_24H.push(
      `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`
    );
  }
}

function normalizeHHMM(value?: string): string {
  if (!value) return "08:00";
  const parts = value.trim().split(":");
  const h = Number(parts[0]);
  const m = Number(parts[1]);
  if (!Number.isInteger(h) || !Number.isInteger(m) || h < 0 || h > 23 || m < 0 || m > 59) {
    return "08:00";
  }
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function toMinutes(hhmm: string): number {
  const [h, m] = normalizeHHMM(hhmm).split(":").map(Number);
  return h * 60 + m;
}

function validateScheduleIntervals(intervals: ScheduleInterval[]): string | null {
  if (intervals.length === 0) {
    return "Configure pelo menos um intervalo de horário.";
  }
  const normalized = intervals.map((item) => ({
    start: normalizeHHMM(item.start_time),
    end: normalizeHHMM(item.end_time),
  }));
  const seen = new Set<string>();
  for (const item of normalized) {
    if (toMinutes(item.start) >= toMinutes(item.end)) {
      return `O horário inicial (${item.start}) deve ser anterior ao horário final (${item.end}).`;
    }
    const key = `${item.start}-${item.end}`;
    if (seen.has(key)) {
      return `Intervalo duplicado: ${item.start} às ${item.end}.`;
    }
    seen.add(key);
  }
  const sorted = [...normalized].sort((a, b) => toMinutes(a.start) - toMinutes(b.start));
  for (let i = 1; i < sorted.length; i++) {
    const prev = sorted[i - 1];
    const curr = sorted[i];
    if (toMinutes(curr.start) < toMinutes(prev.end)) {
      return `Os intervalos ${prev.start}–${prev.end} e ${curr.start}–${curr.end} estão sobrepostos.`;
    }
  }
  return null;
}

function TimeSlotSelect24({
  id,
  label,
  value,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (next: string) => void;
}) {
  const normalized = normalizeHHMM(value);
  const options = React.useMemo(() => {
    if (TIME_SLOTS_24H.includes(normalized)) return TIME_SLOTS_24H;
    return [...TIME_SLOTS_24H, normalized].sort();
  }, [normalized]);

  return (
    <div className="min-w-0 flex-1">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-[#718096]">
        {label}
      </label>
      <select
        id={id}
        aria-label={label}
        value={normalized}
        onChange={(e) => onChange(e.target.value)}
        className={INPUT_CLASS}
      >
        {options.map((slot) => (
          <option key={slot} value={slot}>
            {slot}
          </option>
        ))}
      </select>
    </div>
  );
}

interface CreatedInviteResult {
  type: "email" | "code";
  value: string;
  invitedEmail?: string | null;
  emailSent?: boolean;
  expiresAt: string;
  maxUses: number;
}

function formatDateTime24(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function formatTime24(iso: string): string {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function GruposPage() {
  const router = useRouter();
  const { user } = useAuth();
  const { activeWorkspace, refreshWorkspaces, switchWorkspace } = useWorkspace();

  const [members, setMembers] = React.useState<WorkspaceMemberItem[]>([]);
  const [invitations, setInvitations] = React.useState<WorkspaceInvitationItem[]>([]);
  const [auditLogs, setAuditLogs] = React.useState<WorkspaceAuditItem[]>([]);
  const [newGroupName, setNewGroupName] = React.useState("");
  const [editName, setEditName] = React.useState("");
  const [inviteEmail, setInviteEmail] = React.useState("");
  const [codeMaxUses, setCodeMaxUses] = React.useState("10");
  const [codeMinutes, setCodeMinutes] = React.useState("15");
  const [joinCode, setJoinCode] = React.useState("");
  const [inviteResult, setInviteResult] = React.useState<CreatedInviteResult | null>(null);
  const [inviteBusy, setInviteBusy] = React.useState(false);
  const [inviteError, setInviteError] = React.useState<string | null>(null);
  const [copiedInvite, setCopiedInvite] = React.useState(false);
  const [leaveModalOpen, setLeaveModalOpen] = React.useState(false);
  const [leavingBusy, setLeavingBusy] = React.useState(false);
  const [leaveError, setLeaveError] = React.useState<string | null>(null);
  const [schedule, setSchedule] = React.useState<AccessScheduleConfig>(DEFAULT_SCHEDULE);
  const [scheduleError, setScheduleError] = React.useState<string | null>(null);
  const [feedback, setFeedback] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [nowMs, setNowMs] = React.useState<number>(() => Date.now());

  const isOwner = activeWorkspace?.role === "owner";
  const isBusiness = activeWorkspace?.type === "business";

  React.useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  React.useEffect(() => {
    if (!leaveModalOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [leaveModalOpen]);

  const loadWorkspaceData = React.useCallback(async () => {
    if (!activeWorkspace) return;
    setEditName(activeWorkspace.name);
    const rawSched = activeWorkspace.settings?.access_schedule as
      | (Partial<AccessScheduleConfig> & { start_time?: string; end_time?: string })
      | undefined;
    const parsedIntervals: ScheduleInterval[] =
      Array.isArray(rawSched?.intervals) && rawSched.intervals.length > 0
        ? rawSched.intervals.map((i) => ({
            start_time: normalizeHHMM(i.start_time),
            end_time: normalizeHHMM(i.end_time),
          }))
        : [
            {
              start_time: normalizeHHMM(rawSched?.start_time || "08:00"),
              end_time: normalizeHHMM(rawSched?.end_time || "18:00"),
            },
          ];
    setSchedule({
      enabled: Boolean(rawSched?.enabled ?? false),
      intervals: parsedIntervals,
      timezone: rawSched?.timezone || "America/Recife",
      allowed_days: Array.isArray(rawSched?.allowed_days)
        ? rawSched.allowed_days
        : [0, 1, 2, 3, 4, 5, 6],
    });
    setScheduleError(null);
    try {
      const m = await listWorkspaceMembers();
      setMembers(m);
      if (activeWorkspace.role === "owner" && activeWorkspace.type === "business") {
        const [inv, logs] = await Promise.all([
          listWorkspaceInvitations(),
          listWorkspaceAudit({ limit: 100 }),
        ]);
        setInvitations(inv);
        setAuditLogs(logs);
      } else {
        setInvitations([]);
        setAuditLogs([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar dados do workspace");
    }
  }, [activeWorkspace]);

  React.useEffect(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newGroupName.trim()) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const created = await createWorkspace(newGroupName.trim());
      setNewGroupName("");
      setFeedback(`Workspace empresarial "${created.name}" criado com sucesso!`);
      await refreshWorkspaces();
      await switchWorkspace(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao criar grupo");
    } finally {
      setBusy(false);
    }
  };

  const handleRename = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await updateCurrentWorkspace({ name: editName.trim() });
      setFeedback("Nome do workspace atualizado com sucesso.");
      await refreshWorkspaces();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao atualizar workspace");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateScheduleIntervals(schedule.intervals);
    if (validationErr) {
      setScheduleError(validationErr);
      return;
    }
    setBusy(true);
    setScheduleError(null);
    setError(null);
    setFeedback(null);
    try {
      const sortedIntervals = [...schedule.intervals].sort(
        (a, b) => toMinutes(a.start_time) - toMinutes(b.start_time)
      );
      await updateCurrentWorkspace({
        settings: {
          ...(activeWorkspace?.settings ?? {}),
          access_schedule: {
            enabled: schedule.enabled,
            intervals: sortedIntervals,
            start_time: sortedIntervals[0].start_time,
            end_time: sortedIntervals[sortedIntervals.length - 1].end_time,
            timezone: schedule.timezone,
            allowed_days: schedule.allowed_days,
          },
        },
      });
      setFeedback("Horário de acesso financeiro atualizado com sucesso.");
      await refreshWorkspaces();
    } catch (err) {
      setScheduleError(
        err instanceof Error ? err.message : "Erro ao salvar horário de acesso"
      );
    } finally {
      setBusy(false);
    }
  };

  const handleAddInterval = () => {
    setScheduleError(null);
    setSchedule((prev) => {
      const last = prev.intervals[prev.intervals.length - 1];
      const lastEndMin = last ? toMinutes(last.end_time) : 8 * 60;
      const nextStartMin = Math.min(23 * 60, Math.ceil((lastEndMin + 60) / 5) * 5);
      const nextEndMin = Math.min(23 * 60 + 55, nextStartMin + 180);
      const startStr = `${String(Math.floor(nextStartMin / 60)).padStart(2, "0")}:${String(
        nextStartMin % 60
      ).padStart(2, "0")}`;
      const endStr = `${String(Math.floor(nextEndMin / 60)).padStart(2, "0")}:${String(
        nextEndMin % 60
      ).padStart(2, "0")}`;
      return {
        ...prev,
        intervals: [...prev.intervals, { start_time: startStr, end_time: endStr }],
      };
    });
  };

  const handleUpdateInterval = (
    index: number,
    field: "start_time" | "end_time",
    value: string
  ) => {
    setScheduleError(null);
    setSchedule((prev) => ({
      ...prev,
      intervals: prev.intervals.map((item, idx) =>
        idx === index ? { ...item, [field]: value } : item
      ),
    }));
  };

  const handleRemoveInterval = (index: number) => {
    setScheduleError(null);
    setSchedule((prev) => {
      if (prev.intervals.length <= 1) return prev;
      return {
        ...prev,
        intervals: prev.intervals.filter((_, idx) => idx !== index),
      };
    });
  };

  const handleInviteEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetEmail = inviteEmail.trim();
    if (!targetEmail || inviteBusy) return;
    setInviteBusy(true);
    setInviteError(null);
    setCopiedInvite(false);
    try {
      const created = await inviteWorkspaceMemberByEmail(targetEmail);
      setInviteEmail("");
      setInviteResult({
        type: "email",
        value: created.invite_link ?? "",
        invitedEmail: created.invited_email ?? targetEmail,
        emailSent: created.email_sent,
        expiresAt: created.expires_at,
        maxUses: created.max_uses,
      });
      await loadWorkspaceData();
    } catch (err) {
      // Preserva o e-mail preenchido para o usuário corrigir sem redigitar
      setInviteError(err instanceof Error ? err.message : "Erro ao enviar convite por e-mail");
    } finally {
      setInviteBusy(false);
    }
  };

  const handleGenerateCode = async () => {
    if (inviteBusy) return;
    const mins = Math.min(15, Math.max(1, Number(codeMinutes) || 15));
    const maxUses = Math.min(500, Math.max(1, Number(codeMaxUses) || 10));
    setInviteBusy(true);
    setInviteError(null);
    setCopiedInvite(false);
    try {
      const created = await createWorkspaceInviteCode(maxUses, mins);
      if (created.invite_code) {
        setInviteResult({
          type: "code",
          value: created.invite_code,
          invitedEmail: null,
          emailSent: false,
          expiresAt: created.expires_at,
          maxUses: created.max_uses,
        });
      }
      await loadWorkspaceData();
    } catch (err) {
      // Preserva os campos preenchidos em caso de erro
      setInviteError(err instanceof Error ? err.message : "Erro ao gerar código de convite");
    } finally {
      setInviteBusy(false);
    }
  };

  const handleCopyInvite = async () => {
    if (!inviteResult?.value) return;
    try {
      await navigator.clipboard.writeText(inviteResult.value);
      setCopiedInvite(true);
      window.setTimeout(() => setCopiedInvite(false), 3000);
    } catch {
      setInviteError("Não foi possível copiar automaticamente. Selecione e copie manualmente.");
    }
  };

  const handleJoinByCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await acceptWorkspaceInvitation(joinCode.trim());
      setJoinCode("");
      setFeedback(res.message);
      await refreshWorkspaces();
      await switchWorkspace(res.workspace.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Código inválido ou expirado");
    } finally {
      setBusy(false);
    }
  };

  const handleLeaveGroup = async () => {
    if (leavingBusy || !isBusiness || isOwner) return;
    setLeavingBusy(true);
    setLeaveError(null);
    try {
      const res = await leaveCurrentWorkspace();
      setActiveWorkspaceHeader(res.workspace.id);
      if (typeof window !== "undefined") {
        window.sessionStorage.setItem("finance_left_group_notice", res.message);
      }
      setLeaveModalOpen(false);
      await refreshWorkspaces();
      router.push("/");
    } catch (err) {
      setLeaveError(
        err instanceof Error ? err.message : "Não foi possível sair do grupo"
      );
    } finally {
      setLeavingBusy(false);
    }
  };

  const toggleDay = (dayId: number) => {
    setSchedule((prev) => {
      const exists = prev.allowed_days.includes(dayId);
      const next = exists
        ? prev.allowed_days.filter((d) => d !== dayId)
        : [...prev.allowed_days, dayId].sort((a, b) => a - b);
      return { ...prev, allowed_days: next };
    });
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 overflow-x-hidden px-4 py-6 sm:px-6">
      <div className="min-w-0">
        <h1 className="text-xl font-bold text-[#1B2A38] sm:text-2xl">
          Grupos Empresariais e Membros
        </h1>
        <p className="mt-1 text-sm text-[#718096]">
          Gerencie seu workspace ativo, crie grupos empresariais ou entre com um código de convite.
        </p>
      </div>

      {feedback && (
        <div className="rounded-xl border border-[#16A36A]/30 bg-[#E8F7F0] px-4 py-3 text-sm font-medium text-[#0F7A4F]">
          {feedback}
        </div>
      )}
      {error && (
        <div className="rounded-xl border border-[#E05265]/30 bg-[#FDECEE] px-4 py-3 text-sm font-medium text-[#B91C32]">
          {error}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <form
          onSubmit={handleCreateGroup}
          className="min-w-0 rounded-2xl border border-[#E1E7EC] bg-white p-5 shadow-sm"
        >
          <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-[#1B2A38]">
            <Building2 className="h-4 w-4 shrink-0" /> Criar Workspace Empresarial
          </h2>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              value={newGroupName}
              onChange={(e) => setNewGroupName(e.target.value)}
              placeholder="Nome da empresa ou grupo"
              className={INPUT_CLASS}
              required
            />
            <button
              type="submit"
              disabled={busy}
              className="w-full shrink-0 rounded-xl bg-[#1B2A38] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#263B4D] disabled:opacity-50 sm:w-auto"
            >
              Criar
            </button>
          </div>
        </form>

        <form
          onSubmit={handleJoinByCode}
          className="min-w-0 rounded-2xl border border-[#E1E7EC] bg-white p-5 shadow-sm"
        >
          <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-[#1B2A38]">
            <KeyRound className="h-4 w-4 shrink-0" /> Entrar com Código de Convite
          </h2>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              value={joinCode}
              onChange={(e) => setJoinCode(e.target.value)}
              placeholder="XXXX-XXXX-XXXX"
              className={`${INPUT_CLASS} uppercase`}
              required
            />
            <button
              type="submit"
              disabled={busy}
              className="w-full shrink-0 rounded-xl bg-[#16A36A] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#0F7A4F] disabled:opacity-50 sm:w-auto"
            >
              Entrar
            </button>
          </div>
        </form>
      </div>

      {activeWorkspace && (
        <div className="min-w-0 space-y-6 rounded-2xl border border-[#E1E7EC] bg-white p-5 shadow-sm">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="min-w-0">
              <h2 className="break-words text-lg font-semibold text-[#1B2A38]">
                Workspace atual: {activeWorkspace.name}
              </h2>
              <p className="mt-0.5 text-xs text-[#718096]">
                Tipo: {isBusiness ? "Empresarial compartilhado" : "Pessoal privado"} · Seu papel:{" "}
                <strong className="text-[#1B2A38]">{isOwner ? "Dono" : "Membro"}</strong>
              </p>
            </div>
            {isOwner && (
              <form
                onSubmit={handleRename}
                className="flex w-full min-w-0 flex-col gap-2 sm:flex-row lg:w-auto lg:max-w-md"
              >
                <input
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  aria-label="Nome do workspace"
                  className={INPUT_CLASS}
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full shrink-0 rounded-xl border border-[#E1E7EC] bg-[#EAF0F3] px-4 py-2 text-sm font-semibold text-[#1B2A38] transition-colors hover:bg-[#F5F7F9] disabled:opacity-50 sm:w-auto"
                >
                  Salvar nome
                </button>
              </form>
            )}
            {isBusiness && !isOwner && (
              <button
                type="button"
                onClick={() => {
                  setLeaveError(null);
                  setLeaveModalOpen(true);
                }}
                className="inline-flex w-full shrink-0 items-center justify-center gap-2 rounded-xl border border-[#E05265]/40 bg-[#FDECEE] px-4 py-2 text-sm font-semibold text-[#B91C32] transition-colors hover:bg-[#FAD4DA] sm:w-auto"
              >
                <LogOut className="h-4 w-4" />
                SAIR DO GRUPO
              </button>
            )}
          </div>

          {/* Membros */}
          <div className="min-w-0">
            <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-[#1B2A38]">
              <Users className="h-4 w-4 shrink-0" /> Membros ({members.length})
            </h3>
            <div className="divide-y divide-[#E1E7EC] rounded-xl border border-[#E1E7EC]">
              {members.map((m) => (
                <div
                  key={m.id}
                  className="flex flex-col gap-3 px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[#1B2A38]">{m.name}</div>
                    <div className="truncate text-xs text-[#718096]">{m.email}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-[#EAF0F3] px-2.5 py-0.5 text-xs font-semibold text-[#1B2A38]">
                      {m.role === "owner" ? "Dono" : "Membro"}
                    </span>
                    {isOwner && isBusiness && m.user_id !== user?.id && (
                      <>
                        <button
                          type="button"
                          onClick={async () => {
                            setBusy(true);
                            try {
                              await transferWorkspaceOwnership(m.user_id);
                              setFeedback(`Propriedade transferida para ${m.name}.`);
                              await refreshWorkspaces();
                              await loadWorkspaceData();
                            } catch (err) {
                              setError(
                                err instanceof Error ? err.message : "Erro ao transferir"
                              );
                            } finally {
                              setBusy(false);
                            }
                          }}
                          className="rounded-lg border border-[#E8AD42] bg-[#FEF6E7] px-2.5 py-1 text-xs font-semibold text-[#9A6700]"
                        >
                          Tornar Dono
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setBusy(true);
                            try {
                              await removeWorkspaceMember(m.user_id);
                              setFeedback(`${m.name} removido do workspace.`);
                              await loadWorkspaceData();
                            } catch (err) {
                              setError(
                                err instanceof Error ? err.message : "Erro ao remover"
                              );
                            } finally {
                              setBusy(false);
                            }
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#E05265]/40 bg-[#FDECEE] px-2.5 py-1 text-xs font-semibold text-[#B91C32]"
                        >
                          <Trash2 className="h-3.5 w-3.5" /> Remover
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Convites (somente Dono em workspace empresarial) */}
          {isOwner && isBusiness && (
            <div className="space-y-4 border-t border-[#E1E7EC] pt-5">
              <div className="grid gap-5 md:grid-cols-2">
                <form onSubmit={handleInviteEmail} className="min-w-0 space-y-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold text-[#1B2A38]">
                    <Mail className="h-4 w-4 shrink-0" /> Convidar por E-mail
                  </h3>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <input
                      type="email"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="colaborador@empresa.com"
                      disabled={inviteBusy}
                      className={INPUT_CLASS}
                      required
                    />
                    <button
                      type="submit"
                      disabled={inviteBusy}
                      className="inline-flex w-full shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[#1B2A38] px-4 py-2 text-sm font-semibold text-white hover:bg-[#263B4D] disabled:opacity-50 sm:w-auto"
                    >
                      <UserPlus className="h-4 w-4" />{" "}
                      {inviteBusy ? "Enviando..." : "Enviar"}
                    </button>
                  </div>
                </form>

                <div className="min-w-0 space-y-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold text-[#1B2A38]">
                    <KeyRound className="h-4 w-4 shrink-0" /> Gerar Código de Convite (máx. 15 min)
                  </h3>
                  <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
                    <div className="min-w-0 flex-1">
                      <label className="mb-1 block text-[11px] text-[#718096]">
                        Limite de usos
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={500}
                        value={codeMaxUses}
                        disabled={inviteBusy}
                        onChange={(e) => setCodeMaxUses(e.target.value)}
                        className={INPUT_CLASS}
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <label className="mb-1 block text-[11px] text-[#718096]">
                        Validade (1 a 15 min)
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={15}
                        value={codeMinutes}
                        disabled={inviteBusy}
                        onChange={(e) => setCodeMinutes(e.target.value)}
                        className={INPUT_CLASS}
                      />
                    </div>
                    <button
                      type="button"
                      disabled={inviteBusy}
                      onClick={() => void handleGenerateCode()}
                      className="col-span-2 w-full self-end rounded-xl bg-[#1B2A38] px-4 py-2 text-sm font-semibold text-white hover:bg-[#263B4D] disabled:opacity-50 sm:w-auto"
                    >
                      {inviteBusy ? "Gerando..." : "Gerar código"}
                    </button>
                  </div>
                </div>
              </div>

              {inviteError && (
                <div
                  role="alert"
                  className="rounded-xl border border-[#E05265]/30 bg-[#FDECEE] px-4 py-3 text-sm font-medium text-[#B91C32]"
                >
                  {inviteError}
                </div>
              )}

              {inviteResult && (
                <div
                  aria-live="polite"
                  className="rounded-2xl border border-[#16A36A]/40 bg-[#E8F7F0] p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2 text-sm font-bold text-[#0F7A4F]">
                        <Check className="h-4 w-4 shrink-0" />
                        <span>
                          {inviteResult.type === "email"
                            ? inviteResult.emailSent
                              ? "Convite criado e enviado por e-mail!"
                              : "Convite por e-mail criado com sucesso!"
                            : "Código de convite gerado com sucesso!"}
                        </span>
                      </div>
                      <div className="text-xs text-[#1B2A38]">
                        {inviteResult.invitedEmail && (
                          <span className="mr-3">
                            E-mail convidado:{" "}
                            <strong>{inviteResult.invitedEmail}</strong>
                          </span>
                        )}
                        <span>
                          Válido até{" "}
                          <strong>{formatTime24(inviteResult.expiresAt)}</strong> ·
                          Limite: <strong>{inviteResult.maxUses}</strong> uso(s)
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setInviteResult(null)}
                      aria-label="Fechar confirmação do convite"
                      className="rounded-lg p-1 text-[#718096] hover:bg-white/70 hover:text-[#1B2A38]"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>

                  {inviteResult.value && (
                    <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                      <code className="min-w-0 flex-1 break-all rounded-xl border border-[#E1E7EC] bg-white px-3 py-2 font-mono text-xs font-semibold text-[#1B2A38]">
                        {inviteResult.value}
                      </code>
                      <button
                        type="button"
                        onClick={() => void handleCopyInvite()}
                        className="inline-flex w-full shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[#16A36A] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#0F7A4F] sm:w-auto"
                      >
                        {copiedInvite ? (
                          <>
                            <Check className="h-3.5 w-3.5" /> Copiado!
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" />{" "}
                            {inviteResult.type === "email"
                              ? "Copiar link"
                              : "Copiar código"}
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Lista limpa de convites (somente PENDENTE e ACEITO) */}
          {isOwner && isBusiness && invitations.length > 0 && (
            <div className="border-t border-[#E1E7EC] pt-5">
              <h3 className="mb-2 text-sm font-semibold text-[#1B2A38]">
                Convites Ativos e Aceitos
              </h3>
              <div className="divide-y divide-[#E1E7EC] rounded-xl border border-[#E1E7EC] text-xs">
                {invitations.map((inv) => {
                  const statusLabel =
                    INVITE_STATUS_LABELS[inv.status] ?? inv.status.toUpperCase();
                  return (
                    <div
                      key={inv.id}
                      className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 space-y-0.5 text-[#1B2A38]">
                        <div className="break-words font-medium">
                          <span className="uppercase">
                            {inv.invite_type === "email" ? "E-mail" : "Código"}
                          </span>{" "}
                          · {inv.invited_email ?? inv.code_hint ?? "—"} · Usos:{" "}
                          {inv.use_count}/{inv.max_uses}
                        </div>
                        <div className="text-[#718096]">
                          Status: <strong>{statusLabel}</strong>
                          {inv.status === "pending" && (
                            <>
                              {" "}
                              · Expira em:{" "}
                              <strong>
                                {formatRemainingMinutes(inv.expires_at, nowMs)}
                              </strong>{" "}
                              ({formatTime24(inv.expires_at)})
                            </>
                          )}
                        </div>
                      </div>
                      {inv.status === "pending" && (
                        <button
                          type="button"
                          onClick={async () => {
                            await revokeWorkspaceInvitation(inv.id);
                            setFeedback("Convite cancelado e removido da listagem.");
                            await loadWorkspaceData();
                          }}
                          className="w-full shrink-0 rounded-lg border border-[#E05265]/40 bg-[#FDECEE] px-3 py-1.5 text-xs font-semibold text-[#B91C32] sm:w-auto"
                        >
                          Cancelar convite
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Controle de Horário de Acesso Financeiro (somente Dono em workspace empresarial) */}
          {isOwner && isBusiness && (
            <form
              onSubmit={handleSaveSchedule}
              className="space-y-4 border-t border-[#E1E7EC] pt-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-[#1B2A38]">
                    <Clock className="h-4 w-4 shrink-0" /> Horário de Acesso Financeiro
                  </h3>
                  <p className="text-xs text-[#718096]">
                    Restringe o acesso de membros comuns aos dados financeiros fora do expediente. O Dono mantém acesso administrativo.
                  </p>
                </div>
                <label className="inline-flex cursor-pointer items-center gap-2 text-sm font-medium text-[#1B2A38]">
                  <input
                    type="checkbox"
                    checked={schedule.enabled}
                    onChange={(e) =>
                      setSchedule((prev) => ({ ...prev, enabled: e.target.checked }))
                    }
                    className="h-4 w-4 rounded border-[#E1E7EC]"
                  />
                  <span>{schedule.enabled ? "Controle ativado" : "Controle desativado"}</span>
                </label>
              </div>

              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#1B2A38]">
                    Intervalos de funcionamento (24h)
                  </span>
                  <button
                    type="button"
                    onClick={handleAddInterval}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#E1E7EC] bg-[#EAF0F3] px-3 py-1.5 text-xs font-semibold text-[#1B2A38] transition-colors hover:bg-[#F5F7F9]"
                  >
                    <Plus className="h-3.5 w-3.5" /> Adicionar intervalo
                  </button>
                </div>

                <div className="space-y-2.5">
                  {schedule.intervals.map((interval, idx) => (
                    <div
                      key={idx}
                      className="flex flex-col gap-2 rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] p-3 sm:flex-row sm:items-end"
                    >
                      <TimeSlotSelect24
                        id={`schedule-start-${idx}`}
                        label="Horário inicial"
                        value={interval.start_time}
                        onChange={(next) =>
                          handleUpdateInterval(idx, "start_time", next)
                        }
                      />
                      <TimeSlotSelect24
                        id={`schedule-end-${idx}`}
                        label="Horário final"
                        value={interval.end_time}
                        onChange={(next) =>
                          handleUpdateInterval(idx, "end_time", next)
                        }
                      />
                      {schedule.intervals.length > 1 && (
                        <button
                          type="button"
                          onClick={() => handleRemoveInterval(idx)}
                          aria-label={`Remover intervalo ${idx + 1}`}
                          className="inline-flex w-full shrink-0 items-center justify-center gap-1 rounded-xl border border-[#E05265]/40 bg-[#FDECEE] px-3 py-2 text-xs font-semibold text-[#B91C32] transition-colors hover:bg-[#FAD4DA] sm:w-auto"
                        >
                          <Trash2 className="h-3.5 w-3.5" /> Remover
                        </button>
                      )}
                    </div>
                  ))}
                </div>

                {scheduleError && (
                  <div
                    role="alert"
                    className="rounded-xl border border-[#E05265]/30 bg-[#FDECEE] px-3.5 py-2.5 text-xs font-medium text-[#B91C32]"
                  >
                    {scheduleError}
                  </div>
                )}

                <div className="max-w-xs">
                  <label className="mb-1 block text-xs font-medium text-[#718096]">
                    Fuso horário (IANA)
                  </label>
                  <select
                    value={schedule.timezone}
                    onChange={(e) =>
                      setSchedule((prev) => ({ ...prev, timezone: e.target.value }))
                    }
                    className={INPUT_CLASS}
                  >
                    {TIMEZONE_OPTIONS.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <span className="mb-1.5 block text-xs font-medium text-[#718096]">
                  Dias da semana permitidos
                </span>
                <div className="flex flex-wrap gap-2">
                  {WEEK_DAYS.map((day) => {
                    const active = schedule.allowed_days.includes(day.id);
                    return (
                      <button
                        key={day.id}
                        type="button"
                        onClick={() => toggleDay(day.id)}
                        className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                          active
                            ? "border-[#1B2A38] bg-[#1B2A38] text-white"
                            : "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                        }`}
                      >
                        {day.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3.5 py-2.5 text-xs text-[#1B2A38]">
                <span className="font-semibold">Resumo (24h):</span>{" "}
                {schedule.allowed_days.length === 0
                  ? "Nenhum dia liberado"
                  : WEEK_DAYS.filter((d) => schedule.allowed_days.includes(d.id))
                      .map((d) => d.label)
                      .join(", ")}{" "}
                ·{" "}
                <strong>
                  {schedule.intervals
                    .map(
                      (i) =>
                        `${normalizeHHMM(i.start_time)}–${normalizeHHMM(i.end_time)}`
                    )
                    .join(" e ")}
                </strong>{" "}
                ({schedule.timezone})
              </div>

              {!schedule.enabled && (
                <div className="rounded-xl border border-[#E8AD42]/50 bg-[#FEF6E7] px-3.5 py-2.5 text-xs font-medium text-[#9A6700]">
                  Atenção: o controle de horário está <strong>desativado</strong>. Marque{" "}
                  <strong>&ldquo;Controle ativado&rdquo;</strong> acima e salve para que o
                  bloqueio de dias e horários passe a valer para os membros.
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full rounded-xl bg-[#1B2A38] px-4 py-2 text-sm font-semibold text-white hover:bg-[#263B4D] disabled:opacity-50 sm:w-auto"
                >
                  Salvar horário de acesso
                </button>
              </div>
            </form>
          )}

          {/* Auditoria Empresarial Contextual (somente Dono em workspace empresarial) */}
          {isOwner && isBusiness && (
            <div className="space-y-3 border-t border-[#E1E7EC] pt-5">
              <div>
                <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-[#1B2A38]">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-[#16A36A]" /> Histórico de Auditoria Empresarial
                </h3>
                <p className="text-xs text-[#718096]">
                  Visível exclusivamente ao Dono. Registra apenas movimentações financeiras e documentais.
                </p>
              </div>

              {auditLogs.length === 0 ? (
                <p className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-4 py-4 text-xs text-[#718096]">
                  Nenhuma movimentação financeira registrada neste workspace ainda.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-[#E1E7EC]">
                  <table className="w-full min-w-[520px] text-left text-xs">
                    <thead className="border-b border-[#E1E7EC] bg-[#F5F7F9] uppercase text-[#718096]">
                      <tr>
                        <th className="px-3 py-2.5">Data / Hora</th>
                        <th className="px-3 py-2.5">Responsável</th>
                        <th className="px-3 py-2.5">Ação</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E1E7EC]">
                      {auditLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-[#F5F7F9]">
                          <td className="whitespace-nowrap px-3 py-2.5 text-[#718096]">
                            {formatDateTime24(log.created_at)}
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="font-semibold text-[#1B2A38]">
                              {log.actor_name ?? "Sistema"}
                            </div>
                            <div className="text-[11px] text-[#718096]">
                              {log.actor_email ?? ""}
                            </div>
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="font-medium text-[#1B2A38]">
                              {AUDIT_ACTION_LABELS[log.action] ?? log.action}
                            </div>
                            {log.entity_reference && (
                              <div className="break-all text-[11px] text-[#718096]">
                                Referência: {log.entity_reference}
                              </div>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      {leaveModalOpen &&
        isBusiness &&
        !isOwner &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="leave-group-title"
            className="fixed inset-0 z-[100] m-0 flex items-center justify-center bg-[#14212C]/65 p-4 backdrop-blur-[1px]"
          >
            <div className="w-full max-w-md rounded-2xl border border-[#E1E7EC] bg-white p-6 shadow-xl">
              <h2
                id="leave-group-title"
                className="text-lg font-bold text-[#1B2A38]"
              >
                Tem certeza de que deseja sair deste grupo?
              </h2>
              <p className="mt-2 text-sm text-[#718096]">
                Você perderá o acesso aos dados e recursos deste grupo. Seus dados
                pessoais e os registros da empresa serão preservados.
              </p>

              {leaveError && (
                <div
                  role="alert"
                  className="mt-3 rounded-xl border border-[#E05265]/30 bg-[#FDECEE] px-3 py-2 text-xs font-medium text-[#B91C32]"
                >
                  {leaveError}
                </div>
              )}

              <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  disabled={leavingBusy}
                  onClick={() => setLeaveModalOpen(false)}
                  className="w-full rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-4 py-2 text-sm font-semibold text-[#1B2A38] transition-colors hover:bg-[#EAF0F3] disabled:opacity-50 sm:w-auto"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={leavingBusy}
                  onClick={() => void handleLeaveGroup()}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#E05265] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#B91C32] disabled:opacity-50 sm:w-auto"
                >
                  {leavingBusy ? "Saindo do grupo..." : "Sim, sair do grupo"}
                </button>
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}

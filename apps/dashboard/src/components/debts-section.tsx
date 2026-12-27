"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Ban,
  Calendar,
  CheckCircle2,
  Clock,
  Edit3,
  Eye,
  FileSpreadsheet,
  History,
  Plus,
  RefreshCw,
  X,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatDateTimeForLocale,
  formatIsoDateForLocale,
  parseLocaleDateInput,
} from "@/lib/date-locale";
import {
  cancelDebt,
  createDebt,
  getDebt,
  getDebtHistory,
  listDebts,
  markInstallmentPaid,
  notifyFinanceDataChanged,
  updateDebt,
  type DebtDetail,
  type DebtFrequency,
  type DebtHistoryEvent,
  type DebtInstallment,
  type DebtSummary,
} from "@/lib/finance-api";

const FREQUENCY_OPTIONS: Array<[DebtFrequency, string]> = [
  ["weekly", "Semanal (7 dias)"],
  ["biweekly", "Quinzenal (14 dias)"],
  ["monthly", "Mensal"],
  ["bimonthly", "Bimestral (2 meses)"],
  ["quarterly", "Trimestral (3 meses)"],
  ["semiannual", "Semestral (6 meses)"],
  ["annual", "Anual (12 meses)"],
  ["custom", "Intervalo personalizado (dias)"],
];

const DEBT_STATUS_LABEL: Record<string, string> = {
  active: "Ativa",
  completed: "Quitada",
  cancelled: "Cancelada",
};

const DEBT_STATUS_STYLE: Record<string, string> = {
  active: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]",
  completed: "border-[#1B2A38]/20 bg-[#EAF0F3] text-[#263B4D]",
  cancelled: "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]",
};

const INST_STATUS_STYLE: Record<string, string> = {
  paid: "border-[#16A36A]/35 bg-[#E8F7F0] text-[#16A36A]",
  pending: "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]",
  overdue: "border-red-500/40 bg-[#FDECEE] text-[#E05265]",
  cancelled: "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]",
};

const HISTORY_LABEL: Record<string, string> = {
  debt_created: "Dívida cadastrada",
  debt_updated: "Dívida atualizada",
  debt_cancelled: "Dívida cancelada",
  installment_paid: "Parcela paga",
  installment_overdue: "Parcela marcada como atrasada",
};

function formatMoney(value: string | null | undefined): string {
  if (!value) return "R$ 0,00";
  const num = Number(value);
  if (Number.isNaN(num)) return value;
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(num);
}

export function DebtsSection({ locale }: { locale: string }) {
  const { user } = useAuth();
  // Ordem 033: todos os membros do workspace possuem as mesmas permissões financeiras
  const isViewer = false;
  const [debts, setDebts] = useState<DebtSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [form, setForm] = useState({
    name: "",
    description: "",
    first_due_date: "",
    installment_amount: "",
    total_installments: "10",
    frequency: "monthly" as DebtFrequency,
    custom_interval_days: "",
    notes: "",
  });

  const [selectedDebt, setSelectedDebt] = useState<DebtDetail | null>(null);
  const [debtHistory, setDebtHistory] = useState<DebtHistoryEvent[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [payingId, setPayingId] = useState<string | null>(null);

  const [editingDebt, setEditingDebt] = useState<DebtSummary | null>(null);
  const [editForm, setEditForm] = useState({
    name: "",
    installment_amount: "",
    notes: "",
  });
  const [savingEdit, setSavingEdit] = useState(false);

  const loadDebts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listDebts();
      setDebts(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao carregar dívidas"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDebts();
  }, [loadDebts]);

  const openDebtDetail = async (id: string) => {
    setDetailLoading(true);
    setError(null);
    try {
      const [detail, history] = await Promise.all([
        getDebt(id),
        getDebtHistory(id),
      ]);
      setSelectedDebt(detail);
      setDebtHistory(history);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao abrir detalhes da dívida"
      );
    } finally {
      setDetailLoading(false);
    }
  };

  const handleCreateDebt = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const qty = Number(form.total_installments);
    const parsedDue = parseLocaleDateInput(form.first_due_date);
    if (parsedDue.error || !parsedDue.iso) {
      setError(parsedDue.error ?? "Informe o 1º vencimento no formato dd/mm/aaaa.");
      return;
    }
    if (!form.name.trim() || !form.installment_amount.trim() || !Number.isInteger(qty) || qty < 1) {
      setError("Preencha nome, 1º vencimento, valor da parcela e quantidade.");
      return;
    }
    if (form.frequency === "custom" && (!form.custom_interval_days || Number(form.custom_interval_days) < 1)) {
      setError("Informe o intervalo em dias para a frequência personalizada.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await createDebt({
        name: form.name.trim(),
        description: form.description.trim() || null,
        first_due_date: parsedDue.iso,
        installment_amount: form.installment_amount.trim(),
        total_installments: qty,
        frequency: form.frequency,
        custom_interval_days:
          form.frequency === "custom" ? Number(form.custom_interval_days) : null,
        notes: form.notes.trim() || null,
        locale,
      });
      notifyFinanceDataChanged();
      setForm({
        name: "",
        description: "",
        first_due_date: "",
        installment_amount: "",
        total_installments: "10",
        frequency: "monthly",
        custom_interval_days: "",
        notes: "",
      });
      setShowForm(false);
      await loadDebts();
      setNotice(
        `Dívida "${created.name}" cadastrada com ${created.total_installments} parcela(s). Planilhas mensais atualizadas automaticamente.`
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao cadastrar dívida"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleMarkPaid = async (inst: DebtInstallment) => {
    const ok =
      typeof window === "undefined"
        ? true
        : window.confirm(
            `Confirmar pagamento da parcela ${inst.installment_number}/${inst.total_installments} (${formatMoney(inst.amount)}) com vencimento em ${formatIsoDateForLocale(inst.due_date, locale)}?`
          );
    if (!ok) return;
    setPayingId(inst.id);
    setError(null);
    setNotice(null);
    try {
      await markInstallmentPaid(inst.id, { locale });
      notifyFinanceDataChanged();
      await loadDebts();
      if (selectedDebt) {
        await openDebtDetail(selectedDebt.id);
      }
      setNotice(
        `Parcela ${inst.installment_number}/${inst.total_installments} marcada como PAGA e planilha mensal atualizada.`
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao marcar parcela como paga"
      );
    } finally {
      setPayingId(null);
    }
  };

  const handleSaveEdit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editingDebt) return;
    const ok =
      typeof window === "undefined"
        ? true
        : window.confirm(
            "Alterações no valor serão aplicadas apenas às parcelas futuras ainda não pagas. Parcelas já pagas permanecerão intactas. Confirmar?"
          );
    if (!ok) return;
    setSavingEdit(true);
    setError(null);
    setNotice(null);
    try {
      await updateDebt(editingDebt.id, {
        name: editForm.name.trim() || undefined,
        installment_amount: editForm.installment_amount.trim() || undefined,
        notes: editForm.notes.trim() || null,
        confirm_future_changes: true,
        locale,
      });
      const id = editingDebt.id;
      setEditingDebt(null);
      await loadDebts();
      if (selectedDebt?.id === id) {
        await openDebtDetail(id);
      }
      setNotice("Dívida atualizada (parcelas pagas preservadas) e planilhas mensais sincronizadas.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao atualizar dívida"
      );
    } finally {
      setSavingEdit(false);
    }
  };

  const handleCancelDebt = async (debt: DebtSummary) => {
    const ok =
      typeof window === "undefined"
        ? true
        : window.confirm(
            `Cancelar a dívida "${debt.name}"? Parcelas já pagas e o histórico serão preservados; parcelas pendentes/atrasadas serão marcadas como canceladas.`
          );
    if (!ok) return;
    setError(null);
    setNotice(null);
    try {
      await cancelDebt(debt.id, locale);
      await loadDebts();
      if (selectedDebt?.id === debt.id) {
        await openDebtDetail(debt.id);
      }
      setNotice(`Dívida "${debt.name}" cancelada com preservação do histórico.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao cancelar dívida"
      );
    }
  };

  const totalPaid = debts.reduce((acc, d) => acc + d.paid_count, 0);
  const totalPending = debts.reduce((acc, d) => acc + d.pending_count, 0);
  const totalOverdue = debts.reduce((acc, d) => acc + d.overdue_count, 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#1B2A38]">
            Dívidas e pagamentos recorrentes
          </h2>
          <p className="text-xs text-[#718096]">
            Parcelas previstas são distribuídas automaticamente nas planilhas
            mensais futuras, separadas dos lançamentos já confirmados.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/planilhas"
            className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-2 text-xs text-[#1B2A38] hover:border-[#1B2A38]/40 hover:text-[#16A36A]"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Ver planilhas mensais
          </Link>
          {!isViewer && (
            <Button variant="emerald" onClick={() => setShowForm((v) => !v)}>
              <Plus className="mr-2 h-4 w-4" />
              {showForm ? "Fechar cadastro" : "Nova dívida parcelada"}
            </Button>
          )}
          <Button onClick={() => void loadDebts()} disabled={loading}>
            <RefreshCw
              className={cn("mr-2 h-4 w-4", loading && "animate-spin")}
            />
            Atualizar
          </Button>
        </div>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      {/* Resumo */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <span className="text-[10px] uppercase tracking-wider text-[#718096]">
            Dívidas cadastradas
          </span>
          <p className="mt-1 text-2xl font-bold text-[#1B2A38]">{debts.length}</p>
        </Card>
        <Card className="p-4">
          <span className="text-[10px] uppercase tracking-wider text-[#718096]">
            Parcelas pagas
          </span>
          <p className="mt-1 text-2xl font-bold text-[#16A36A]">
            {totalPaid}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[10px] uppercase tracking-wider text-[#718096]">
            Parcelas pendentes
          </span>
          <p className="mt-1 text-2xl font-bold text-[#9A6700]">
            {totalPending}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[10px] uppercase tracking-wider text-[#718096]">
            Parcelas atrasadas
          </span>
          <p className="mt-1 text-2xl font-bold text-[#E05265]">{totalOverdue}</p>
        </Card>
      </div>

      {/* Formulário de cadastro */}
      {showForm && (
        <Card className="border-[#16A36A]/30 p-4 sm:p-5">
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-[#1B2A38]">
            Cadastrar dívida / pagamento parcelado
          </h3>
          <form onSubmit={handleCreateDebt} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div className="space-y-1">
              <label htmlFor="debt-name" className="block text-[10px] uppercase text-[#718096]">
                Nome da dívida *
              </label>
              <input
                id="debt-name"
                type="text"
                required
                placeholder="Ex.: Monitor"
                value={form.name}
                onChange={(e) => setForm((c) => ({ ...c, name: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="debt-first-due" className="block text-[10px] uppercase text-[#718096]">
                Data do 1º vencimento (dd/mm/aaaa) *
              </label>
              <input
                id="debt-first-due"
                type="text"
                inputMode="numeric"
                placeholder="dd/mm/aaaa"
                required
                value={form.first_due_date}
                onChange={(e) => setForm((c) => ({ ...c, first_due_date: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="debt-amount" className="block text-[10px] uppercase text-[#718096]">
                Valor por parcela (R$) *
              </label>
              <input
                id="debt-amount"
                type="text"
                inputMode="decimal"
                required
                placeholder="Ex.: 250,00"
                value={form.installment_amount}
                onChange={(e) => setForm((c) => ({ ...c, installment_amount: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="debt-qty" className="block text-[10px] uppercase text-[#718096]">
                Quantidade de parcelas *
              </label>
              <input
                id="debt-qty"
                type="number"
                min={1}
                max={360}
                required
                value={form.total_installments}
                onChange={(e) => setForm((c) => ({ ...c, total_installments: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="debt-freq" className="block text-[10px] uppercase text-[#718096]">
                Frequência *
              </label>
              <select
                id="debt-freq"
                value={form.frequency}
                onChange={(e) =>
                  setForm((c) => ({ ...c, frequency: e.target.value as DebtFrequency }))
                }
                className={inputClass}
              >
                {FREQUENCY_OPTIONS.map(([val, lbl]) => (
                  <option key={val} value={val}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>
            {form.frequency === "custom" && (
              <div className="space-y-1">
                <label htmlFor="debt-custom-days" className="block text-[10px] uppercase text-[#718096]">
                  Intervalo personalizado (dias) *
                </label>
                <input
                  id="debt-custom-days"
                  type="number"
                  min={1}
                  max={3650}
                  required
                  placeholder="Ex.: 45"
                  value={form.custom_interval_days}
                  onChange={(e) => setForm((c) => ({ ...c, custom_interval_days: e.target.value }))}
                  className={inputClass}
                />
              </div>
            )}
            <div className="space-y-1 sm:col-span-2 lg:col-span-3">
              <label htmlFor="debt-notes" className="block text-[10px] uppercase text-[#718096]">
                Observações / descrição (opcional)
              </label>
              <input
                id="debt-notes"
                type="text"
                placeholder="Ex.: Compra loja X - cartão/boleto"
                value={form.notes}
                onChange={(e) => setForm((c) => ({ ...c, notes: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div className="flex items-center gap-2 sm:col-span-2 lg:col-span-3">
              <Button type="submit" variant="emerald" disabled={submitting}>
                {submitting ? "Gerando parcelas..." : "Salvar dívida e gerar parcelas"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setShowForm(false)}>
                Cancelar
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Lista de dívidas */}
      {loading ? (
        <Card className="p-5 text-sm text-[#718096]">Carregando dívidas...</Card>
      ) : debts.length === 0 ? (
        <Card className="p-6 text-center text-sm text-[#718096]">
          Nenhuma dívida parcelada cadastrada ainda. Clique em{" "}
          <strong>Nova dívida parcelada</strong> para criar seu primeiro
          cronograma.
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {debts.map((debt) => (
            <Card key={debt.id} className="p-4 sm:p-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 className="text-base font-semibold text-[#1B2A38]">
                    {debt.name}
                  </h3>
                  <p className="text-xs text-[#718096]">
                    {debt.frequency_label} · {debt.total_installments}x de{" "}
                    {formatMoney(debt.installment_amount)} ={" "}
                    <strong className="text-[#1B2A38]">
                      {formatMoney(debt.total_amount)}
                    </strong>
                  </p>
                </div>
                <span
                  className={cn(
                    "rounded border px-2 py-0.5 text-[10px] font-semibold uppercase",
                    DEBT_STATUS_STYLE[debt.status] ??
                      "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                  )}
                >
                  {DEBT_STATUS_LABEL[debt.status] ?? debt.status}
                </span>
              </div>

              <div className="mt-3 flex flex-wrap gap-2 text-xs">
                <span className="inline-flex items-center gap-1 rounded border border-[#16A36A]/30 bg-[#E8F7F0] px-2 py-0.5 text-[#16A36A]">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {debt.paid_count} pagas
                </span>
                <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-[#FEF6E7] px-2 py-0.5 text-[#9A6700]">
                  <Clock className="h-3.5 w-3.5" />
                  {debt.pending_count} pendentes
                </span>
                {debt.overdue_count > 0 && (
                  <span className="inline-flex items-center gap-1 rounded border border-red-500/40 bg-[#FDECEE] px-2 py-0.5 text-[#E05265]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    {debt.overdue_count} atrasadas
                  </span>
                )}
              </div>

              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#718096]">
                <span className="inline-flex items-center gap-1">
                  <Calendar className="h-3.5 w-3.5" />
                  Próximo venc.:{" "}
                  <strong className="text-[#1B2A38]">
                    {debt.next_due_date
                      ? formatIsoDateForLocale(debt.next_due_date, locale)
                      : "—"}
                  </strong>
                </span>
                <span>
                  Último venc.:{" "}
                  {debt.last_due_date
                    ? formatIsoDateForLocale(debt.last_due_date, locale)
                    : "—"}
                </span>
              </div>

              <div className="mt-4 flex flex-wrap gap-2 border-t border-border/60 pt-3">
                <Button
                  variant="emerald"
                  onClick={() => void openDebtDetail(debt.id)}
                  className="h-8 px-3 text-xs"
                >
                  <Eye className="mr-1.5 h-3.5 w-3.5" />
                  Ver parcelas
                </Button>
                {debt.status !== "cancelled" && (
                  <>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        setEditingDebt(debt);
                        setEditForm({
                          name: debt.name,
                          installment_amount: debt.installment_amount,
                          notes: debt.notes ?? "",
                        });
                      }}
                      className="h-8 px-3 text-xs"
                    >
                      <Edit3 className="mr-1.5 h-3.5 w-3.5" />
                      Editar
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => void handleCancelDebt(debt)}
                      className="h-8 px-3 text-xs text-[#E05265] hover:text-[#E05265]"
                    >
                      <Ban className="mr-1.5 h-3.5 w-3.5" />
                      Cancelar
                    </Button>
                  </>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* Modal de edição */}
      {editingDebt && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#14212C]/50 backdrop-blur-[1px] p-4">
          <Card className="w-full max-w-md p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-semibold text-[#1B2A38]">
                Editar dívida
              </h3>
              <button
                type="button"
                onClick={() => setEditingDebt(null)}
                className="text-[#718096] hover:text-[#1B2A38]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mb-3 text-xs text-[#718096]">
              Alterações no valor da parcela afetam apenas parcelas futuras não
              pagas. Parcelas já pagas permanecem intactas.
            </p>
            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div>
                <label className="block text-[10px] uppercase text-[#718096]">
                  Nome da dívida
                </label>
                <input
                  type="text"
                  value={editForm.name}
                  onChange={(e) =>
                    setEditForm((c) => ({ ...c, name: e.target.value }))
                  }
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-[10px] uppercase text-[#718096]">
                  Valor das parcelas futuras (R$)
                </label>
                <input
                  type="text"
                  inputMode="decimal"
                  value={editForm.installment_amount}
                  onChange={(e) =>
                    setEditForm((c) => ({
                      ...c,
                      installment_amount: e.target.value,
                    }))
                  }
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-[10px] uppercase text-[#718096]">
                  Observações
                </label>
                <input
                  type="text"
                  value={editForm.notes}
                  onChange={(e) =>
                    setEditForm((c) => ({ ...c, notes: e.target.value }))
                  }
                  className={inputClass}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setEditingDebt(null)}
                >
                  Cancelar
                </Button>
                <Button type="submit" variant="emerald" disabled={savingEdit}>
                  {savingEdit ? "Salvando..." : "Salvar alterações"}
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* Modal de detalhes e parcelas */}
      {selectedDebt && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#14212C]/50 backdrop-blur-[1px] p-4">
          <Card className="max-h-[90vh] w-full max-w-4xl overflow-y-auto p-5">
            <div className="mb-4 flex items-start justify-between gap-3 border-b border-border/70 pb-3">
              <div>
                <h3 className="text-lg font-semibold text-[#1B2A38]">
                  {selectedDebt.name} — Parcelas
                </h3>
                <p className="text-xs text-[#718096]">
                  {selectedDebt.frequency_label} · Total{" "}
                  {formatMoney(selectedDebt.total_amount)} ·{" "}
                  {selectedDebt.paid_count} pagas · {selectedDebt.pending_count}{" "}
                  pendentes · {selectedDebt.overdue_count} atrasadas
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedDebt(null)}
                className="text-[#718096] hover:text-[#1B2A38]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {detailLoading ? (
              <p className="text-sm text-[#718096]">Carregando parcelas...</p>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border/70 text-[10px] uppercase text-[#718096]">
                      <tr>
                        <th className="py-2 pr-3">Parcela</th>
                        <th className="py-2 pr-3">Vencimento</th>
                        <th className="py-2 pr-3 text-right">Valor</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Pagamento</th>
                        <th className="py-2 text-right">Ação</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/50 text-[#1B2A38]">
                      {selectedDebt.installments.map((inst) => (
                        <tr key={inst.id}>
                          <td className="py-2.5 pr-3 font-medium text-[#1B2A38]">
                            {inst.installment_number}/{inst.total_installments}
                          </td>
                          <td className="py-2.5 pr-3">
                            {formatIsoDateForLocale(inst.due_date, locale)}
                          </td>
                          <td className="py-2.5 pr-3 text-right font-semibold">
                            {formatMoney(inst.amount)}
                          </td>
                          <td className="py-2.5 pr-3">
                            <span
                              className={cn(
                                "rounded border px-2 py-0.5 text-[10px] font-semibold uppercase",
                                INST_STATUS_STYLE[inst.status] ??
                                  "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                              )}
                            >
                              {inst.status_label}
                            </span>
                            {inst.was_overdue && inst.status === "paid" && (
                              <span className="ml-1.5 text-[10px] text-[#9A6700]/80">
                                (esteve atrasada)
                              </span>
                            )}
                          </td>
                          <td className="py-2.5 pr-3 text-[#718096]">
                            {inst.paid_date
                              ? formatIsoDateForLocale(inst.paid_date, locale)
                              : "—"}
                          </td>
                          <td className="py-2.5 text-right">
                            {(inst.status === "pending" ||
                              inst.status === "overdue") && (
                              <Button
                                variant="emerald"
                                disabled={payingId === inst.id}
                                onClick={() => void handleMarkPaid(inst)}
                                className="h-7 px-2.5 text-xs"
                              >
                                <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                                {payingId === inst.id
                                  ? "Salvando..."
                                  : "Marcar como paga"}
                              </Button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {debtHistory.length > 0 && (
                  <div className="mt-5 border-t border-border/70 pt-3">
                    <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#718096]">
                      <History className="h-3.5 w-3.5 text-[#16A36A]" />
                      Histórico da dívida
                    </div>
                    <ul className="space-y-1.5 text-xs text-[#718096]">
                      {debtHistory.map((ev) => (
                        <li
                          key={ev.id}
                          className="flex flex-wrap justify-between gap-2 rounded border border-border/50 bg-[#F5F7F9] px-3 py-1.5"
                        >
                          <span>
                            <strong className="text-[#1B2A38]">
                              {HISTORY_LABEL[ev.action] ?? ev.action}
                            </strong>{" "}
                            por {ev.actor_name ?? ev.actor_email ?? "sistema"}
                          </span>
                          <span className="text-[#718096]">
                            {formatDateTimeForLocale(ev.created_at, locale)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

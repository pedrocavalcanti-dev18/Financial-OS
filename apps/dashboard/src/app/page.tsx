"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  CalendarClock,
  CheckCircle2,
  Clock,
  Copy,
  FileText,
  RefreshCw,
  Scale,
  Wallet,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useWorkspace } from "@/components/workspace-provider";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatCurrencyBRL,
  formatDateTimeForLocale,
  formatIsoDateForLocale,
  getCurrentBrazilYearMonth,
} from "@/lib/date-locale";
import {
  getDashboardSummary,
  listDebts,
  listMonthlySpreadsheets,
  subscribeFinanceDataChanged,
  type DashboardSummary,
  type DebtSummary,
  type MonthlySpreadsheetSummary,
} from "@/lib/finance-api";

const MONTHS_PT = [
  [1, "Janeiro", "JAN"],
  [2, "Fevereiro", "FEV"],
  [3, "Março", "MAR"],
  [4, "Abril", "ABR"],
  [5, "Maio", "MAI"],
  [6, "Junho", "JUN"],
  [7, "Julho", "JUL"],
  [8, "Agosto", "AGO"],
  [9, "Setembro", "SET"],
  [10, "Outubro", "OUT"],
  [11, "Novembro", "NOV"],
  [12, "Dezembro", "DEZ"],
] as const;

export default function DashboardPage() {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspace();
  const greetingName =
    activeWorkspace?.type === "business" && activeWorkspace.name
      ? activeWorkspace.name
      : user?.name ?? "Usuário";
  const initialPeriod = useMemo(() => getCurrentBrazilYearMonth(), []);

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [monthlySeries, setMonthlySeries] = useState<MonthlySpreadsheetSummary[]>([]);
  const [debts, setDebts] = useState<DebtSummary[]>([]);
  const [leftGroupNotice, setLeftGroupNotice] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const notice = window.sessionStorage.getItem("finance_left_group_notice");
    if (notice) {
      window.sessionStorage.removeItem("finance_left_group_notice");
      setLeftGroupNotice(notice);
    }
  }, []);
  const [selectedYear, setSelectedYear] = useState<string>(String(initialPeriod.year));
  const [selectedMonth, setSelectedMonth] = useState<string>(String(initialPeriod.month));
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const chartYear = selectedYear ? Number(selectedYear) : initialPeriod.year;

  const loadSummary = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [dashData, sheetsData, debtsData] = await Promise.all([
          getDashboardSummary({
            year: selectedYear ? Number(selectedYear) : undefined,
            month: selectedMonth ? Number(selectedMonth) : undefined,
          }),
          listMonthlySpreadsheets(chartYear).catch(() => []),
          listDebts().catch(() => []),
        ]);
        setSummary(dashData);
        setMonthlySeries(sheetsData);
        setDebts(debtsData);
      } catch (err: unknown) {
        setError(
          err instanceof Error
            ? err.message
            : "Erro ao carregar métricas financeiras"
        );
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [selectedYear, selectedMonth, chartYear]
  );

  useEffect(() => {
    void loadSummary(false);
  }, [loadSummary]);

  // Atualização em tempo real: eventos locais/entre abas, foco e polling periódico
  useEffect(() => {
    const unsubscribe = subscribeFinanceDataChanged(() => {
      void loadSummary(true);
    });
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void loadSummary(true);
      }
    }, 10000);
    return () => {
      unsubscribe();
      window.clearInterval(timer);
    };
  }, [loadSummary]);

  const receivedNum = Number(summary?.total_received ?? 0);
  const spentNum = Number(summary?.total_spent ?? 0);
  const balanceNum = Number(summary?.balance ?? 0);

  const years = useMemo(() => {
    const base = [
      initialPeriod.year,
      initialPeriod.year + 1,
      ...(summary?.available_years ?? []),
    ];
    return Array.from(new Set(base)).sort((a, b) => b - a);
  }, [initialPeriod.year, summary?.available_years]);

  // Série anual de 12 meses baseada nos dados reais do PostgreSQL
  const chartData = useMemo(() => {
    const byMonth = new Map<number, MonthlySpreadsheetSummary>();
    for (const item of monthlySeries) {
      if (item.year === chartYear) byMonth.set(item.month, item);
    }
    const items = MONTHS_PT.map(([num, fullName, shortLabel]) => {
      const m = byMonth.get(num);
      const rec = Number(m?.pix_received_amount ?? 0);
      const sp = Number(m?.pix_sent_amount ?? 0);
      return {
        month: num,
        fullName,
        shortLabel,
        received: rec,
        spent: sp,
        balance: rec - sp,
        totalVolume: rec + sp,
      };
    });
    const maxVal = Math.max(
      ...items.map((i) => Math.max(i.received, i.spent)),
      1
    );
    return { items, maxVal };
  }, [monthlySeries, chartYear]);

  const totalDebtPaid = debts.reduce((acc, d) => acc + d.paid_count, 0);
  const totalDebtPending = debts.reduce((acc, d) => acc + d.pending_count, 0);
  const totalDebtOverdue = debts.reduce((acc, d) => acc + d.overdue_count, 0);
  const activeDebts = debts.filter((d) => d.status === "active").slice(0, 4);

  return (
    <div className="space-y-6">
      {leftGroupNotice && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#16A36A]/30 bg-[#E8F7F0] px-4 py-3 text-sm font-medium text-[#0F7A4F]"
        >
          <span>{leftGroupNotice}</span>
          <button
            type="button"
            onClick={() => setLeftGroupNotice(null)}
            className="text-xs font-semibold underline"
          >
            Fechar
          </button>
        </div>
      )}
      {/* Cabeçalho */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[#1B2A38]">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-[#718096]">
            Olá, <span className="font-semibold text-[#1B2A38]">{greetingName}</span> ·{" "}
            Resumo financeiro de{" "}
            <span className="font-semibold text-[#1B2A38]">
              {summary?.period_label ?? "Dezembro/2026"}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Selecionar mês"
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className={cn(inputClass, "w-auto min-w-[175px] whitespace-nowrap pr-8")}
          >
            <option value="">Todos os meses</option>
            {MONTHS_PT.map(([num, name]) => (
              <option key={num} value={String(num)}>
                {name}
              </option>
            ))}
          </select>
          <select
            aria-label="Selecionar ano"
            value={selectedYear}
            onChange={(e) => setSelectedYear(e.target.value)}
            className={cn(inputClass, "w-auto min-w-[155px] whitespace-nowrap pr-8")}
          >
            <option value="">Todos os anos</option>
            {years.map((y) => (
              <option key={y} value={String(y)}>
                {y}
              </option>
            ))}
          </select>
          <Button
            className="shrink-0 whitespace-nowrap"
            onClick={() => void loadSummary(false)}
            disabled={loading}
          >
            <RefreshCw
              className={cn("mr-2 h-4 w-4", loading && "animate-spin")}
            />
            Atualizar
          </Button>
        </div>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}

      {/* Linha superior: 4 KPIs + Histórico à esquerda | Resumo do Período + Pagamentos e Parcelas à direita */}
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="flex flex-col gap-6 xl:col-span-8">
          {/* 4 Indicadores Financeiros Principais */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="flex flex-col items-center p-5 text-center transition-shadow hover:shadow-card-hover">
              <p className="text-lg font-bold tracking-tight text-[#16A36A]">
                {formatCurrencyBRL(receivedNum)}
              </p>
              <div className="my-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#E8F7F0] text-[#16A36A]">
                <ArrowDownLeft className="h-5 w-5" />
              </div>
              <p className="text-xs font-semibold text-[#1B2A38]">
                Total recebido
              </p>
              <p className="mt-0.5 text-[11px] text-[#718096]">
                {summary?.received_count ?? 0} entrada(s)
              </p>
            </Card>

            <Card className="flex flex-col items-center p-5 text-center transition-shadow hover:shadow-card-hover">
              <p className="text-lg font-bold tracking-tight text-[#E05265]">
                {formatCurrencyBRL(spentNum)}
              </p>
              <div className="my-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#FDECEE] text-[#E05265]">
                <ArrowUpRight className="h-5 w-5" />
              </div>
              <p className="text-xs font-semibold text-[#1B2A38]">
                Total gasto
              </p>
              <p className="mt-0.5 text-[11px] text-[#718096]">
                {summary?.sent_count ?? 0} saída(s)
              </p>
            </Card>

            <Card className="flex flex-col items-center justify-center p-5 text-center transition-shadow hover:shadow-card-hover">
              <p
                className={cn(
                  "text-lg font-bold tracking-tight",
                  balanceNum >= 0 ? "text-[#1B2A38]" : "text-[#E05265]"
                )}
              >
                {formatCurrencyBRL(balanceNum)}
              </p>
              <div className="my-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#EAF0F3] text-[#1B2A38]">
                <Scale className="h-5 w-5" />
              </div>
              <p className="text-xs font-semibold text-[#1B2A38]">
                Saldo disponível
              </p>
            </Card>

            <Card className="flex flex-col items-center justify-center p-5 text-center transition-shadow hover:shadow-card-hover">
              <p className="text-lg font-bold tracking-tight text-[#1B2A38]">
                {summary?.total_entries ?? 0}
              </p>
              <div className="my-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#EAF0F3] text-[#1B2A38]">
                <Wallet className="h-5 w-5" />
              </div>
              <p className="text-xs font-semibold text-[#1B2A38]">
                Lançamentos confirmados no período
              </p>
            </Card>
          </div>

          {/* Histórico de Lançamentos (estilo Transaction History da referência) */}
          <Card className="p-6">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-[#1B2A38]">
                  Histórico de lançamentos
                </h2>
                <p className="text-xs text-[#718096]">
                  Últimas movimentações confirmadas em {summary?.period_label ?? "Dezembro/2026"}
                </p>
              </div>
              <Link
                href="/lancamentos"
                className="text-xs font-semibold text-[#263B4D] hover:text-[#1B2A38] hover:underline"
              >
                Ver todos →
              </Link>
            </div>

            {!summary || summary.recent_entries.length === 0 ? (
              <div className="rounded-xl border border-dashed border-[#E1E7EC] bg-[#F5F7F9] px-4 py-8 text-center">
                <p className="text-sm font-medium text-[#718096]">
                  Nenhum lançamento confirmado neste período.
                </p>
                <Link
                  href="/comprovantes"
                  className="mt-2 inline-block text-xs font-semibold text-[#1B2A38] underline"
                >
                  Enviar ou confirmar comprovantes
                </Link>
              </div>
            ) : (
              <div className="divide-y divide-[#E1E7EC]">
                {summary.recent_entries.map((item) => {
                  const isRec = item.movement_type === "pix_received";
                  return (
                    <div
                      key={item.id}
                      className="flex flex-wrap items-center justify-between gap-3 py-3.5 first:pt-1 last:pb-1"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <span
                          className={cn(
                            "flex h-10 w-10 shrink-0 items-center justify-center rounded-full",
                            isRec
                              ? "bg-[#E8F7F0] text-[#16A36A]"
                              : "bg-[#FDECEE] text-[#E05265]"
                          )}
                        >
                          {isRec ? (
                            <ArrowDownLeft className="h-4 w-4" />
                          ) : (
                            <ArrowUpRight className="h-4 w-4" />
                          )}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-[#1B2A38]">
                            {item.payer_name} → {item.receiver_name}
                          </p>
                          <p className="text-xs text-[#718096]">
                            {item.financial_institution} · {item.movement_type_label}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-5">
                        <span className="hidden text-xs font-medium text-[#718096] sm:inline">
                          {formatIsoDateForLocale(item.entry_date)}
                        </span>
                        <span
                          className={cn(
                            "text-sm font-bold tabular-nums",
                            isRec ? "text-[#16A36A]" : "text-[#E05265]"
                          )}
                        >
                          {isRec ? "+" : "-"}
                          {formatCurrencyBRL(item.amount)}
                        </span>
                        <span className="rounded-full bg-[#E8F7F0] px-2.5 py-0.5 text-[11px] font-semibold text-[#16A36A]">
                          Confirmado
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>

        {/* Coluna Direita superior (4/12): Cartão Resumo #1B2A38 + Pagamentos e Parcelas */}
        <div className="flex flex-col gap-6 xl:col-span-4">
          {/* Cartão Resumo Executivo em #1B2A38 */}
          <div className="rounded-2xl bg-gradient-to-br from-[#1B2A38] via-[#263B4D] to-[#14212C] p-6 text-white shadow-lg">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-white/70">
                Resumo do período
              </span>
              <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                {summary?.period_label ?? "Dezembro/2026"}
              </span>
            </div>

            <p className="mt-4 text-3xl font-bold tracking-tight text-white">
              {formatCurrencyBRL(balanceNum)}
            </p>
            <p className="mt-1 text-xs text-white/65">
              Saldo líquido calculado sobre lançamentos confirmados
            </p>

            <div className="mt-5 grid grid-cols-2 gap-3 border-t border-white/15 pt-4">
              <div className="rounded-xl bg-white/10 px-3 py-2.5">
                <div className="flex items-center gap-1.5 text-[11px] text-white/70">
                  <Clock className="h-3.5 w-3.5 text-[#E8AD42]" />
                  Aguardando
                </div>
                <p className="mt-1 text-lg font-bold text-white">
                  {summary?.pending_review_count ?? 0}
                </p>
              </div>
              <div className="rounded-xl bg-white/10 px-3 py-2.5">
                <div className="flex items-center gap-1.5 text-[11px] text-white/70">
                  <Copy className="h-3.5 w-3.5 text-[#E05265]" />
                  Duplicidades
                </div>
                <p className="mt-1 text-lg font-bold text-white">
                  {summary?.possible_duplicates_count ?? 0}
                </p>
              </div>
            </div>
          </div>

          {/* Pagamentos e Parcelas (estilo Schedule Payments da referência) */}
          <Card className="p-5">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold text-[#1B2A38]">
                  Pagamentos e parcelas
                </h2>
                <p className="text-xs text-[#718096]">
                  Compromissos parcelados e vencimentos
                </p>
              </div>
              <Link
                href="/lancamentos"
                className="text-xs font-semibold text-[#263B4D] hover:underline"
              >
                Gerenciar
              </Link>
            </div>

            <div className="mb-4 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-xl bg-[#FEF6E7] px-2 py-2">
                <span className="block text-[10px] font-semibold uppercase text-[#9A6700]">
                  Pendentes
                </span>
                <span className="text-base font-bold text-[#9A6700]">
                  {totalDebtPending}
                </span>
              </div>
              <div className="rounded-xl bg-[#E8F7F0] px-2 py-2">
                <span className="block text-[10px] font-semibold uppercase text-[#16A36A]">
                  Pagas
                </span>
                <span className="text-base font-bold text-[#16A36A]">
                  {totalDebtPaid}
                </span>
              </div>
              <div className="rounded-xl bg-[#FDECEE] px-2 py-2">
                <span className="block text-[10px] font-semibold uppercase text-[#E05265]">
                  Atrasadas
                </span>
                <span className="text-base font-bold text-[#E05265]">
                  {totalDebtOverdue}
                </span>
              </div>
            </div>

            {activeDebts.length === 0 ? (
              <p className="rounded-xl bg-[#F5F7F9] px-3 py-4 text-center text-xs text-[#718096]">
                Nenhuma dívida parcelada ativa cadastrada.
              </p>
            ) : (
              <div className="space-y-2.5">
                {activeDebts.map((debt) => {
                  const hasOverdue = debt.overdue_count > 0;
                  return (
                    <div
                      key={debt.id}
                      className="flex items-center justify-between gap-3 rounded-xl border border-[#E1E7EC] bg-[#F5F7F9]/70 px-3 py-2.5"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span
                          className={cn(
                            "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
                            hasOverdue
                              ? "bg-[#FDECEE] text-[#E05265]"
                              : "bg-[#EAF0F3] text-[#1B2A38]"
                          )}
                        >
                          {hasOverdue ? (
                            <AlertTriangle className="h-4 w-4" />
                          ) : (
                            <CalendarClock className="h-4 w-4" />
                          )}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-[#1B2A38]">
                            {debt.name}
                          </p>
                          <p className="text-[11px] text-[#718096]">
                            {debt.next_due_date
                              ? `Próx.: ${formatIsoDateForLocale(debt.next_due_date)}`
                              : `${debt.paid_count}/${debt.total_installments} pagas`}
                          </p>
                        </div>
                      </div>
                      <div className="text-right">
                        <p className="text-xs font-bold text-[#1B2A38]">
                          {formatCurrencyBRL(debt.installment_amount)}
                        </p>
                        <span
                          className={cn(
                            "text-[10px] font-semibold uppercase",
                            hasOverdue ? "text-[#E05265]" : "text-[#9A6700]"
                          )}
                        >
                          {hasOverdue ? "Atrasado" : "Pendente"}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      </div>

      {/* Linha inferior alinhada: Evolução Financeira (8/12) e Aguardando Conferência (4/12) com mesma altura estável e rolagem interna */}
      <div className="grid gap-6 xl:grid-cols-12 xl:items-stretch">
        <Card className="flex flex-col justify-between p-6 xl:col-span-8 xl:h-[340px]">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-[#1B2A38]">
                Evolução financeira ({chartYear})
              </h2>
              <p className="text-xs text-[#718096]">
                Entradas e saídas mensais registradas no PostgreSQL ao longo do ano
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-xs font-medium text-[#718096]">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#16A36A]" />
                Entradas
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#344B5D]" />
                Saídas
              </span>
              <Link
                href="/planilhas"
                className="font-semibold text-[#1B2A38] hover:underline"
              >
                Abrir Planilha →
              </Link>
            </div>
          </div>

          <div className="w-full overflow-x-auto pb-1">
            <div className="grid w-full min-w-[540px] grid-cols-12 items-end gap-2 sm:gap-3">
              {chartData.items.map((m) => {
                const recPct = Math.round((m.received / chartData.maxVal) * 100);
                const spPct = Math.round((m.spent / chartData.maxVal) * 100);
                const isSelected =
                  selectedMonth !== "" && Number(selectedMonth) === m.month;
                const hasRec = m.received > 0;
                const hasSp = m.spent > 0;
                return (
                  <button
                    key={m.month}
                    type="button"
                    onClick={() => {
                      setSelectedYear(String(chartYear));
                      setSelectedMonth(String(m.month));
                    }}
                    title={`${m.fullName}/${chartYear} — Entradas: ${formatCurrencyBRL(m.received)} | Saídas: ${formatCurrencyBRL(m.spent)} | Saldo: ${formatCurrencyBRL(m.balance)}`}
                    className="group flex w-full flex-col items-center gap-2 focus:outline-none"
                  >
                    <div className="flex h-48 w-full items-end justify-center gap-1 rounded-2xl bg-[#EAF0F3] p-1.5 transition-colors group-hover:bg-[#E1E7EC]">
                      {hasRec && (
                        <div
                          className="flex-1 rounded-xl bg-[#16A36A] transition-all duration-300"
                          style={{ height: `${Math.max(recPct, 12)}%` }}
                        />
                      )}
                      {hasSp && (
                        <div
                          className={cn(
                            "flex-1 rounded-xl transition-all duration-300",
                            isSelected ? "bg-[#1B2A38]" : "bg-[#344B5D]"
                          )}
                          style={{ height: `${Math.max(spPct, 12)}%` }}
                        />
                      )}
                    </div>
                    <span
                      className={cn(
                        "w-full text-center text-[11px] font-semibold tracking-wider",
                        isSelected
                          ? "rounded-lg bg-[#1B2A38] py-0.5 text-white"
                          : "text-[#718096] group-hover:text-[#1B2A38]"
                      )}
                    >
                      {m.shortLabel}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </Card>

        <Card className="flex flex-col p-5 xl:col-span-4 xl:h-[340px]">
          <div className="mb-3 flex shrink-0 items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-[#1B2A38]">
                Aguardando conferência ({summary?.pending_review_count ?? 0})
              </h2>
              <p className="text-xs text-[#718096]">
                Comprovantes pendentes de revisão
              </p>
            </div>
            <Link
              href="/comprovantes"
              className="text-xs font-semibold text-[#263B4D] hover:underline"
            >
              Abrir
            </Link>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto pr-1">
            {!summary || summary.pending_documents.length === 0 ? (
              <div className="flex h-full items-center justify-center gap-2 rounded-xl bg-[#E8F7F0] px-3 py-6 text-xs font-medium text-[#16A36A]">
                <CheckCircle2 className="h-4 w-4" />
                Todos os comprovantes foram conferidos.
              </div>
            ) : (
              <div className="space-y-2.5">
                {summary.pending_documents.map((doc) => (
                  <Link
                    key={doc.id}
                    href={`/comprovantes?doc=${doc.id}`}
                    className="flex items-center justify-between gap-3 rounded-xl border border-[#E1E7EC] bg-white px-3 py-2.5 transition-colors hover:border-[#344B5D]/40 hover:bg-[#F5F7F9]"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
                        <FileText className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-[#1B2A38]">
                          {doc.original_filename}
                        </p>
                        <p className="text-[11px] text-[#718096]">
                          {formatDateTimeForLocale(doc.created_at)}
                        </p>
                      </div>
                    </div>
                    <span className="shrink-0 text-xs font-bold text-[#9A6700]">
                      {doc.extracted_amount
                        ? formatCurrencyBRL(doc.extracted_amount)
                        : "Revisar"}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

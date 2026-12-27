"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  BarChart3,
  Calendar,
  Download,
  FileSpreadsheet,
  Radio,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { ReportsPanel } from "@/components/reports-panel";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatCurrencyBRL,
  formatIsoDateForLocale,
  formatTime24h,
  getCurrentBrazilYearMonth,
} from "@/lib/date-locale";
import {
  downloadMonthlySpreadsheetBlob,
  listMonthlySpreadsheets,
  previewMonthlySpreadsheet,
  rebuildMonthlySpreadsheet,
  subscribeFinanceDataChanged,
  type MonthlySpreadsheetSummary,
  type SpreadsheetPreviewResponse,
} from "@/lib/finance-api";

const MONTHS_PT = [
  [1, "Janeiro"],
  [2, "Fevereiro"],
  [3, "Março"],
  [4, "Abril"],
  [5, "Maio"],
  [6, "Junho"],
  [7, "Julho"],
  [8, "Agosto"],
  [9, "Setembro"],
  [10, "Outubro"],
  [11, "Novembro"],
  [12, "Dezembro"],
] as const;

const INST_STATUS_STYLE: Record<string, string> = {
  paid: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]",
  pending: "border-[#E8AD42]/40 bg-[#FEF6E7] text-[#9A6700]",
  overdue: "border-[#E05265]/35 bg-[#FDECEE] text-[#E05265]",
  cancelled: "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]",
};

function formatNow24h(): string {
  const now = new Date();
  return `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
}

function PlanilhasContent() {
  const searchParams = useSearchParams();
  const { user } = useAuth();
  // Ordem 033: todos os membros do workspace possuem as mesmas permissões financeiras
  const isViewer = false;
  const initialPeriod = useMemo(() => getCurrentBrazilYearMonth(), []);

  const [selectedYear, setSelectedYear] = useState<number>(initialPeriod.year);
  const [selectedMonth, setSelectedMonth] = useState<number>(initialPeriod.month);
  const [sectionView, setSectionView] = useState<"spreadsheet" | "reports">(
    searchParams.get("view") === "relatorios" ? "reports" : "spreadsheet"
  );
  const [activeTab, setActiveTab] = useState<"entries" | "installments">("entries");

  const [sheetData, setSheetData] = useState<SpreadsheetPreviewResponse | null>(null);
  const [availableMonths, setAvailableMonths] = useState<MonthlySpreadsheetSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (searchParams.get("view") === "relatorios") {
      setSectionView("reports");
    }
  }, [searchParams]);

  const loadSpreadsheet = useCallback(
    async (year: number, month: number, silent = false) => {
      if (silent) {
        setSyncing(true);
      } else {
        setLoading(true);
        setError(null);
      }
      try {
        const [previewData, monthsList] = await Promise.all([
          previewMonthlySpreadsheet(year, month),
          listMonthlySpreadsheets(),
        ]);
        setSheetData(previewData);
        setAvailableMonths(monthsList);
        setLastSyncedAt(formatNow24h());
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof Error
              ? err.message
              : "Não foi possível carregar a planilha do período selecionado."
          );
        }
      } finally {
        setLoading(false);
        setSyncing(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadSpreadsheet(selectedYear, selectedMonth, false);
  }, [selectedYear, selectedMonth, loadSpreadsheet]);

  useEffect(() => {
    const unsubscribe = subscribeFinanceDataChanged(() => {
      void loadSpreadsheet(selectedYear, selectedMonth, true);
    });
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void loadSpreadsheet(selectedYear, selectedMonth, true);
      }
    }, 5000);
    return () => {
      unsubscribe();
      window.clearInterval(timer);
    };
  }, [selectedYear, selectedMonth, loadSpreadsheet]);

  const handleDownload = async (year: number, month: number, label: string) => {
    const key = `dl-${year}-${month}`;
    setBusyKey(key);
    setError(null);
    setNotice(null);
    try {
      const blob = await downloadMonthlySpreadsheetBlob(year, month, "pt-BR");
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `finance-${year}-${String(month).padStart(2, "0")}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(`Planilha de ${label} exportada em Excel (.xlsx).`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não há movimentações confirmadas para exportar neste período."
      );
    } finally {
      setBusyKey(null);
    }
  };

  const handleRebuild = async (year: number, month: number, label: string) => {
    if (isViewer) return;
    const key = `rb-${year}-${month}`;
    setBusyKey(key);
    setError(null);
    setNotice(null);
    try {
      await rebuildMonthlySpreadsheet(year, month, "pt-BR");
      await loadSpreadsheet(year, month, false);
      setNotice(`Planilha de ${label} sincronizada com sucesso.`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível atualizar a planilha mensal."
      );
    } finally {
      setBusyKey(null);
    }
  };

  const availableYears = useMemo(() => {
    const base = [
      initialPeriod.year - 1,
      initialPeriod.year,
      initialPeriod.year + 1,
      ...availableMonths.map((s) => s.year),
    ];
    return Array.from(new Set(base)).sort((a, b) => b - a);
  }, [initialPeriod.year, availableMonths]);

  const currentMonthName =
    MONTHS_PT.find(([m]) => m === selectedMonth)?.[1] ?? String(selectedMonth);
  const periodLabel = `${currentMonthName}/${selectedYear}`;

  const entries = sheetData?.entries ?? [];
  const installments = sheetData?.installments ?? [];
  const hasAnyData = entries.length > 0 || installments.length > 0;
  const totalInstallmentsAmount = installments.reduce(
    (acc, item) => acc + Number(item.amount || 0),
    0
  );

  return (
    <div className="space-y-5">
      {/* Cabeçalho e barra de controles: [Mês] [Ano] [Atualizar] [Exportar Excel] [Relatórios] */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-[#1B2A38]">
              Planilhas
            </h1>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#1B2A38]/15 bg-[#EAF0F3] px-3 py-0.5 text-[11px] font-semibold text-[#1B2A38]">
              <Radio
                className={cn(
                  "h-3 w-3 text-[#16A36A]",
                  syncing && "animate-pulse"
                )}
              />
              Sincronização automática
              {lastSyncedAt ? ` · ${lastSyncedAt}` : ""}
            </span>
          </div>
          <p className="mt-1 text-sm text-[#718096]">
            {sectionView === "reports"
              ? `Relatórios financeiros e exportações de ${periodLabel}.`
              : `Planilha financeira online de ${periodLabel}, atualizada em tempo real a partir dos lançamentos confirmados.`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Selecionar mês"
            value={String(selectedMonth)}
            onChange={(e) => setSelectedMonth(Number(e.target.value))}
            className={cn(inputClass, "w-auto min-w-[160px] whitespace-nowrap pr-8")}
          >
            {MONTHS_PT.map(([num, name]) => (
              <option key={num} value={String(num)}>
                {name}
              </option>
            ))}
          </select>

          <select
            aria-label="Selecionar ano"
            value={String(selectedYear)}
            onChange={(e) => setSelectedYear(Number(e.target.value))}
            className={cn(inputClass, "w-auto min-w-[110px] whitespace-nowrap pr-8")}
          >
            {availableYears.map((y) => (
              <option key={y} value={String(y)}>
                {y}
              </option>
            ))}
          </select>

          <Button
            className="shrink-0 whitespace-nowrap"
            onClick={() => void loadSpreadsheet(selectedYear, selectedMonth, false)}
            disabled={loading}
          >
            <RefreshCw
              className={cn("mr-2 h-4 w-4", (loading || syncing) && "animate-spin")}
            />
            Atualizar
          </Button>

          <Button
            variant="emerald"
            className="shrink-0 whitespace-nowrap"
            disabled={!hasAnyData || busyKey === `dl-${selectedYear}-${selectedMonth}`}
            onClick={() => void handleDownload(selectedYear, selectedMonth, periodLabel)}
          >
            <Download className="mr-2 h-4 w-4" />
            {busyKey === `dl-${selectedYear}-${selectedMonth}`
              ? "Exportando..."
              : "Exportar Excel"}
          </Button>

          <Button
            variant={sectionView === "reports" ? "emerald" : "default"}
            className="shrink-0 whitespace-nowrap"
            onClick={() =>
              setSectionView((v) => (v === "reports" ? "spreadsheet" : "reports"))
            }
          >
            <BarChart3 className="mr-2 h-4 w-4" />
            Relatórios
          </Button>
        </div>
      </div>

      {isViewer && (
        <FormAlert variant="info">
          Modo visualização (<strong>Viewer</strong>): você tem acesso de leitura à
          planilha online, relatórios e registros autorizados da sua conta.
        </FormAlert>
      )}
      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      {/* ÁREA INCORPORADA: RELATÓRIOS ou PLANILHA ONLINE */}
      {sectionView === "reports" ? (
        <ReportsPanel sharedYear={selectedYear} sharedMonth={selectedMonth} />
      ) : (
        <>
          <Card padded={false} className="border-[#E1E7EC]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E1E7EC] bg-[#F5F7F9] px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#1B2A38] text-white">
                  <FileSpreadsheet className="h-4 w-4" />
                </span>
                <span className="text-sm font-bold text-[#1B2A38]">
                  Planilha — {periodLabel}
                </span>
                <span className="hidden text-[#CBD5E1] sm:inline">|</span>
                <div className="flex flex-wrap items-center gap-4 text-xs">
                  <span className="text-[#16A36A]">
                    Entradas:{" "}
                    <strong>
                      {formatCurrencyBRL(sheetData?.total_received ?? "0.00")}
                    </strong>
                  </span>
                  <span className="text-[#E05265]">
                    Saídas:{" "}
                    <strong>
                      {formatCurrencyBRL(sheetData?.total_spent ?? "0.00")}
                    </strong>
                  </span>
                  <span
                    className={cn(
                      Number(sheetData?.balance ?? 0) >= 0
                        ? "text-[#1B2A38]"
                        : "text-[#E05265]"
                    )}
                  >
                    Saldo:{" "}
                    <strong>
                      {formatCurrencyBRL(sheetData?.balance ?? "0.00")}
                    </strong>
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab("entries")}
                  className={cn(
                    "rounded-xl border px-3.5 py-1.5 text-xs font-semibold uppercase tracking-wide transition-colors",
                    activeTab === "entries"
                      ? "border-[#1B2A38] bg-[#1B2A38] text-white shadow-sm"
                      : "border-[#E1E7EC] bg-white text-[#718096] hover:bg-[#EAF0F3] hover:text-[#1B2A38]"
                  )}
                >
                  LANÇAMENTOS ({entries.length})
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("installments")}
                  className={cn(
                    "rounded-xl border px-3.5 py-1.5 text-xs font-semibold uppercase tracking-wide transition-colors",
                    activeTab === "installments"
                      ? "border-[#1B2A38] bg-[#1B2A38] text-white shadow-sm"
                      : "border-[#E1E7EC] bg-white text-[#718096] hover:bg-[#EAF0F3] hover:text-[#1B2A38]"
                  )}
                >
                  PAGAMENTOS PARCELADOS ({installments.length})
                </button>
                {!isViewer && hasAnyData && (
                  <Button
                    variant="ghost"
                    className="h-8 px-2.5 text-xs"
                    title="Sincronizar arquivo Excel com o banco"
                    disabled={busyKey === `rb-${selectedYear}-${selectedMonth}`}
                    onClick={() =>
                      void handleRebuild(selectedYear, selectedMonth, periodLabel)
                    }
                  >
                    <RefreshCw
                      className={cn(
                        "h-3.5 w-3.5",
                        busyKey === `rb-${selectedYear}-${selectedMonth}` &&
                          "animate-spin"
                      )}
                    />
                  </Button>
                )}
              </div>
            </div>

            {loading && !sheetData ? (
              <div className="p-10 text-center text-sm text-[#718096]">
                Carregando planilha de {periodLabel}...
              </div>
            ) : activeTab === "entries" ? (
              <div className="max-h-[540px] overflow-auto bg-white">
                <table className="w-full min-w-[980px] border-collapse text-left text-xs">
                  <thead className="sticky top-0 z-10 bg-[#1B2A38] text-[11px] uppercase tracking-wider text-white">
                    <tr>
                      <th className="w-10 border-b border-r border-white/15 px-2.5 py-3 text-center font-mono text-white/65">
                        #
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Pagador / Origem
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Data e horário
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 text-right font-semibold whitespace-nowrap">
                        Valor
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Recebedor / Destinatário
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 text-center font-semibold whitespace-nowrap">
                        Pago
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Identificador da transação
                      </th>
                      <th className="border-b border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Referência
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {entries.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="border-b border-[#E1E7EC] px-4 py-12 text-center text-[#718096]"
                        >
                          Nenhum lançamento confirmado em{" "}
                          <strong className="text-[#1B2A38]">{periodLabel}</strong>.
                          {!isViewer && (
                            <>
                              {" "}
                              Confirme comprovantes em{" "}
                              <Link
                                href="/comprovantes"
                                className="font-semibold text-[#1B2A38] underline"
                              >
                                Comprovantes
                              </Link>{" "}
                              para que apareçam automaticamente aqui.
                            </>
                          )}
                        </td>
                      </tr>
                    ) : (
                      entries.map((row, idx) => {
                        const isReceived = row.movement_type === "pix_received";
                        const dateStr = formatIsoDateForLocale(row.entry_date);
                        const timeStr = row.entry_time
                          ? formatTime24h(row.entry_time)
                          : "";
                        const dateTimeDisplay = timeStr
                          ? `${dateStr} ${timeStr}`
                          : dateStr;
                        return (
                          <tr
                            key={row.id}
                            className={cn(
                              "transition-colors hover:bg-[#EAF0F3]/60",
                              idx % 2 === 1 ? "bg-[#F5F7F9]/65" : "bg-white"
                            )}
                          >
                            <td className="border-b border-r border-[#E1E7EC] bg-[#F5F7F9] px-2.5 py-2.5 text-center font-mono text-[11px] text-[#718096]">
                              {idx + 1}
                            </td>
                            <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-semibold text-[#1B2A38]">
                              {row.payer_name}
                            </td>
                            <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-mono text-[#1B2A38] whitespace-nowrap">
                              {dateTimeDisplay}
                            </td>
                            <td
                              className={cn(
                                "border-b border-r border-[#E1E7EC] px-3 py-2.5 text-right font-mono font-bold whitespace-nowrap",
                                isReceived ? "text-[#16A36A]" : "text-[#E05265]"
                              )}
                            >
                              {isReceived ? "+" : "-"}
                              {formatCurrencyBRL(row.amount)}
                            </td>
                            <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 text-[#1B2A38]">
                              {row.receiver_name}
                            </td>
                            <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 text-center whitespace-nowrap">
                              <span
                                className={cn(
                                  "inline-block rounded-full border px-2.5 py-0.5 text-[10px] font-semibold",
                                  row.paid === "Sim"
                                    ? "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]"
                                    : "border-[#E8AD42]/40 bg-[#FEF6E7] text-[#9A6700]"
                                )}
                              >
                                {row.paid}
                              </span>
                            </td>
                            <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-mono text-[11px] text-[#263B4D]">
                              {row.transaction_id}
                            </td>
                            <td className="border-b border-[#E1E7EC] px-3 py-2.5 text-[#718096]">
                              {row.reference}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                  {entries.length > 0 && (
                    <tfoot className="sticky bottom-0 bg-[#EAF0F3] text-xs font-bold text-[#1B2A38]">
                      <tr>
                        <td
                          colSpan={3}
                          className="border-t border-r border-[#CBD5E1] px-3 py-2.5 text-right uppercase tracking-wider text-[#263B4D]"
                        >
                          Saldo do mês ({entries.length}{" "}
                          {entries.length === 1 ? "lançamento" : "lançamentos"})
                        </td>
                        <td
                          className={cn(
                            "border-t border-r border-[#CBD5E1] px-3 py-2.5 text-right font-mono whitespace-nowrap",
                            Number(sheetData?.balance ?? 0) >= 0
                              ? "text-[#16A36A]"
                              : "text-[#E05265]"
                          )}
                        >
                          {formatCurrencyBRL(sheetData?.balance ?? "0.00")}
                        </td>
                        <td
                          colSpan={4}
                          className="border-t border-[#CBD5E1] px-3 py-2.5 font-medium text-[#263B4D]"
                        >
                          Entradas:{" "}
                          {formatCurrencyBRL(sheetData?.total_received ?? "0.00")} ·
                          Saídas:{" "}
                          {formatCurrencyBRL(sheetData?.total_spent ?? "0.00")}
                        </td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            ) : (
              <div className="max-h-[540px] overflow-auto bg-white">
                <table className="w-full min-w-[920px] border-collapse text-left text-xs">
                  <thead className="sticky top-0 z-10 bg-[#1B2A38] text-[11px] uppercase tracking-wider text-white">
                    <tr>
                      <th className="w-10 border-b border-r border-white/15 px-2.5 py-3 text-center font-mono text-white/65">
                        #
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Nome da dívida
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 text-center font-semibold whitespace-nowrap">
                        Parcela
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Vencimento
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 text-right font-semibold whitespace-nowrap">
                        Valor da parcela
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 text-center font-semibold whitespace-nowrap">
                        Status
                      </th>
                      <th className="border-b border-r border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Data do pagamento
                      </th>
                      <th className="border-b border-white/15 px-3 py-3 font-semibold whitespace-nowrap">
                        Observações
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {installments.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="border-b border-[#E1E7EC] px-4 py-12 text-center text-[#718096]"
                        >
                          Nenhuma parcela prevista em{" "}
                          <strong className="text-[#1B2A38]">{periodLabel}</strong>.
                        </td>
                      </tr>
                    ) : (
                      installments.map((inst, idx) => (
                        <tr
                          key={inst.id}
                          className={cn(
                            "transition-colors hover:bg-[#EAF0F3]/60",
                            idx % 2 === 1 ? "bg-[#F5F7F9]/65" : "bg-white"
                          )}
                        >
                          <td className="border-b border-r border-[#E1E7EC] bg-[#F5F7F9] px-2.5 py-2.5 text-center font-mono text-[11px] text-[#718096]">
                            {idx + 1}
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-semibold text-[#1B2A38]">
                            {inst.debt_name}
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 text-center font-mono text-[#263B4D] whitespace-nowrap">
                            {inst.installment_number}/{inst.total_installments}
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-mono text-[#1B2A38] whitespace-nowrap">
                            {formatIsoDateForLocale(inst.due_date)}
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 text-right font-mono font-bold text-[#1B2A38] whitespace-nowrap">
                            {formatCurrencyBRL(inst.amount)}
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 text-center whitespace-nowrap">
                            <span
                              className={cn(
                                "inline-block rounded-full border px-2.5 py-0.5 text-[10px] font-semibold",
                                INST_STATUS_STYLE[inst.status] ??
                                  "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                              )}
                            >
                              {inst.status_label}
                            </span>
                          </td>
                          <td className="border-b border-r border-[#E1E7EC] px-3 py-2.5 font-mono text-[#718096] whitespace-nowrap">
                            {inst.paid_date
                              ? formatIsoDateForLocale(inst.paid_date)
                              : "—"}
                          </td>
                          <td className="border-b border-[#E1E7EC] px-3 py-2.5 text-[#718096]">
                            {inst.notes || "—"}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                  {installments.length > 0 && (
                    <tfoot className="sticky bottom-0 bg-[#EAF0F3] text-xs font-bold text-[#1B2A38]">
                      <tr>
                        <td
                          colSpan={4}
                          className="border-t border-r border-[#CBD5E1] px-3 py-2.5 text-right uppercase tracking-wider text-[#263B4D]"
                        >
                          Total em parcelas ({installments.length})
                        </td>
                        <td className="border-t border-r border-[#CBD5E1] px-3 py-2.5 text-right font-mono text-[#1B2A38] whitespace-nowrap">
                          {formatCurrencyBRL(totalInstallmentsAmount)}
                        </td>
                        <td
                          colSpan={3}
                          className="border-t border-[#CBD5E1] px-3 py-2.5 font-medium text-[#263B4D]"
                        >
                          Pagas:{" "}
                          {installments.filter((i) => i.status === "paid").length} ·
                          Pendentes:{" "}
                          {
                            installments.filter((i) => i.status === "pending")
                              .length
                          }{" "}
                          · Atrasadas:{" "}
                          {
                            installments.filter((i) => i.status === "overdue")
                              .length
                          }
                        </td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            )}
          </Card>

          {/* Atalho rápido para outros meses — grade uniforme */}
          {availableMonths.length > 0 && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#718096]">
                  Meses com movimentações registradas
                </h2>
                <span className="text-xs text-[#718096]">
                  Clique em um mês para abrir sua planilha acima
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">
                {availableMonths.map((item) => {
                  const isSelected =
                    item.year === selectedYear && item.month === selectedMonth;
                  return (
                    <button
                      key={`${item.year}-${item.month}`}
                      type="button"
                      onClick={() => {
                        setSelectedYear(item.year);
                        setSelectedMonth(item.month);
                      }}
                      className={cn(
                        "flex h-[78px] w-full flex-col items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-center shadow-sm transition-all",
                        isSelected
                          ? "border-[#1B2A38] bg-[#1B2A38] text-white"
                          : "border-[#E1E7EC] bg-white text-[#1B2A38] hover:border-[#344B5D]/40 hover:bg-[#EAF0F3]"
                      )}
                    >
                      <div className="flex w-full items-center justify-center gap-1.5">
                        <Calendar
                          className={cn(
                            "h-3.5 w-3.5 shrink-0",
                            isSelected ? "text-white" : "text-[#263B4D]"
                          )}
                        />
                        <span className="truncate text-xs font-semibold">
                          {item.month_label}
                        </span>
                      </div>
                      <span
                        className={cn(
                          "rounded-md px-2 py-0.5 font-mono text-[10px]",
                          isSelected
                            ? "bg-white/15 text-white"
                            : "bg-[#F5F7F9] text-[#718096]"
                        )}
                      >
                        {item.pix_count} lanç. · {item.installments_total} parc.
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function PlanilhasPage() {
  return (
    <Suspense
      fallback={
        <div className="p-6 text-sm text-[#718096]">Carregando planilhas...</div>
      }
    >
      <PlanilhasContent />
    </Suspense>
  );
}

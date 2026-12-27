"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  Filter,
  PieChart as PieChartIcon,
  RefreshCw,
  Scale,
  Wallet,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatCurrencyBRL,
  formatDateTimeForLocale,
  formatIsoDateForLocale,
  formatTime24h,
  parseLocaleDateInput,
} from "@/lib/date-locale";
import {
  downloadReportBlob,
  getReportsSummary,
  subscribeFinanceDataChanged,
  type ReportFilters,
  type ReportSummary,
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

export function ReportsPanel({
  sharedYear,
  sharedMonth,
}: {
  sharedYear?: number;
  sharedMonth?: number;
}) {
  const [dateFromInput, setDateFromInput] = useState("");
  const [dateToInput, setDateToInput] = useState("");
  const [selectedMonth, setSelectedMonth] = useState(
    sharedMonth ? String(sharedMonth) : ""
  );
  const [selectedYear, setSelectedYear] = useState(
    sharedYear ? String(sharedYear) : ""
  );
  const [movementType, setMovementType] = useState("");
  const [page, setPage] = useState(1);

  const [appliedFilters, setAppliedFilters] = useState<ReportFilters>({
    year: sharedYear,
    month: sharedMonth,
    page: 1,
    pageSize: 15,
  });

  const [report, setReport] = useState<ReportSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Sincroniza quando o usuário muda Mês/Ano no cabeçalho de Planilhas
  useEffect(() => {
    if (sharedYear !== undefined || sharedMonth !== undefined) {
      setSelectedYear(sharedYear ? String(sharedYear) : "");
      setSelectedMonth(sharedMonth ? String(sharedMonth) : "");
      setDateFromInput("");
      setDateToInput("");
      setPage(1);
      setAppliedFilters((prev) => ({
        ...prev,
        dateFrom: undefined,
        dateTo: undefined,
        year: sharedYear,
        month: sharedMonth,
        page: 1,
      }));
    }
  }, [sharedYear, sharedMonth]);

  const loadReport = useCallback(
    async (filters: ReportFilters, silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await getReportsSummary(filters);
        setReport(data);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Erro ao carregar relatório financeiro."
        );
      } finally {
        if (!silent) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadReport(appliedFilters, false);
  }, [appliedFilters, loadReport]);

  useEffect(() => {
    const unsub = subscribeFinanceDataChanged(() => {
      void loadReport(appliedFilters, true);
    });
    return unsub;
  }, [appliedFilters, loadReport]);

  const handleApplyFilters = (e?: React.FormEvent) => {
    e?.preventDefault();
    setError(null);
    const pFrom = parseLocaleDateInput(dateFromInput);
    if (pFrom.error) {
      setError(`Período inicial: ${pFrom.error}`);
      return;
    }
    const pTo = parseLocaleDateInput(dateToInput);
    if (pTo.error) {
      setError(`Período final: ${pTo.error}`);
      return;
    }
    setPage(1);
    setAppliedFilters({
      dateFrom: pFrom.iso ?? undefined,
      dateTo: pTo.iso ?? undefined,
      year: selectedYear ? Number(selectedYear) : undefined,
      month: selectedMonth ? Number(selectedMonth) : undefined,
      movementType: movementType || undefined,
      page: 1,
      pageSize: 15,
    });
  };

  const handleClearFilters = () => {
    setDateFromInput("");
    setDateToInput("");
    setSelectedMonth("");
    setSelectedYear("");
    setMovementType("");
    setPage(1);
    setError(null);
    setAppliedFilters({ page: 1, pageSize: 15 });
  };

  const handlePageChange = (nextPage: number) => {
    setPage(nextPage);
    setAppliedFilters((prev) => ({ ...prev, page: nextPage }));
  };

  const handleExport = async (format: "csv" | "xlsx") => {
    setExporting(format);
    setError(null);
    setNotice(null);
    try {
      const blob = await downloadReportBlob(format, appliedFilters);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `relatorio-finance-os.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(`Relatório exportado em ${format.toUpperCase()} com sucesso.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao exportar relatório."
      );
    } finally {
      setExporting(null);
    }
  };

  const pie = report?.pie;
  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  const positiveStroke =
    pie && pie.total_count > 0 ? (pie.positive_pct / 100) * circumference : 0;
  const negativeStroke =
    pie && pie.total_count > 0 ? (pie.negative_pct / 100) * circumference : 0;

  const balanceNum = Number(report?.balance ?? 0);
  const availableYears = report?.available_years ?? [new Date().getFullYear()];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight text-[#1B2A38]">
            Relatórios financeiros — {report?.period_label ?? "Período selecionado"}
          </h2>
          <p className="text-xs text-[#718096]">
            Analise suas movimentações financeiras, acompanhe resultados e exporte em CSV ou XLSX.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            onClick={() => void loadReport(appliedFilters, false)}
            disabled={loading}
          >
            <RefreshCw className={cn("mr-1.5 h-3.5 w-3.5", loading && "animate-spin")} />
            Atualizar
          </Button>
          <Button
            size="sm"
            onClick={() => void handleExport("csv")}
            disabled={exporting !== null}
          >
            <Download className="mr-1.5 h-3.5 w-3.5" />
            {exporting === "csv" ? "Exportando..." : "Exportar CSV"}
          </Button>
          <Button
            size="sm"
            variant="emerald"
            onClick={() => void handleExport("xlsx")}
            disabled={exporting !== null}
          >
            <FileSpreadsheet className="mr-1.5 h-3.5 w-3.5" />
            {exporting === "xlsx" ? "Exportando..." : "Exportar XLSX"}
          </Button>
        </div>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      {/* Filtros avançados */}
      <Card className="p-5">
        <div className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#718096]">
          <Filter className="h-3.5 w-3.5" />
          Filtros do relatório
        </div>
        <form
          onSubmit={handleApplyFilters}
          className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6"
        >
          <div className="space-y-1">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-[#718096]">
              Período inicial
            </label>
            <input
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={dateFromInput}
              onChange={(e) => setDateFromInput(e.target.value)}
              className={inputClass}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-[#718096]">
              Período final
            </label>
            <input
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={dateToInput}
              onChange={(e) => setDateToInput(e.target.value)}
              className={inputClass}
            />
          </div>
          <div className="space-y-1">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-[#718096]">
              Mês
            </label>
            <select
              aria-label="Mês do relatório"
              value={selectedMonth}
              onChange={(e) => setSelectedMonth(e.target.value)}
              className={inputClass}
            >
              <option value="">Todos os meses</option>
              {MONTHS_PT.map(([num, name]) => (
                <option key={num} value={String(num)}>
                  {name}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-[#718096]">
              Ano
            </label>
            <select
              aria-label="Ano do relatório"
              value={selectedYear}
              onChange={(e) => setSelectedYear(e.target.value)}
              className={inputClass}
            >
              <option value="">Todos os anos</option>
              {availableYears.map((y) => (
                <option key={y} value={String(y)}>
                  {y}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-[#718096]">
              Movimentação
            </label>
            <select
              aria-label="Tipo de movimentação"
              value={movementType}
              onChange={(e) => setMovementType(e.target.value)}
              className={inputClass}
            >
              <option value="">Todas</option>
              <option value="pix_received">Recebimentos</option>
              <option value="pix_sent">Pagamentos enviados</option>
            </select>
          </div>
          <div className="flex items-end gap-2">
            <Button type="submit" variant="emerald" className="flex-1">
              Filtrar
            </Button>
            <Button type="button" variant="ghost" onClick={handleClearFilters}>
              Limpar
            </Button>
          </div>
        </form>
      </Card>

      {/* 6 Indicadores financeiros */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Total recebido</span>
            <ArrowDownLeft className="h-4 w-4 text-[#16A36A]" />
          </div>
          <p className="mt-2 text-lg font-bold text-[#16A36A]">
            {formatCurrencyBRL(report?.total_received ?? "0.00")}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Total enviado</span>
            <ArrowUpRight className="h-4 w-4 text-[#E05265]" />
          </div>
          <p className="mt-2 text-lg font-bold text-[#E05265]">
            {formatCurrencyBRL(report?.total_sent ?? "0.00")}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Saldo do período</span>
            <Scale className="h-4 w-4 text-[#1B2A38]" />
          </div>
          <p
            className={cn(
              "mt-2 text-lg font-bold",
              balanceNum >= 0 ? "text-[#16A36A]" : "text-[#E05265]"
            )}
          >
            {formatCurrencyBRL(report?.balance ?? "0.00")}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Transações</span>
            <Wallet className="h-4 w-4 text-[#1B2A38]" />
          </div>
          <p className="mt-2 text-lg font-bold text-[#1B2A38]">
            {report?.total_transactions ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Recebimentos</span>
            <ArrowDownLeft className="h-4 w-4 text-[#16A36A]" />
          </div>
          <p className="mt-2 text-lg font-bold text-[#1B2A38]">
            {report?.received_count ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[#718096]">
            <span>Pagamentos</span>
            <ArrowUpRight className="h-4 w-4 text-[#E05265]" />
          </div>
          <p className="mt-2 text-lg font-bold text-[#1B2A38]">
            {report?.sent_count ?? 0}
          </p>
        </Card>
      </div>

      {/* Gráfico de Pizza + Processamento de Comprovantes */}
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="p-6 lg:col-span-5">
          <div className="mb-4 flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
              <PieChartIcon className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-base font-bold text-[#1B2A38]">
                Distribuição de movimentações
              </h3>
              <p className="text-xs text-[#718096]">
                Porcentagem baseada na quantidade de transações confirmadas
              </p>
            </div>
          </div>

          {!pie || pie.total_count === 0 ? (
            <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-[#E1E7EC] bg-[#F5F7F9] text-center">
              <p className="text-sm font-medium text-[#718096]">
                Sem transações confirmadas no período selecionado.
              </p>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-6 sm:flex-row sm:justify-around">
              <div className="relative flex h-40 w-40 items-center justify-center">
                <svg
                  viewBox="0 0 140 140"
                  className="h-40 w-40 -rotate-90"
                  aria-label="Gráfico de distribuição de movimentações"
                >
                  <circle
                    cx="70"
                    cy="70"
                    r={radius}
                    fill="none"
                    stroke="#EAF0F3"
                    strokeWidth="22"
                  />
                  {pie.positive_count > 0 && (
                    <circle
                      cx="70"
                      cy="70"
                      r={radius}
                      fill="none"
                      stroke="#16A36A"
                      strokeWidth="22"
                      strokeDasharray={`${positiveStroke} ${circumference}`}
                      strokeDashoffset={0}
                    />
                  )}
                  {pie.negative_count > 0 && (
                    <circle
                      cx="70"
                      cy="70"
                      r={radius}
                      fill="none"
                      stroke="#E05265"
                      strokeWidth="22"
                      strokeDasharray={`${negativeStroke} ${circumference}`}
                      strokeDashoffset={-positiveStroke}
                    />
                  )}
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                  <span className="text-xl font-bold text-[#1B2A38]">
                    {pie.total_count}
                  </span>
                  <span className="text-[10px] font-semibold uppercase text-[#718096]">
                    transações
                  </span>
                </div>
              </div>

              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-3">
                  <span className="h-3.5 w-3.5 rounded-full bg-[#16A36A]" />
                  <div>
                    <p className="font-bold text-[#1B2A38]">
                      Recebimentos: {pie.positive_pct.toFixed(1)}%
                    </p>
                    <p className="text-xs text-[#718096]">
                      {pie.positive_count} transação(ões) positiva(s)
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <span className="h-3.5 w-3.5 rounded-full bg-[#E05265]" />
                  <div>
                    <p className="font-bold text-[#1B2A38]">
                      Pagamentos enviados: {pie.negative_pct.toFixed(1)}%
                    </p>
                    <p className="text-xs text-[#718096]">
                      {pie.negative_count} transação(ões) negativa(s)
                    </p>
                  </div>
                </div>
              </div>
            </div>
          )}
        </Card>

        <Card className="p-6 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
                <FileText className="h-4 w-4" />
              </span>
              <div>
                <h3 className="text-base font-bold text-[#1B2A38]">
                  Comprovantes processados e pendentes
                </h3>
                <p className="text-xs text-[#718096]">
                  Acompanhamento de processamento e conferência humana
                </p>
              </div>
            </div>
            <Link
              href="/comprovantes"
              className="text-xs font-semibold text-[#263B4D] hover:underline"
            >
              Abrir Comprovantes →
            </Link>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
            {[
              {
                label: "Total cadastrados",
                val: report?.documents.total_documents ?? 0,
                icon: FileText,
                tone: "text-[#1B2A38] bg-[#EAF0F3]",
              },
              {
                label: "Processados",
                val: report?.documents.processed_count ?? 0,
                icon: CheckCircle2,
                tone: "text-[#263B4D] bg-[#EAF0F3]",
              },
              {
                label: "Aguardando conferência",
                val: report?.documents.pending_review_count ?? 0,
                icon: Clock,
                tone: "text-[#9A6700] bg-[#FEF6E7]",
              },
              {
                label: "Confirmados",
                val: report?.documents.confirmed_count ?? 0,
                icon: CheckCircle2,
                tone: "text-[#16A36A] bg-[#E8F7F0]",
              },
              {
                label: "Com falha",
                val: report?.documents.failed_count ?? 0,
                icon: AlertTriangle,
                tone: "text-[#E05265] bg-[#FDECEE]",
              },
              {
                label: "Possíveis duplicidades",
                val: report?.documents.possible_duplicates_count ?? 0,
                icon: Copy,
                tone: "text-[#9A6700] bg-[#FEF6E7]",
              },
            ].map((stat) => {
              const Icon = stat.icon;
              return (
                <div
                  key={stat.label}
                  className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold text-[#718096]">
                      {stat.label}
                    </span>
                    <span
                      className={cn(
                        "flex h-7 w-7 items-center justify-center rounded-lg",
                        stat.tone
                      )}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                  </div>
                  <p className="mt-2 text-2xl font-bold text-[#1B2A38]">
                    {stat.val}
                  </p>
                </div>
              );
            })}
          </div>
        </Card>
      </div>

      {/* Possíveis Duplicidades */}
      <Card className="p-6">
        <div className="mb-4 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#FEF6E7] text-[#9A6700]">
            <Copy className="h-4 w-4" />
          </span>
          <div>
            <h3 className="text-base font-bold text-[#1B2A38]">
              Possíveis duplicidades ({report?.possible_duplicates.length ?? 0})
            </h3>
            <p className="text-xs text-[#718096]">
              A decisão sobre cada comprovante sinalizado permanece sob conferência humana
            </p>
          </div>
        </div>

        {!report || report.possible_duplicates.length === 0 ? (
          <p className="rounded-xl bg-[#F5F7F9] px-4 py-5 text-center text-xs text-[#718096]">
            Nenhuma possível duplicidade identificada no período selecionado.
          </p>
        ) : (
          <div className="space-y-2.5">
            {report.possible_duplicates.map((dup) => (
              <div
                key={dup.document_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E8AD42]/40 bg-[#FEF6E7]/60 px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold text-[#1B2A38]">
                    {dup.original_filename}
                  </p>
                  <p className="text-xs text-[#718096]">
                    Identificado em {formatDateTimeForLocale(dup.identified_at)} ·{" "}
                    Valor:{" "}
                    <strong>
                      {dup.amount ? formatCurrencyBRL(dup.amount) : "—"}
                    </strong>
                    {dup.related_documents.length > 0 && (
                      <>
                        {" "}
                        · Relacionado a:{" "}
                        {dup.related_documents
                          .map((r) => r.original_filename)
                          .join(", ")}
                      </>
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-2.5">
                  <span className="rounded-full bg-[#FEF6E7] px-2.5 py-0.5 text-[11px] font-semibold text-[#9A6700]">
                    Aguardando análise
                  </span>
                  <Link
                    href={`/comprovantes?doc=${dup.document_id}`}
                    className="rounded-xl bg-[#1B2A38] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#263B4D]"
                  >
                    Analisar comprovante
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Histórico de Movimentações */}
      <Card padded={false}>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E1E7EC] px-5 py-4">
          <div>
            <h3 className="text-base font-bold text-[#1B2A38]">
              Histórico de movimentações
            </h3>
            <p className="text-xs text-[#718096]">
              {report?.total_history ?? 0} registro(s) confirmado(s) no período
            </p>
          </div>
          {report && report.total_pages > 1 && (
            <div className="flex items-center gap-2 text-xs text-[#718096]">
              <Button
                size="sm"
                disabled={page <= 1}
                onClick={() => handlePageChange(page - 1)}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span>
                Página <strong>{report.page}</strong> de{" "}
                <strong>{report.total_pages}</strong>
              </span>
              <Button
                size="sm"
                disabled={page >= report.total_pages}
                onClick={() => handlePageChange(page + 1)}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] border-collapse text-left text-xs">
            <thead className="bg-[#1B2A38] text-[11px] uppercase tracking-wider text-white">
              <tr>
                <th className="px-4 py-3 font-semibold">Data e horário</th>
                <th className="px-4 py-3 font-semibold">Pagador / Origem</th>
                <th className="px-4 py-3 font-semibold">Recebedor / Destinatário</th>
                <th className="px-4 py-3 font-semibold">Tipo de movimentação</th>
                <th className="px-4 py-3 text-right font-semibold">Valor</th>
                <th className="px-4 py-3 font-semibold">Identificador da transação</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E1E7EC]">
              {!report || report.history.length === 0 ? (
                <tr>
                  <td
                    colSpan={6}
                    className="px-4 py-10 text-center text-sm text-[#718096]"
                  >
                    Nenhuma movimentação confirmada encontrada para os filtros selecionados.
                  </td>
                </tr>
              ) : (
                report.history.map((row) => {
                  const isRec = row.movement_type === "pix_received";
                  const datePart = formatIsoDateForLocale(row.entry_date);
                  const timePart = row.entry_time ? formatTime24h(row.entry_time) : "";
                  return (
                    <tr
                      key={row.id}
                      className="transition-colors hover:bg-[#EAF0F3]/60"
                    >
                      <td className="whitespace-nowrap px-4 py-3 font-mono text-[#1B2A38]">
                        {timePart ? `${datePart} ${timePart}` : datePart}
                      </td>
                      <td className="px-4 py-3 font-semibold text-[#1B2A38]">
                        {row.payer_name}
                      </td>
                      <td className="px-4 py-3 text-[#1B2A38]">
                        {row.receiver_name}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <span
                          className={cn(
                            "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-semibold",
                            isRec
                              ? "bg-[#E8F7F0] text-[#16A36A]"
                              : "bg-[#FDECEE] text-[#E05265]"
                          )}
                        >
                          {isRec ? (
                            <ArrowDownLeft className="h-3 w-3" />
                          ) : (
                            <ArrowUpRight className="h-3 w-3" />
                          )}
                          {isRec ? "Recebimento" : "Pagamento enviado"}
                        </span>
                      </td>
                      <td
                        className={cn(
                          "whitespace-nowrap px-4 py-3 text-right font-mono font-bold",
                          isRec ? "text-[#16A36A]" : "text-[#E05265]"
                        )}
                      >
                        {isRec ? "+" : "-"}
                        {formatCurrencyBRL(row.amount)}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-[#263B4D]">
                        {row.transaction_id}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

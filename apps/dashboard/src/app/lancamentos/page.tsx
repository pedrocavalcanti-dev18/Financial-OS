"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowDownLeft,
  ArrowUpRight,
  CheckCircle2,
  Eye,
  FileSpreadsheet,
  FileText,
  Filter,
  History,
  RefreshCw,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DebtsSection } from "@/components/debts-section";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatDateTimeForLocale,
  formatIsoDateForLocale,
  formatTime24h,
  getSystemLocale,
  parseLocaleDateInput,
} from "@/lib/date-locale";
import {
  listExportHistory,
  listFinancialEntries,
  type ExportHistoryItem,
  type FinancialEntry,
  type FinancialEntryFilters,
  type FinancialSummary,
} from "@/lib/finance-api";

const STATUS_LABELS: Record<string, string> = {
  exported: "Exportado",
  pending: "Pendente",
  failed: "Falha",
};

const STATUS_STYLES: Record<string, string> = {
  exported: "border-[#16A36A]/35 bg-[#E8F7F0] text-[#16A36A]",
  pending: "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]",
  failed: "border-red-500/30 bg-[#FDECEE] text-[#E05265]",
};

const EXPORT_STATUS_LABELS: Record<string, string> = {
  completed: "Concluída",
  processing: "Processando",
  pending: "Pendente",
  failed: "Falha",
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

export default function LancamentosPage() {
  const [activeTab, setActiveTab] = useState<"pix" | "debts">("pix");
  const [locale, setLocale] = useState("pt-BR");
  const [entries, setEntries] = useState<FinancialEntry[]>([]);
  const [summary, setSummary] = useState<FinancialSummary | null>(null);
  const [exportHistory, setExportHistory] = useState<ExportHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedEntry, setSelectedEntry] = useState<FinancialEntry | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const [filters, setFilters] = useState({
    dateFrom: "",
    dateTo: "",
    movementType: "",
    institution: "",
    status: "",
  });
  const [appliedFilters, setAppliedFilters] = useState({
    dateFrom: "",
    dateTo: "",
    movementType: "",
    institution: "",
    status: "",
  });

  useEffect(() => {
    setLocale(getSystemLocale());
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const apiFilters: FinancialEntryFilters = {
        dateFrom: appliedFilters.dateFrom || undefined,
        dateTo: appliedFilters.dateTo || undefined,
        movementType: appliedFilters.movementType || undefined,
        institution: appliedFilters.institution || undefined,
        status: appliedFilters.status || undefined,
      };
      const [listData, historyData] = await Promise.all([
        listFinancialEntries(apiFilters),
        listExportHistory(),
      ]);
      setEntries(listData.entries);
      setSummary(listData.summary);
      setExportHistory(historyData);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Erro ao carregar lançamentos financeiros"
      );
    } finally {
      setLoading(false);
    }
  }, [appliedFilters]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const applyFilters = () => {
    setError(null);
    const parsedFrom = parseLocaleDateInput(filters.dateFrom);
    if (parsedFrom.error) {
      setError(`Data inicial: ${parsedFrom.error}`);
      return;
    }
    const parsedTo = parseLocaleDateInput(filters.dateTo);
    if (parsedTo.error) {
      setError(`Data final: ${parsedTo.error}`);
      return;
    }
    if (parsedFrom.iso && parsedTo.iso && parsedFrom.iso > parsedTo.iso) {
      setError("Data inicial deve ser anterior ou igual à data final.");
      return;
    }
    setAppliedFilters({
      ...filters,
      dateFrom: parsedFrom.iso ?? "",
      dateTo: parsedTo.iso ?? "",
    });
  };

  const clearFilters = () => {
    const empty = {
      dateFrom: "",
      dateTo: "",
      movementType: "",
      institution: "",
      status: "",
    };
    setFilters(empty);
    setAppliedFilters(empty);
  };

  return (
    <div className="space-y-5 sm:space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold text-[#1B2A38]">Lançamentos</h1>
          <p className="mt-1 text-sm text-[#718096]">
            Consulte seus lançamentos confirmados e gerencie dívidas parceladas.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="ghost"
            onClick={() => setShowHistory((v) => !v)}
          >
            <History className="mr-2 h-4 w-4" />
            Histórico de exportações ({exportHistory.length})
          </Button>
          <Link
            href="/planilhas"
            className="inline-flex items-center gap-2 rounded-lg border border-[#1B2A38]/40/60 bg-[#E8F7F0] px-3 py-2 text-xs font-medium text-[#16A36A] hover:bg-emerald-dark/25"
          >
            <FileSpreadsheet className="h-4 w-4" />
            Abrir Planilhas
          </Link>
          <Button onClick={() => void loadData()} disabled={loading}>
            <RefreshCw
              className={cn("mr-2 h-4 w-4", loading && "animate-spin")}
            />
            Atualizar
          </Button>
        </div>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      <div className="flex flex-wrap gap-2 border-b border-border/70 pb-3">
        <button
          type="button"
          onClick={() => setActiveTab("pix")}
          className={cn(
            "rounded-lg border px-4 py-2 text-xs font-semibold uppercase tracking-wider transition-colors",
            activeTab === "pix"
              ? "border-[#1B2A38]/40 bg-[#E8F7F0] text-[#16A36A]"
              : "border-border bg-[#F5F7F9] text-[#718096] hover:text-[#1B2A38]"
          )}
        >
          Lançamentos
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("debts")}
          className={cn(
            "rounded-lg border px-4 py-2 text-xs font-semibold uppercase tracking-wider transition-colors",
            activeTab === "debts"
              ? "border-[#1B2A38]/40 bg-[#E8F7F0] text-[#16A36A]"
              : "border-border bg-[#F5F7F9] text-[#718096] hover:text-[#1B2A38]"
          )}
        >
          Dívidas e pagamentos recorrentes
        </button>
      </div>

      {activeTab === "debts" ? (
        <DebtsSection locale={locale} />
      ) : (
        <>

      {/* KPIs calculados do PostgreSQL */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs uppercase tracking-wider text-[#718096]">
              Total de lançamentos
            </span>
            <FileSpreadsheet className="h-4 w-4 text-[#16A36A]" />
          </div>
          <p className="mt-2 text-2xl font-bold text-[#1B2A38]">
            {summary?.total_entries ?? 0}
          </p>
          <p className="mt-1 text-xs text-[#718096]">
            Último:{" "}
            {summary?.last_entry_at
              ? formatDateTimeForLocale(summary.last_entry_at, locale)
              : "—"}
          </p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs uppercase tracking-wider text-[#718096]">
              Valores recebidos
            </span>
            <ArrowDownLeft className="h-4 w-4 text-[#16A36A]" />
          </div>
          <p className="mt-2 text-2xl font-bold text-[#16A36A]">
            {formatMoney(summary?.total_received_amount)}
          </p>
          <p className="mt-1 text-xs text-[#718096]">
            {summary?.total_received_count ?? 0} entrada(s)
          </p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs uppercase tracking-wider text-[#718096]">
              Valores gastos
            </span>
            <ArrowUpRight className="h-4 w-4 text-[#9A6700]" />
          </div>
          <p className="mt-2 text-2xl font-bold text-[#1B2A38]">
            {formatMoney(summary?.total_sent_amount)}
          </p>
          <p className="mt-1 text-xs text-[#718096]">
            {summary?.total_sent_count ?? 0} saída(s)
          </p>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs uppercase tracking-wider text-[#718096]">
              Última exportação Excel
            </span>
            <CheckCircle2 className="h-4 w-4 text-[#16A36A]" />
          </div>
          <p className="mt-2 text-sm font-semibold text-[#1B2A38]">
            {summary?.last_export_at
              ? formatDateTimeForLocale(summary.last_export_at, locale)
              : "Nenhuma exportação"}
          </p>
          <p className="mt-1 text-xs text-[#718096]">
            {summary?.has_excel_file
              ? "Arquivo .xlsx pronto para download"
              : "Confirme e lance um comprovante"}
          </p>
        </Card>
      </div>

      {/* Histórico de exportações */}
      {showHistory && (
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-[#16A36A]" />
              <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
                Histórico de exportações (.xlsx)
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setShowHistory(false)}
              className="text-[#718096] hover:text-[#1B2A38]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          {exportHistory.length === 0 ? (
            <p className="text-sm text-[#718096]">
              Nenhuma exportação registrada ainda.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border/70 text-[10px] uppercase tracking-wider text-[#718096]">
                  <tr>
                    <th className="py-2 pr-4">Data</th>
                    <th className="py-2 pr-4">Formato</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Conclusão</th>
                    <th className="py-2">Observação</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50 text-[#263B4D]">
                  {exportHistory.map((item) => (
                    <tr key={item.id}>
                      <td className="py-2 pr-4">
                        {formatDateTimeForLocale(item.created_at, locale)}
                      </td>
                      <td className="py-2 pr-4 uppercase">{item.format}</td>
                      <td className="py-2 pr-4">
                        <span
                          className={cn(
                            "rounded border px-2 py-0.5 text-[10px] font-semibold uppercase",
                            item.status === "completed"
                              ? "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]"
                              : item.status === "failed"
                                ? "border-red-500/30 bg-[#FDECEE] text-[#E05265]"
                                : "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]"
                          )}
                        >
                          {EXPORT_STATUS_LABELS[item.status] ?? item.status}
                        </span>
                      </td>
                      <td className="py-2 pr-4">
                        {item.completed_at
                          ? formatDateTimeForLocale(item.completed_at, locale)
                          : "—"}
                      </td>
                      <td className="py-2 text-[#718096]">
                        {item.error_message || "Planilha atualizada atomicamente"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {/* Filtros */}
      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Filter className="h-4 w-4 text-[#16A36A]" />
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
            Filtros de lançamentos
          </h2>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="space-y-1">
            <label
              htmlFor="entry-date-from"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Data inicial
            </label>
            <input
              id="entry-date-from"
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={filters.dateFrom}
              onChange={(e) =>
                setFilters((c) => ({ ...c, dateFrom: e.target.value }))
              }
              className={inputClass}
            />
          </div>
          <div className="space-y-1">
            <label
              htmlFor="entry-date-to"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Data final
            </label>
            <input
              id="entry-date-to"
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={filters.dateTo}
              onChange={(e) =>
                setFilters((c) => ({ ...c, dateTo: e.target.value }))
              }
              className={inputClass}
            />
          </div>
          <div className="space-y-1">
            <label
              htmlFor="entry-movement"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Tipo de movimentação
            </label>
            <select
              id="entry-movement"
              value={filters.movementType}
              onChange={(e) =>
                setFilters((c) => ({ ...c, movementType: e.target.value }))
              }
              className={inputClass}
            >
              <option value="">Todos</option>
              <option value="pix_received">PIX recebido</option>
              <option value="pix_sent">PIX enviado</option>
            </select>
          </div>
          <div className="space-y-1">
            <label
              htmlFor="entry-bank"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Banco / instituição
            </label>
            <input
              id="entry-bank"
              type="text"
              placeholder="Ex.: Nubank"
              value={filters.institution}
              onChange={(e) =>
                setFilters((c) => ({ ...c, institution: e.target.value }))
              }
              className={inputClass}
            />
          </div>
          <div className="space-y-1">
            <label
              htmlFor="entry-status"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Status
            </label>
            <select
              id="entry-status"
              value={filters.status}
              onChange={(e) =>
                setFilters((c) => ({ ...c, status: e.target.value }))
              }
              className={inputClass}
            >
              <option value="">Todos</option>
              <option value="exported">Exportado</option>
              <option value="pending">Pendente</option>
              <option value="failed">Falha</option>
            </select>
          </div>
          <div className="flex items-end gap-2">
            <Button variant="emerald" onClick={applyFilters} className="flex-1">
              Filtrar
            </Button>
            <Button variant="ghost" onClick={clearFilters}>
              Limpar
            </Button>
          </div>
        </div>
      </Card>

      {/* Tabela de lançamentos */}
      <Card className="overflow-hidden p-0">
        <div className="flex items-center justify-between border-b border-border/70 p-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
            Lançamentos registrados
          </h2>
          <span className="text-xs text-[#718096]">{entries.length} registro(s)</span>
        </div>
        {loading ? (
          <p className="p-5 text-sm text-[#718096]">Carregando lançamentos...</p>
        ) : entries.length === 0 ? (
          <div className="p-6 text-center">
            <p className="text-sm text-[#718096]">
              Nenhum lançamento encontrado para os filtros aplicados.
            </p>
            <p className="mt-1 text-xs text-[#718096]">
              Envie e confirme um comprovante em{" "}
              <Link
                href="/comprovantes"
                className="text-[#16A36A] underline"
              >
                Comprovantes
              </Link>{" "}
              para gerar seu primeiro lançamento financeiro.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/70 bg-[#F5F7F9] text-[10px] uppercase tracking-wider text-[#718096]">
                <tr>
                  <th className="px-4 py-3">Data</th>
                  <th className="px-4 py-3">Tipo</th>
                  <th className="px-4 py-3 text-right">Valor</th>
                  <th className="px-4 py-3">Pagador / Origem</th>
                  <th className="px-4 py-3">Recebedor / Destino</th>
                  <th className="px-4 py-3">Banco</th>
                  <th className="px-4 py-3">Identificador</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50 text-[#1B2A38]">
                {entries.map((entry) => (
                  <tr
                    key={entry.id}
                    className="transition-colors hover:bg-surface-elevated"
                  >
                    <td className="whitespace-nowrap px-4 py-3">
                      <span className="font-medium text-[#1B2A38]">
                        {formatIsoDateForLocale(entry.entry_date, locale)}
                      </span>
                      {entry.entry_time && (
                        <span className="block text-[10px] text-[#718096]">
                          {entry.entry_time}
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold",
                          entry.movement_type === "pix_received"
                            ? "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]"
                            : "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]"
                        )}
                      >
                        {entry.movement_type === "pix_received" ? (
                          <ArrowDownLeft className="h-3 w-3" />
                        ) : (
                          <ArrowUpRight className="h-3 w-3" />
                        )}
                        {entry.movement_type_label}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-semibold text-[#1B2A38]">
                      {formatMoney(entry.amount)}
                    </td>
                    <td className="max-w-[180px] truncate px-4 py-3">
                      {entry.payer_name}
                    </td>
                    <td className="max-w-[180px] truncate px-4 py-3">
                      {entry.receiver_name}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      {entry.financial_institution}
                    </td>
                    <td className="max-w-[160px] truncate px-4 py-3 font-mono text-[11px] text-[#718096]">
                      {entry.transaction_id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <span
                        className={cn(
                          "rounded border px-2 py-0.5 text-[10px] font-semibold uppercase",
                          STATUS_STYLES[entry.export_status] ??
                            "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                        )}
                      >
                        {STATUS_LABELS[entry.export_status] ??
                          entry.export_status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Button
                          variant="ghost"
                          onClick={() => setSelectedEntry(entry)}
                          className="h-7 px-2 text-xs"
                        >
                          <Eye className="mr-1 h-3.5 w-3.5" />
                          Detalhes
                        </Button>
                        <Link
                          href={`/comprovantes?doc=${entry.document_id}`}
                          className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-xs text-[#263B4D] hover:border-[#1B2A38]/40 hover:text-[#16A36A]"
                        >
                          <FileText className="h-3.5 w-3.5" />
                          Comprovante
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Modal de detalhe do lançamento */}
      {selectedEntry && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#14212C]/50 backdrop-blur-[1px] p-4">
          <Card className="max-h-[90vh] w-full max-w-2xl overflow-y-auto p-5">
            <div className="mb-4 flex items-start justify-between gap-3 border-b border-border/70 pb-3">
              <div>
                <h3 className="text-base font-semibold text-[#1B2A38]">
                  Detalhe do lançamento financeiro
                </h3>
                <p className="mt-0.5 font-mono text-xs text-[#718096]">
                  {selectedEntry.id}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedEntry(null)}
                className="text-[#718096] hover:text-[#1B2A38]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="grid gap-3 text-xs sm:grid-cols-2">
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Data / Horário
                </span>
                <span className="text-[#1B2A38]">
                  {formatIsoDateForLocale(selectedEntry.entry_date, locale)}
                  {selectedEntry.entry_time
                    ? ` ${formatTime24h(selectedEntry.entry_time)}`
                    : ""}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Tipo de movimentação
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.movement_type_label}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Valor
                </span>
                <span className="text-sm font-bold text-[#16A36A]">
                  {formatMoney(selectedEntry.amount)}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Banco / Instituição
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.financial_institution}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Pagador / Origem
                </span>
                <span className="text-[#1B2A38]">{selectedEntry.payer_name}</span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Recebedor / Destino
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.receiver_name}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Identificador da transação
                </span>
                <span className="break-all font-mono text-[#1B2A38]">
                  {selectedEntry.transaction_id}
                </span>
              </div>
              <div className="sm:col-span-2">
                <span className="block text-[10px] uppercase text-[#718096]">
                  Descrição
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.description || "—"}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Comprovante de origem
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.source_filename}
                </span>
              </div>
              <div>
                <span className="block text-[10px] uppercase text-[#718096]">
                  Exportado em
                </span>
                <span className="text-[#1B2A38]">
                  {selectedEntry.exported_at
                    ? formatDateTimeForLocale(selectedEntry.exported_at, locale)
                    : "—"}
                </span>
              </div>
            </div>

            <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-border/70 pt-3">
              <Link
                href={`/comprovantes?doc=${selectedEntry.document_id}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-2 text-xs text-[#1B2A38] hover:border-[#1B2A38]/40 hover:text-[#16A36A]"
              >
                <FileText className="h-3.5 w-3.5" />
                Abrir comprovante original
              </Link>
              <Button variant="ghost" onClick={() => setSelectedEntry(null)}>
                Fechar
              </Button>
            </div>
          </Card>
        </div>
      )}
        </>
      )}
    </div>
  );
}

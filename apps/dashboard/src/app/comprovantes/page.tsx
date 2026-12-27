"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Copy,
  FileSpreadsheet,
  FileText,
  Filter,
  History,
  RefreshCw,
  Save,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useWorkspace } from "@/components/workspace-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormAlert, inputClass } from "@/components/ui/form";
import { cn } from "@/lib/cn";
import {
  formatDateTimeForLocale,
  formatIsoDateForLocale,
  formatShortDateForLocale,
  formatTime24h,
  getDatePlaceholder,
  getSystemLocale,
  parseLocaleDateInput,
  parseTime24hInput,
} from "@/lib/date-locale";
import {
  FinanceApiError,
  confirmDocument,
  createFinancialEntryFromDocument,
  deleteDocumentPermanently,
  getDocument,
  getDocumentFileBlob,
  getDocumentHistory,
  listDocuments,
  notifyFinanceDataChanged,
  processDocument,
  reprocessDocument,
  updateDocumentReview,
  uploadDocument,
  type DocumentDetail,
  type DocumentFilters,
  type DocumentHistoryEvent,
  type DocumentReviewInput,
  type DocumentSummary,
  type ExtractionResult,
  type MovementType,
} from "@/lib/finance-api";

const STATUS_LABEL: Record<string, string> = {
  uploaded: "UPLOADED",
  processing: "PROCESSING",
  extracted: "EXTRACTED",
  needs_review: "NEEDS_REVIEW",
  processed: "PROCESSED",
  confirmed: "CONFIRMED",
  failed: "FAILED",
};

const STATUS_STYLE: Record<string, string> = {
  extracted: "bg-[#E8F7F0] text-[#16A36A] border-[#16A36A]/30",
  confirmed:
    "bg-emerald-dark/30 text-[#16A36A] border-emerald-light/60",
  needs_review: "bg-[#FEF6E7] text-[#9A6700] border-amber-500/30",
  failed: "bg-[#FDECEE] text-[#E05265] border-red-500/30",
  processing: "bg-[#EAF0F3] text-[#263B4D] border-[#1B2A38]/20",
  uploaded: "bg-[#EAF0F3] text-[#263B4D] border-white/20",
  processed: "bg-[#E8F7F0] text-[#16A36A] border-[#16A36A]/30",
};

const STATUS_FILTER_OPTIONS = [
  ["", "Todos os status"],
  ["uploaded", "UPLOADED"],
  ["processing", "PROCESSING"],
  ["extracted", "EXTRACTED"],
  ["needs_review", "NEEDS_REVIEW"],
  ["confirmed", "CONFIRMED"],
  ["failed", "FAILED"],
];

const REVIEW_LABEL: Record<string, string> = {
  pending_review: "Aguardando conferência humana",
  confirmed: "Confirmado",
  possible_duplicate: "Possível duplicidade",
  rejected: "Rejeitado",
};

const HISTORY_ACTION_LABEL: Record<string, string> = {
  ocr_processed: "OCR processado",
  reprocessed: "OCR reprocessado",
  fields_updated: "Campos revisados",
  duplicate_blocked: "Confirmação bloqueada (duplicidade)",
  confirmed: "Comprovante confirmado",
  financial_entry_exported: "Lançamento exportado para Excel",
};

const HISTORY_ACTION_STYLE: Record<string, string> = {
  confirmed: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]",
  financial_entry_exported:
    "border-emerald-light/50 bg-[#E8F7F0] text-[#16A36A]",
  fields_updated: "border-[#1B2A38]/20 bg-[#EAF0F3] text-[#263B4D]",
  duplicate_blocked: "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]",
  ocr_processed: "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]",
  reprocessed: "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]",
};

const ACCEPTED_EXTENSIONS = [".png", ".jpg", ".jpeg", ".pdf"];

type ReviewFormState = {
  date_time: string;
  amount: string;
  payer_name: string;
  receiver_name: string;
  financial_institution: string;
  transaction_id: string;
};

const EMPTY_REVIEW_FORM: ReviewFormState = {
  date_time: "",
  amount: "",
  payer_name: "",
  receiver_name: "",
  financial_institution: "",
  transaction_id: "",
};

type BankProfileMeta = {
  id: string;
  name: string;
  supported?: boolean;
  field_labels?: Record<string, string>;
};

const FIELD_LABELS_PT: Record<string, string> = {
  amount: "Valor",
  date: "Data e horário",
  date_time: "Data e horário",
  time: "Data e horário",
  occurred_at: "Data e horário",
  payer_name: "Pagador / Origem",
  receiver_name: "Recebedor / Destinatário",
  financial_institution: "Banco / Instituição",
  transaction_id: "Identificador da transação",
  description: "Descrição",
  document_type: "Tipo de comprovante",
  review_status: "Status de revisão",
  duplicate_of_receipt_id: "Duplicata de",
  confirmed_by: "Confirmado por",
  confirmed_at: "Confirmado em",
  processed_at: "Processado em",
};

const FEMININE_FIELDS = new Set([
  "date",
  "description",
  "financial_institution",
]);

function resolveBankProfile(
  extraction: ExtractionResult | null,
  institutionInput?: string
): BankProfileMeta | null {
  const inst = (institutionInput ?? extraction?.fields.financial_institution ?? "")
    .trim()
    .toLowerCase();
  if (inst.includes("nubank") || inst.includes("nu pagamentos")) {
    return {
      id: "nubank",
      name: "Nubank",
      supported: true,
      field_labels: {
        payer_name: "Origem",
        receiver_name: "Destino",
      },
    };
  }
  const metaProfile = extraction?.metadata?.bank_profile as
    | BankProfileMeta
    | null
    | undefined;
  if (metaProfile && typeof metaProfile === "object" && metaProfile.id) {
    return metaProfile;
  }
  return null;
}

function getFieldLabel(
  key: string,
  bankProfile?: BankProfileMeta | null
): string {
  const bankSpecific = bankProfile?.field_labels?.[key];
  if (bankSpecific) return bankSpecific;
  return FIELD_LABELS_PT[key] ?? key;
}

const REVIEW_FIELDS: Array<{
  key: keyof ReviewFormState;
  label: string;
  type?: "text" | "textarea";
  placeholder?: string;
  inputMode?: "decimal" | "numeric" | "text";
  fullWidth?: boolean;
}> = [
  {
    key: "date_time",
    label: "Data e horário",
    type: "text",
    inputMode: "numeric",
    placeholder: "dd/mm/aaaa hh:mm",
  },
  {
    key: "amount",
    label: "Valor",
    type: "text",
    inputMode: "decimal",
    placeholder: "Ex.: 1234,56",
  },
  { key: "payer_name", label: "Pagador / Origem" },
  { key: "receiver_name", label: "Recebedor / Destinatário" },
  { key: "financial_institution", label: "Banco / Instituição" },
  { key: "transaction_id", label: "Identificador da transação" },
];

const IGNORED_MISSING_FIELDS = new Set([
  "end_to_end_id",
  "description",
  "timezone",
]);

function isIgnoredAlert(alertText: string): boolean {
  return /fuso hor[aá]rio|end-to-end|descri[cç][aã]o n[aã]o identificada/i.test(
    alertText
  );
}

function formatMoney(value: string | null): string {
  if (!value) return "—";
  const number = Number(value);
  if (Number.isNaN(number)) return value;
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(number);
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function reviewLabel(review: string | null): string | null {
  if (!review) return null;
  return REVIEW_LABEL[review] ?? review;
}

function hasAcceptedExtension(filename: string): boolean {
  const lower = filename.toLowerCase();
  return ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function formFromDetail(
  detail: DocumentDetail,
  locale: string
): ReviewFormState {
  const fields = detail.extraction?.fields;
  if (!fields) return { ...EMPTY_REVIEW_FORM };
  const dStr = formatIsoDateForLocale(fields.date, locale);
  const tStr = fields.time ? formatTime24h(fields.time) : "";
  const combined = dStr && tStr ? `${dStr} ${tStr}` : dStr || tStr;
  return {
    date_time: combined,
    amount: fields.amount ?? "",
    payer_name: fields.payer_name ?? "",
    receiver_name: fields.receiver_name ?? "",
    financial_institution: fields.financial_institution ?? "",
    transaction_id: fields.transaction_id ?? "",
  };
}

function formsAreEqual(a: ReviewFormState, b: ReviewFormState): boolean {
  return (Object.keys(EMPTY_REVIEW_FORM) as Array<keyof ReviewFormState>).every(
    (key) => a[key].trim() === b[key].trim()
  );
}

function payloadFromForm(
  form: ReviewFormState,
  locale: string
): { payload: DocumentReviewInput | null; error: string | null } {
  const rawDt = form.date_time.trim();
  let dateIso: string | null = null;
  let timeVal: string | null = null;

  if (rawDt) {
    const parts = rawDt.split(/\s+/);
    const parsedDate = parseLocaleDateInput(parts[0], locale);
    if (parsedDate.error) {
      return {
        payload: null,
        error: "Data e horário inválidos. Use DD/MM/AAAA HH:MM.",
      };
    }
    dateIso = parsedDate.iso;
    if (parts.length > 1) {
      const parsedTime = parseTime24hInput(parts.slice(1).join(" "));
      if (parsedTime.error) {
        return { payload: null, error: parsedTime.error };
      }
      timeVal = parsedTime.time;
    }
  }

  const payload: DocumentReviewInput = {
    date: dateIso,
    time: timeVal,
    amount: form.amount.trim() || null,
    payer_name: form.payer_name.trim() || null,
    receiver_name: form.receiver_name.trim() || null,
    financial_institution: form.financial_institution.trim() || null,
    transaction_id: form.transaction_id.trim() || null,
  };
  return { payload, error: null };
}

function changedDataKeys(
  event: DocumentHistoryEvent
): string[] {
  if (!event.before_data || !event.after_data) return [];
  const keys = new Set([
    ...Object.keys(event.before_data),
    ...Object.keys(event.after_data),
  ]);
  return [...keys].filter(
    (key) =>
      JSON.stringify(event.before_data?.[key] ?? null) !==
      JSON.stringify(event.after_data?.[key] ?? null)
  );
}

export default function ComprovantesPage() {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspace();
  const isPersonalWorkspace = activeWorkspace?.type !== "business";
  const [deletedDocuments, setDeletedDocuments] = useState<DocumentSummary[]>([]);
  // Ordem 033: todos os membros do workspace possuem as mesmas permissões financeiras
  const isViewer = false;
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [deleteTarget, setDeleteTarget] = useState<{
    id: string;
    original_filename: string;
    dateLabel: string;
    amount: string | null;
  } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [selected, setSelected] = useState<DocumentDetail | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadFileName, setUploadFileName] = useState<string | null>(null);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [filters, setFilters] = useState({
    status: "",
    dateFrom: "",
    dateTo: "",
  });
  const [appliedFilters, setAppliedFilters] = useState({
    status: "",
    dateFrom: "",
    dateTo: "",
  });
  const [locale, setLocale] = useState("pt-BR");
  const [reviewForm, setReviewForm] = useState<ReviewFormState>({
    ...EMPTY_REVIEW_FORM,
  });
  const [savedForm, setSavedForm] = useState<ReviewFormState>({
    ...EMPTY_REVIEW_FORM,
  });
  const [reviewSaving, setReviewSaving] = useState(false);
  const [reviewFeedback, setReviewFeedback] = useState<{
    variant: "success" | "error";
    message: string;
  } | null>(null);
  const [reprocessPromptOpen, setReprocessPromptOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [movementType, setMovementType] = useState<MovementType | "">("");
  const [entryCategory, setEntryCategory] = useState("");
  const [exportingEntry, setExportingEntry] = useState(false);
  const [entryFeedback, setEntryFeedback] = useState<{
    variant: "success" | "error";
    message: string;
  } | null>(null);
  const [historyEvents, setHistoryEvents] = useState<DocumentHistoryEvent[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setLocale(getSystemLocale());
  }, []);

  const refreshList = useCallback(async () => {
    setError(null);
    try {
      const activeFilters: DocumentFilters = {
        status: appliedFilters.status || undefined,
        dateFrom: appliedFilters.dateFrom || undefined,
        dateTo: appliedFilters.dateTo || undefined,
        includeDeleted: isPersonalWorkspace,
      };
      const data = await listDocuments(activeFilters);
      setDocuments(data.filter((d) => !d.deleted_at));
      setDeletedDocuments(
        isPersonalWorkspace ? data.filter((d) => Boolean(d.deleted_at)) : []
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao carregar documentos"
      );
    } finally {
      setLoadingList(false);
    }
  }, [appliedFilters, isPersonalWorkspace]);

  useEffect(() => {
    void refreshList();
  }, [refreshList]);

  const refreshHistory = useCallback(async (documentId: string) => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await getDocumentHistory(documentId);
      setHistoryEvents(data.events);
    } catch (err) {
      setHistoryEvents([]);
      setHistoryError(
        err instanceof Error ? err.message : "Erro ao carregar histórico"
      );
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selected?.id) {
      setHistoryEvents([]);
      setHistoryError(null);
      return;
    }
    void refreshHistory(selected.id);
  }, [selected?.id, refreshHistory]);

  const applyDetail = useCallback(
    (detail: DocumentDetail) => {
      const nextForm = formFromDetail(detail, locale);
      setSelected(detail);
      setReviewForm(nextForm);
      setSavedForm(nextForm);
      setReprocessPromptOpen(false);
      setMovementType(detail.suggested_movement_type ?? "");
      setEntryCategory("");
      setEntryFeedback(null);
    },
    [locale]
  );

  // Abre documento específico quando vindo de /lancamentos?doc=<id>
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const docParam = params.get("doc");
    if (docParam) {
      getDocument(docParam)
        .then((detail) => applyDetail(detail))
        .catch(() => {
          // ignora se não encontrado
        });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sincroniza formatação de data quando a localidade do navegador é resolvida no mount
  useEffect(() => {
    if (!selected) return;
    if (!formsAreEqual(reviewForm, savedForm)) return;
    const formatted = formFromDetail(selected, locale);
    setReviewForm(formatted);
    setSavedForm(formatted);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locale]);

  const loadDetail = useCallback(
    async (id: string) => {
      if (
        selected &&
        selected.id !== id &&
        !formsAreEqual(reviewForm, savedForm)
      ) {
        const discard =
          typeof window === "undefined"
            ? true
            : window.confirm(
                "Existem alterações não salvas na revisão atual. Deseja descartá-las e abrir outro comprovante?"
              );
        if (!discard) return;
      }
      setError(null);
      setReviewFeedback(null);
      try {
        const detail = await getDocument(id);
        applyDetail(detail);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Erro ao abrir documento"
        );
      }
    },
    [applyDetail, reviewForm, savedForm, selected]
  );

  const selectedId = selected?.id ?? null;

  useEffect(() => {
    if (!selectedId) {
      setPreviewUrl(null);
      setPreviewError(null);
      return;
    }
    let active = true;
    let objectUrl: string | null = null;
    setPreviewUrl(null);
    setPreviewError(null);
    getDocumentFileBlob(selectedId)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setPreviewUrl(objectUrl);
      })
      .catch((err: unknown) => {
        if (active) {
          setPreviewError(
            err instanceof Error
              ? err.message
              : "Não foi possível visualizar o arquivo"
          );
        }
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [selectedId]);

  const runProcess = useCallback(
    async (id: string, reprocess: boolean, overwriteManual = false) => {
      setError(null);
      setNotice(null);
      setReviewFeedback(null);
      setReprocessPromptOpen(false);
      setProcessingId(id);
      try {
        const detail = reprocess
          ? await reprocessDocument(id, { overwriteManual })
          : await processDocument(id);
        applyDetail(detail);
        const msg = reprocess
          ? overwriteManual
            ? "Documento reprocessado com OCR real (edições manuais substituídas)."
            : "Documento reprocessado com OCR real (edições manuais preservadas)."
          : "Documento processado com OCR real.";
        setNotice(msg);
        setReviewFeedback({ variant: "success", message: msg });
        await refreshList();
        await refreshHistory(id);
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Falha no processamento OCR";
        setError(msg);
        setReviewFeedback({ variant: "error", message: msg });
        try {
          const detail = await getDocument(id);
          applyDetail(detail);
        } catch {
          // lista será atualizada abaixo
        }
        await refreshList();
        await refreshHistory(id);
      } finally {
        setProcessingId(null);
      }
    },
    [applyDetail, refreshHistory, refreshList]
  );

  const handleFiles = useCallback(
    async (files: FileList | File[]) => {
      const list = Array.from(files);
      if (list.length === 0) return;
      setError(null);
      setNotice(null);
      for (const file of list) {
        if (!hasAcceptedExtension(file.name)) {
          setError("Formato não permitido. Envie PNG, JPG/JPEG ou PDF.");
          continue;
        }
        setUploading(true);
        setUploadFileName(file.name);
        setUploadProgress(0);
        try {
          const created = await uploadDocument(file, setUploadProgress);
          applyDetail(created);
          await refreshList();
          if (created.status === "uploaded") {
            setProcessingId(created.id);
            try {
              const processed = await processDocument(created.id);
              applyDetail(processed);
              setNotice("Upload e OCR concluídos. Revise os campos extraídos.");
              await refreshList();
              await refreshHistory(created.id);
            } catch (procErr) {
              setError(
                procErr instanceof Error
                  ? procErr.message
                  : "Falha ao processar o documento com OCR"
              );
              await refreshList();
              await refreshHistory(created.id);
            } finally {
              setProcessingId(null);
            }
          } else if (created.status === "failed") {
            setError(
              created.error_message ||
                "Falha no processamento OCR. Tente reprocessar o comprovante."
            );
            await refreshHistory(created.id);
          } else {
            setNotice("Upload e OCR concluídos automaticamente. Revise os campos extraídos.");
            await refreshHistory(created.id);
          }
        } catch (err) {
          if (err instanceof FinanceApiError) {
            setError(err.message);
          } else {
            setError(
              err instanceof Error ? err.message : "Erro ao enviar o arquivo"
            );
          }
        } finally {
          setUploading(false);
          setUploadFileName(null);
        }
      }
    },
    [applyDetail, refreshHistory, refreshList]
  );

  const handleSaveReview = async () => {
    if (!selected?.extraction) return;
    setError(null);
    setNotice(null);
    setReviewFeedback(null);
    const { payload, error: validationError } = payloadFromForm(
      reviewForm,
      locale
    );
    if (validationError || !payload) {
      const msg = validationError ?? "Verifique os campos preenchidos.";
      setError(msg);
      setReviewFeedback({ variant: "error", message: msg });
      return;
    }
    setReviewSaving(true);
    try {
      const updated = await updateDocumentReview(selected.id, payload);
      applyDetail(updated);
      await refreshList();
      await refreshHistory(updated.id);
      const msg =
        "Revisão salva no banco de dados. Confira os dados e confirme o lançamento quando estiver correto.";
      setNotice(msg);
      setReviewFeedback({ variant: "success", message: msg });
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Não foi possível salvar a revisão";
      setError(msg);
      setReviewFeedback({ variant: "error", message: msg });
    } finally {
      setReviewSaving(false);
    }
  };

  const handleConfirm = async () => {
    if (!selected) return;
    if (!formsAreEqual(reviewForm, savedForm)) {
      const msg =
        "Existem alterações não salvas. Clique em 'Salvar revisão' antes de confirmar o lançamento.";
      setError(msg);
      setReviewFeedback({ variant: "error", message: msg });
      return;
    }
    const confirmed =
      typeof window === "undefined"
        ? true
        : window.confirm(
            "Confirmar este comprovante como lançamento financeiro? Após a confirmação, os campos ficam bloqueados."
          );
    if (!confirmed) return;
    setError(null);
    setNotice(null);
    setReviewFeedback(null);
      setConfirming(true);
    try {
      const updated = await confirmDocument(selected.id, {
        movement_type: movementType || undefined,
        category: entryCategory.trim() || null,
        locale,
      });
      applyDetail(updated);
      await refreshList();
      await refreshHistory(updated.id);
      notifyFinanceDataChanged();
      const msg =
        updated.financial_entry_status === "exported"
          ? "Comprovante confirmado, lançamento registrado e planilha mensal atualizada automaticamente."
          : "Comprovante confirmado após conferência humana. Selecione o tipo de movimentação abaixo para lançar na planilha mensal.";
      setNotice(msg);
      setReviewFeedback({ variant: "success", message: msg });
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Não foi possível confirmar o comprovante";
      setError(msg);
      setReviewFeedback({ variant: "error", message: msg });
      await refreshList();
      await refreshHistory(selected.id);
    } finally {
      setConfirming(false);
    }
  };

  const handleGenerateFinancialEntry = async () => {
    if (!selected) return;
    if (!movementType) {
      setEntryFeedback({
        variant: "error",
        message:
          "Selecione o tipo de movimentação (PIX recebido ou PIX enviado) antes de gerar o lançamento.",
      });
      return;
    }
    setEntryFeedback(null);
    setError(null);
    setNotice(null);
    setExportingEntry(true);
    try {
      await createFinancialEntryFromDocument(selected.id, {
        movement_type: movementType,
        category: entryCategory.trim() || null,
        locale,
      });
      const updated = await getDocument(selected.id);
      applyDetail(updated);
      await refreshList();
      await refreshHistory(selected.id);
      notifyFinanceDataChanged();
      const msg =
        "Lançamento registrado e planilha mensal atualizada.";
      setNotice(msg);
      setEntryFeedback({ variant: "success", message: msg });
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Não foi possível gerar o lançamento financeiro";
      setError(msg);
      setEntryFeedback({ variant: "error", message: msg });
    } finally {
      setExportingEntry(false);
    }
  };

  const applyFilters = () => {
    setError(null);
    const parsedFrom = parseLocaleDateInput(filters.dateFrom);
    if (parsedFrom.error) {
      setError(`Enviado de: ${parsedFrom.error}`);
      return;
    }
    const parsedTo = parseLocaleDateInput(filters.dateTo);
    if (parsedTo.error) {
      setError(`Enviado até: ${parsedTo.error}`);
      return;
    }
    if (parsedFrom.iso && parsedTo.iso && parsedFrom.iso > parsedTo.iso) {
      setError("Data inicial deve ser anterior ou igual à data final.");
      return;
    }
    setLoadingList(true);
    setAppliedFilters({
      status: filters.status,
      dateFrom: parsedFrom.iso ?? "",
      dateTo: parsedTo.iso ?? "",
    });
  };

  const clearFilters = () => {
    const empty = { status: "", dateFrom: "", dateTo: "" };
    setFilters(empty);
    setLoadingList(true);
    setAppliedFilters(empty);
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setError(null);
    setNotice(null);
    try {
      const result = await deleteDocumentPermanently(deleteTarget.id);
      setDocuments((prev) => prev.filter((d) => d.id !== deleteTarget.id));
      if (selected?.id === deleteTarget.id) {
        setSelected(null);
      }
      setDeleteTarget(null);
      setNotice(result.message || "Comprovante excluído definitivamente.");
      notifyFinanceDataChanged();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível excluir o comprovante."
      );
    } finally {
      setDeleting(false);
    }
  };

  const extraction = selected?.extraction ?? null;
  const isProcessing =
    uploading || (selected !== null && processingId === selected.id);
  const isConfirmed =
    selected?.status === "confirmed" ||
    extraction?.review_status === "confirmed";
  const canReview =
    !isViewer &&
    Boolean(extraction) &&
    !isConfirmed &&
    Boolean(selected) &&
    ["extracted", "needs_review", "processed"].includes(
      selected?.status ?? ""
    );
  const missingSet = new Set(extraction?.missing_fields ?? []);
  const formDisabled = !canReview || reviewSaving || confirming || isProcessing;
  const hasUnsavedChanges =
    Boolean(extraction) && !isConfirmed && !formsAreEqual(reviewForm, savedForm);
  const hasManualEdits = Boolean(extraction?.metadata?.manual_review);
  const activeBankProfile = resolveBankProfile(
    extraction,
    reviewForm.financial_institution
  );
  const datePlaceholder = getDatePlaceholder(locale);

  return (
    <div className="space-y-5 sm:space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold text-[#1B2A38]">Comprovantes</h1>
          <p className="mt-1 text-sm text-[#718096]">
            Envie comprovantes em PNG, JPG ou PDF, revise os dados extraídos e
            confirme seus lançamentos.
          </p>
        </div>
        <Button onClick={() => void refreshList()} disabled={loadingList}>
          <RefreshCw
            className={cn("mr-2 h-4 w-4", loadingList && "animate-spin")}
          />
          Atualizar lista
        </Button>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      <Card>
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={(event) => {
            event.preventDefault();
            setDragging(false);
          }}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (event.dataTransfer.files.length > 0) {
              void handleFiles(event.dataTransfer.files);
            }
          }}
          className={cn(
            "rounded-lg border-2 border-dashed p-5 text-center transition-colors sm:p-6",
            dragging
              ? "border-emerald-light bg-[#E8F7F0]"
              : "border-border bg-[#F5F7F9]"
          )}
        >
          <FileText className="mx-auto mb-3 h-8 w-8 text-[#718096]" />
          <p className="text-sm text-[#1B2A38]">
            Arraste e solte um ou mais comprovantes aqui ou selecione arquivos
          </p>
          <p className="mt-1 text-xs text-[#718096]">
            PNG, JPG/JPEG ou PDF · múltiplos arquivos · limite de 10 MB · hash
            SHA-256 · armazenamento privado fora da webroot
          </p>
          <input
            ref={inputRef}
            type="file"
            accept=".png,.jpg,.jpeg,.pdf,image/png,image/jpeg,application/pdf"
            multiple
            className="hidden"
            onChange={(event) => {
              if (event.target.files) {
                void handleFiles(event.target.files);
                event.target.value = "";
              }
            }}
          />
          <div className="mt-4">
            <Button
              variant="emerald"
              type="button"
              disabled={uploading}
              onClick={() => inputRef.current?.click()}
            >
              <FileText className="mr-2 h-4 w-4" />
              {uploading ? "Enviando..." : "Selecionar arquivo(s)"}
            </Button>
          </div>
          {(uploading || uploadProgress > 0) && uploadFileName && (
            <div className="mx-auto mt-4 max-w-lg text-left">
              <div className="mb-1 flex justify-between text-xs text-[#718096]">
                <span className="truncate">{uploadFileName}</span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="h-2 overflow-hidden rounded bg-[#EAF0F3]">
                <div
                  className="h-full bg-emerald-light transition-all"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}
        </div>
      </Card>

      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Filter className="h-4 w-4 text-[#16A36A]" />
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
            Filtros do histórico
          </h2>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_auto]">
          <div className="space-y-1.5">
            <label
              htmlFor="filter-status"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Status
            </label>
            <select
              id="filter-status"
              value={filters.status}
              onChange={(event) =>
                setFilters((current) => ({
                  ...current,
                  status: event.target.value,
                }))
              }
              className={inputClass}
            >
              {STATUS_FILTER_OPTIONS.map(([value, label]) => (
                <option key={value || "all"} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1.5">
            <label
              htmlFor="filter-date-from"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Enviado de (dd/mm/aaaa)
            </label>
            <input
              id="filter-date-from"
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={filters.dateFrom}
              onChange={(event) =>
                setFilters((current) => ({
                  ...current,
                  dateFrom: event.target.value,
                }))
              }
              className={inputClass}
            />
          </div>
          <div className="space-y-1.5">
            <label
              htmlFor="filter-date-to"
              className="block text-[10px] uppercase tracking-wider text-[#718096]"
            >
              Enviado até (dd/mm/aaaa)
            </label>
            <input
              id="filter-date-to"
              type="text"
              inputMode="numeric"
              placeholder="dd/mm/aaaa"
              value={filters.dateTo}
              onChange={(event) =>
                setFilters((current) => ({
                  ...current,
                  dateTo: event.target.value,
                }))
              }
              className={inputClass}
            />
          </div>
          <div className="flex items-end gap-2">
            <Button variant="emerald" onClick={applyFilters} className="flex-1">
              Aplicar filtros
            </Button>
            <Button variant="ghost" onClick={clearFilters}>
              Limpar
            </Button>
          </div>
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.45fr)]">
        <Card className="overflow-hidden p-0">
          <div className="flex items-center justify-between border-b border-border/70 p-4">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
              Histórico de documentos
            </h2>
            <span className="text-xs text-[#718096]">{documents.length}</span>
          </div>
          {loadingList ? (
            <p className="p-4 text-sm text-[#718096]">Carregando...</p>
          ) : documents.length === 0 ? (
            <p className="p-4 text-sm text-[#718096]">
              Nenhum documento encontrado para os filtros aplicados.
            </p>
          ) : (
            <ul className="max-h-[680px] divide-y divide-border/60 overflow-y-auto">
              {documents.map((doc) => {
                const active = selected?.id === doc.id;
                const displayStatus =
                  doc.status === "confirmed" ? "confirmed" : doc.status;
                return (
                  <li key={doc.id} className="relative">
                    <div
                      className={cn(
                        "flex items-stretch transition-colors",
                        active ? "bg-[#E8F7F0]" : "hover:bg-surface-elevated"
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => void loadDetail(doc.id)}
                        className="min-w-0 flex-1 px-4 py-3 text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-medium text-[#1B2A38]">
                            {doc.original_filename}
                          </span>
                          <span
                            className={cn(
                              "shrink-0 rounded border px-2 py-1 text-[10px] font-semibold uppercase tracking-wider",
                              STATUS_STYLE[displayStatus] ??
                                "border-white/20 bg-[#EAF0F3] text-[#718096]"
                            )}
                          >
                            {STATUS_LABEL[displayStatus] ?? displayStatus}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-[#718096]">
                          <span>{formatBytes(doc.size_bytes)}</span>
                          <span>{formatShortDateForLocale(doc.created_at, locale)}</span>
                          {doc.extracted_amount && (
                            <span className="text-[#16A36A]">
                              {formatMoney(doc.extracted_amount)}
                            </span>
                          )}
                          {doc.review_status && (
                            <span>{reviewLabel(doc.review_status)}</span>
                          )}
                          {doc.financial_entry_status === "exported" && (
                            <span className="rounded border border-[#16A36A]/35 bg-[#E8F7F0] px-1.5 py-0.5 text-[10px] font-medium text-[#16A36A]">
                              Lançado no Excel
                            </span>
                          )}
                        </div>
                      </button>
                      {!isViewer && (
                        <button
                          type="button"
                          title="Excluir comprovante"
                          aria-label={`Excluir ${doc.original_filename}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setDeleteTarget({
                              id: doc.id,
                              original_filename: doc.original_filename,
                              dateLabel: formatShortDateForLocale(doc.created_at, locale),
                              amount: doc.extracted_amount,
                            });
                          }}
                          className="flex shrink-0 items-center justify-center px-3 text-[#718096] transition-colors hover:bg-[#FDECEE] hover:text-[#E05265]"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {isPersonalWorkspace && deletedDocuments.length > 0 && (
            <div className="border-t border-[#E1E7EC] bg-[#FDECEE]/40">
              <div className="flex items-center justify-between border-b border-[#E1E7EC] px-4 py-2.5">
                <span className="text-xs font-bold uppercase tracking-wider text-[#B91C32]">
                  Documentos apagados (histórico)
                </span>
                <span className="text-xs font-semibold text-[#B91C32]">
                  {deletedDocuments.length}
                </span>
              </div>
              <ul className="divide-y divide-[#E1E7EC]">
                {deletedDocuments.map((doc) => (
                  <li key={doc.id} className="px-4 py-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="min-w-0 truncate font-semibold text-[#E05265]">
                        {doc.original_filename}
                      </span>
                      <span className="shrink-0 rounded-full bg-[#FDECEE] px-2 py-0.5 text-[10px] font-bold uppercase text-[#B91C32]">
                        APAGADO
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-[#718096]">
                      <span>
                        Responsável: {doc.deleted_by_name ?? doc.uploaded_by_name ?? user?.name ?? "Você"}
                      </span>
                      {doc.deleted_at && (
                        <span>
                          Apagado em:{" "}
                          {new Date(doc.deleted_at).toLocaleString("pt-BR", {
                            hour12: false,
                          })}
                        </span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <div className="min-w-0 space-y-4">
          {!selected ? (
            <Card>
              <p className="text-sm text-[#718096]">
                Selecione um documento no histórico para visualizar o arquivo,
                revisar os dados extraídos, editar campos, confirmar ou
                reprocessar. Os filtros acima refinam o histórico por status e
                data de envio.
              </p>
            </Card>
          ) : (
            <>
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="truncate text-base font-semibold text-[#1B2A38]">
                        {selected.original_filename}
                      </h2>
                      <span
                        className={cn(
                          "rounded border px-2 py-1 text-[10px] font-semibold uppercase tracking-wider",
                          STATUS_STYLE[selected.status] ??
                            "border-white/20 bg-[#EAF0F3] text-[#718096]"
                        )}
                      >
                        {STATUS_LABEL[selected.status] ?? selected.status}
                      </span>
                      {selected.review_status && (
                        <span
                          className={cn(
                            "rounded border px-2 py-1 text-[10px] font-semibold uppercase tracking-wider",
                            selected.review_status === "confirmed"
                              ? "border-emerald-light/50 bg-[#E8F7F0] text-[#16A36A]"
                              : selected.review_status === "possible_duplicate"
                                ? "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]"
                                : "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]"
                          )}
                        >
                          {reviewLabel(selected.review_status)}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-[#718096]">
                      {selected.mime_type} · {formatBytes(selected.size_bytes)} ·{" "}
                      {selected.page_count ?? "?"} página(s) · enviado em{" "}
                      {formatDateTimeForLocale(selected.created_at, locale)}
                    </p>
                    {selected.processing_duration_ms !== null && (
                      <p className="mt-1 text-xs text-[#718096]">
                        Duração do processamento:{" "}
                        {selected.processing_duration_ms} ms
                      </p>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {(selected.status === "uploaded" ||
                      selected.status === "failed") && (
                      <Button
                        variant="emerald"
                        disabled={isProcessing || isConfirmed}
                        onClick={() => void runProcess(selected.id, false)}
                      >
                        <RefreshCw className="mr-2 h-4 w-4" />
                        {processingId === selected.id
                          ? "Processando..."
                          : "Processar OCR"}
                      </Button>
                    )}
                    {!isConfirmed &&
                      !["uploaded", "failed", "processing"].includes(
                        selected.status
                      ) && (
                        <Button
                          variant="ghost"
                          disabled={isProcessing}
                          onClick={() => {
                            if (hasManualEdits) {
                              setReprocessPromptOpen(true);
                            } else {
                              void runProcess(selected.id, true, false);
                            }
                          }}
                        >
                          <RefreshCw
                            className={cn(
                              "mr-2 h-4 w-4",
                              processingId === selected.id && "animate-spin"
                            )}
                          />
                          {processingId === selected.id
                            ? "Reprocessando..."
                            : "Reprocessar OCR"}
                        </Button>
                      )}
                    {!isViewer && (
                      <Button
                        type="button"
                        variant="ghost"
                        disabled={isProcessing || deleting}
                        onClick={() =>
                          setDeleteTarget({
                            id: selected.id,
                            original_filename: selected.original_filename,
                            dateLabel: selected.extraction?.fields?.date
                              ? formatIsoDateForLocale(selected.extraction.fields.date, locale)
                              : formatShortDateForLocale(selected.created_at, locale),
                            amount: selected.extraction?.fields?.amount ?? null,
                          })
                        }
                        className="text-[#E05265] hover:bg-[#FDECEE] hover:text-[#E05265]"
                      >
                        <Trash2 className="mr-1.5 h-4 w-4" />
                        Excluir
                      </Button>
                    )}
                  </div>
                </div>

                {reprocessPromptOpen && !isConfirmed && (
                  <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-100">
                    <p className="font-medium">
                      Este comprovante possui alterações manuais salvas. Como
                      deseja reprocessar o OCR?
                    </p>
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <Button
                        variant="emerald"
                        disabled={isProcessing}
                        onClick={() => void runProcess(selected.id, true, false)}
                      >
                        Preservar edições manuais
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={isProcessing}
                        onClick={() => void runProcess(selected.id, true, true)}
                      >
                        Substituir pelos dados do OCR
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={isProcessing}
                        onClick={() => setReprocessPromptOpen(false)}
                      >
                        Cancelar
                      </Button>
                    </div>
                  </div>
                )}

                {isProcessing && (
                  <div className="mt-3 flex items-center gap-2 text-xs text-[#16A36A]">
                    <Clock className="h-4 w-4 animate-pulse" />
                    {uploading
                      ? "Enviando arquivo..."
                      : "Executando OCR local (Tesseract/Poppler)..."}
                  </div>
                )}
                {selected.error_message && (
                  <div className="mt-3 rounded border border-red-500/30 bg-[#FDECEE] p-2 text-xs text-[#E05265]">
                    {selected.error_message}
                  </div>
                )}
              </Card>

              <Card>
                <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
                  Arquivo original
                </h3>
                {previewError ? (
                  <p className="text-sm text-[#E05265]">{previewError}</p>
                ) : !previewUrl ? (
                  <p className="text-sm text-[#718096]">
                    Carregando pré-visualização...
                  </p>
                ) : selected.mime_type === "application/pdf" ? (
                  <iframe
                    src={previewUrl}
                    title={`Pré-visualização de ${selected.original_filename}`}
                    className="h-[320px] w-full rounded border border-border bg-white sm:h-[380px]"
                  />
                ) : (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={previewUrl}
                    alt={`Pré-visualização de ${selected.original_filename}`}
                    className="mx-auto max-h-[340px] w-auto max-w-full rounded border border-border sm:max-h-[400px]"
                  />
                )}
              </Card>

              {extraction ? (
                <>
                  {isConfirmed ? (
                    <div className="space-y-3">
                      <div className="rounded-lg border border-[#16A36A]/35 bg-[#E8F7F0] p-3">
                        <div className="flex items-start gap-2 text-sm text-[#16A36A]">
                          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                          <div>
                            <p className="font-medium">
                              Lançamento confirmado após conferência humana.
                            </p>
                            <p className="mt-0.5 text-xs text-[#16A36A]/80">
                              Confirmado por{" "}
                              {extraction.confirmed_by_name ??
                                extraction.confirmed_by ??
                                "usuário"}{" "}
                              em{" "}
                              {formatDateTimeForLocale(
                                extraction.confirmed_at,
                                locale
                              )}
                              . Campos bloqueados.
                            </p>
                          </div>
                        </div>
                      </div>

                      <Card className="border-[#16A36A]/30 p-4">
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <FileSpreadsheet className="h-4 w-4 text-[#16A36A]" />
                            <h3 className="text-sm font-semibold uppercase tracking-wider text-[#1B2A38]">
                              Lançamento financeiro e Excel (.xlsx)
                            </h3>
                          </div>
                          {selected.financial_entry_status === "exported" && (
                            <span className="rounded border border-emerald-light/50 bg-[#E8F7F0] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#16A36A]">
                              Lançado no Excel
                            </span>
                          )}
                        </div>

                        {entryFeedback && (
                          <div className="mb-3">
                            <FormAlert variant={entryFeedback.variant}>
                              {entryFeedback.message}
                            </FormAlert>
                          </div>
                        )}

                        {selected.financial_entry_status === "exported" ? (
                          <div className="space-y-3 text-xs text-[#263B4D]">
                            <p className="font-medium text-[#16A36A]">
                              Este comprovante já possui um lançamento financeiro.
                            </p>
                            {selected.financial_entry_exported_at && (
                              <p className="text-[#718096]">
                                Exportado para Excel em{" "}
                                {formatDateTimeForLocale(
                                  selected.financial_entry_exported_at,
                                  locale
                                )}
                                .
                              </p>
                            )}
                            <div className="flex flex-wrap gap-2">
                              <Link
                                href="/lancamentos"
                                className="inline-flex items-center gap-1.5 rounded-md border border-[#1B2A38]/40/60 bg-[#E8F7F0] px-3 py-2 text-xs font-medium text-[#16A36A] hover:bg-emerald-dark/25"
                              >
                                <FileSpreadsheet className="h-3.5 w-3.5" />
                                Ver em Lançamentos
                              </Link>
                              <Link
                                href="/planilhas"
                                className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-2 text-xs font-medium text-[#1B2A38] hover:border-[#1B2A38]/40 hover:text-[#16A36A]"
                              >
                                <FileSpreadsheet className="h-3.5 w-3.5" />
                                Abrir em Planilhas
                              </Link>
                            </div>
                          </div>
                        ) : (
                          <div className="space-y-3">
                            <p className="text-xs text-[#718096]">
                              Classifique a movimentação para registrar o
                              lançamento no PostgreSQL e atualizar sua planilha
                              Excel (.xlsx). O sistema registra os dados
                              declarados no documento e não verifica liquidação
                              bancária.
                            </p>
                            <div className="grid gap-3 sm:grid-cols-2">
                              <div className="space-y-1">
                                <label
                                  htmlFor="entry-movement-type"
                                  className="block text-[10px] uppercase tracking-wider text-[#718096]"
                                >
                                  Tipo de movimentação *
                                </label>
                                <select
                                  id="entry-movement-type"
                                  value={movementType}
                                  onChange={(e) => {
                                    setEntryFeedback(null);
                                    setMovementType(
                                      e.target.value as MovementType | ""
                                    );
                                  }}
                                  disabled={exportingEntry}
                                  className={inputClass}
                                >
                                  <option value="">
                                    Selecione (PIX recebido ou PIX enviado)
                                  </option>
                                  <option value="pix_received">
                                    PIX recebido
                                  </option>
                                  <option value="pix_sent">PIX enviado</option>
                                </select>
                              </div>
                              <div className="space-y-1">
                                <label
                                  htmlFor="entry-category"
                                  className="block text-[10px] uppercase tracking-wider text-[#718096]"
                                >
                                  Categoria (opcional)
                                </label>
                                <input
                                  id="entry-category"
                                  type="text"
                                  value={entryCategory}
                                  onChange={(e) =>
                                    setEntryCategory(e.target.value)
                                  }
                                  placeholder="Ex.: Serviços, Fornecedor..."
                                  disabled={exportingEntry}
                                  className={inputClass}
                                />
                              </div>
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                              <Button
                                variant="emerald"
                                disabled={exportingEntry || !movementType}
                                onClick={() =>
                                  void handleGenerateFinancialEntry()
                                }
                              >
                                <FileSpreadsheet className="mr-2 h-4 w-4" />
                                {exportingEntry
                                  ? "Gerando lançamento..."
                                  : "Gerar lançamento no Excel"}
                              </Button>
                            </div>
                          </div>
                        )}
                      </Card>
                    </div>
                  ) : (
                    <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
                      <div className="flex items-start gap-2 text-xs text-[#9A6700]">
                        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                        <p>
                          Resultado do OCR pendente de conferência humana. O
                          sistema não confirma autenticidade nem liquidação do
                          PIX pela leitura do documento. Edite os campos se
                          necessário e só então confirme o lançamento.
                        </p>
                      </div>
                    </div>
                  )}

                  <Card>
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
                          Revisão e confirmação
                        </h3>
                        {activeBankProfile && (
                          <span className="rounded border border-[#16A36A]/30 bg-[#E8F7F0] px-2 py-0.5 text-[10px] font-medium text-[#16A36A]">
                            Perfil bancário: {activeBankProfile.name}
                          </span>
                        )}
                      </div>
                      {extraction.review_status === "possible_duplicate" && (
                        <span className="rounded border border-amber-500/30 bg-[#FEF6E7] px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#9A6700]">
                          Possível duplicidade — corrija o identificador antes de
                          confirmar
                        </span>
                      )}
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      {REVIEW_FIELDS.map((field) => {
                        const missing =
                          field.key === "date_time"
                            ? missingSet.has("date")
                            : missingSet.has(field.key);
                        const inputId = `review-${field.key}`;
                        const dynamicLabel = getFieldLabel(
                          field.key,
                          activeBankProfile
                        );
                        return (
                          <div
                            key={field.key}
                            className={cn(
                              "space-y-1.5",
                              field.fullWidth && "sm:col-span-2"
                            )}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <label
                                htmlFor={inputId}
                                className="text-[10px] uppercase tracking-wider text-[#718096]"
                              >
                                {dynamicLabel}
                              </label>
                              {missing && (
                                <span className="rounded border border-amber-500/30 bg-[#FEF6E7] px-1.5 py-0.5 text-[10px] text-[#9A6700]">
                                  Ausente
                                </span>
                              )}
                            </div>
                            <div className="space-y-1.5">
                              <input
                                id={inputId}
                                name={field.key}
                                type="text"
                                inputMode={field.inputMode}
                                value={reviewForm[field.key]}
                                onChange={(event) => {
                                  setReviewFeedback(null);
                                  setReviewForm((current) => ({
                                    ...current,
                                    [field.key]: event.target.value,
                                  }));
                                }}
                                placeholder={field.placeholder}
                                disabled={formDisabled}
                                className={cn(
                                  inputClass,
                                  missing && "border-amber-500/40",
                                  isConfirmed && "opacity-70"
                                )}
                              />
                              {field.key === "date_time" && !formDisabled && (
                                <div className="flex flex-wrap gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setReviewFeedback(null);
                                      setReviewForm((c) => {
                                        const dateOnly = c.date_time.trim().split(/\s+/)[0] || "";
                                        return {
                                          ...c,
                                          date_time: dateOnly ? `${dateOnly} 09:00` : "09:00",
                                        };
                                      });
                                    }}
                                    className="rounded border border-border px-2 py-0.5 text-[10px] text-[#718096] hover:border-[#1B2A38]/40 hover:text-[#1B2A38]"
                                  >
                                    Manhã (09:00)
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setReviewFeedback(null);
                                      setReviewForm((c) => {
                                        const dateOnly = c.date_time.trim().split(/\s+/)[0] || "";
                                        return {
                                          ...c,
                                          date_time: dateOnly ? `${dateOnly} 21:00` : "21:00",
                                        };
                                      });
                                    }}
                                    className="rounded border border-border px-2 py-0.5 text-[10px] text-[#718096] hover:border-[#1B2A38]/40 hover:text-[#1B2A38]"
                                  >
                                    Noite (21:00)
                                  </button>
                                </div>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {reviewFeedback && (
                      <div className="mt-4">
                        <FormAlert variant={reviewFeedback.variant}>
                          {reviewFeedback.message}
                        </FormAlert>
                      </div>
                    )}

                    {hasUnsavedChanges && (
                      <div className="mt-4 flex items-center gap-2 rounded-lg border border-amber-500/30 bg-[#FEF6E7] px-3 py-2 text-xs text-[#9A6700]">
                        <AlertCircle className="h-4 w-4 shrink-0" />
                        <span>
                          Você possui alterações não salvas. Clique em{" "}
                          <strong>Salvar revisão</strong> antes de confirmar o
                          lançamento.
                        </span>
                      </div>
                    )}

                    {!isConfirmed && (
                      <div className="mt-4 space-y-3">
                        <div className="grid gap-3 rounded-lg border border-border/60 bg-[#F5F7F9] p-3 sm:grid-cols-2">
                          <div className="space-y-1">
                            <label
                              htmlFor="confirm-movement-type"
                              className="block text-[10px] uppercase tracking-wider text-[#718096]"
                            >
                              Tipo de movimentação (para planilha mensal automática)
                            </label>
                            <select
                              id="confirm-movement-type"
                              value={movementType}
                              onChange={(e) =>
                                setMovementType(
                                  e.target.value as MovementType | ""
                                )
                              }
                              disabled={formDisabled}
                              className={inputClass}
                            >
                              <option value="">
                                Detectar automaticamente (ou selecionar depois)
                              </option>
                              <option value="pix_received">PIX recebido</option>
                              <option value="pix_sent">PIX enviado</option>
                            </select>
                          </div>
                          <div className="space-y-1">
                            <label
                              htmlFor="confirm-category"
                              className="block text-[10px] uppercase tracking-wider text-[#718096]"
                            >
                              Categoria (opcional)
                            </label>
                            <input
                              id="confirm-category"
                              type="text"
                              value={entryCategory}
                              onChange={(e) => setEntryCategory(e.target.value)}
                              placeholder="Ex.: Serviços, Fornecedor..."
                              disabled={formDisabled}
                              className={inputClass}
                            />
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            variant={hasUnsavedChanges ? "emerald" : "ghost"}
                            disabled={formDisabled}
                            onClick={() => void handleSaveReview()}
                          >
                            <Save className="mr-2 h-4 w-4" />
                            {reviewSaving ? "Salvando..." : "Salvar revisão"}
                          </Button>
                          <Button
                            variant="emerald"
                            disabled={
                              !canReview ||
                              hasUnsavedChanges ||
                              confirming ||
                              reviewSaving ||
                              isProcessing
                            }
                            title={
                              hasUnsavedChanges
                                ? "Salve a revisão antes de confirmar"
                                : undefined
                            }
                            onClick={() => void handleConfirm()}
                          >
                            <CheckCircle2 className="mr-2 h-4 w-4" />
                            {confirming
                              ? "Confirmando..."
                              : "Confirmar lançamento"}
                          </Button>
                          <span className="text-xs text-[#718096]">
                            Ao confirmar com o tipo selecionado, a planilha
                            mensal (.xlsx) é atualizada automaticamente.
                          </span>
                        </div>
                      </div>
                    )}

                    {(() => {
                      const visibleMissing = Array.from(
                        new Set(
                          extraction.missing_fields
                            .filter((f) => !IGNORED_MISSING_FIELDS.has(f))
                            .map((f) => (f === "date" || f === "time" ? "date_time" : f))
                        )
                      );
                      const visibleAlerts = extraction.alerts.filter(
                        (a) => !isIgnoredAlert(a)
                      );
                      return (
                        <>
                          {visibleMissing.length > 0 && (
                            <div className="mt-4">
                              <h4 className="mb-1 text-xs uppercase tracking-wider text-[#718096]">
                                Campos ausentes ({visibleMissing.length})
                              </h4>
                              <div className="flex flex-wrap gap-1.5">
                                {visibleMissing.map((field) => (
                                  <span
                                    key={field}
                                    className="rounded border border-[#E1E7EC] bg-[#F5F7F9] px-2 py-1 text-xs text-[#263B4D]"
                                  >
                                    {getFieldLabel(field, activeBankProfile)}
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}

                          {visibleAlerts.length > 0 && (
                            <div className="mt-4">
                              <h4 className="mb-1 text-xs uppercase tracking-wider text-[#718096]">
                                Alertas
                              </h4>
                              <ul className="space-y-1.5">
                                {visibleAlerts.map((alert) => (
                                  <li
                                    key={alert}
                                    className="flex items-start gap-2 rounded border border-amber-500/20 bg-amber-500/5 px-2.5 py-1.5 text-xs text-[#9A6700]"
                                  >
                                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                                    {alert}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </>
                      );
                    })()}

                    {Boolean(extraction.metadata?.manual_review) && (
                      <div className="mt-3 rounded border border-[#1B2A38]/20 bg-[#EAF0F3] p-2.5 text-xs text-[#263B4D]">
                        <p>Revisão humana registrada.</p>
                      </div>
                    )}
                  </Card>

                  <Card>
                    <div className="mb-3 flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <History className="h-4 w-4 text-[#16A36A]" />
                        <h3 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
                          Histórico de alterações
                        </h3>
                      </div>
                      <button
                        type="button"
                        onClick={() => void refreshHistory(selected.id)}
                        className="inline-flex items-center gap-1 text-xs text-[#718096] hover:text-[#16A36A]"
                      >
                        <RefreshCw
                          className={cn(
                            "h-3.5 w-3.5",
                            historyLoading && "animate-spin"
                          )}
                        />
                        Atualizar
                      </button>
                    </div>
                    {historyLoading ? (
                      <p className="text-sm text-[#718096]">
                        Carregando histórico...
                      </p>
                    ) : historyError ? (
                      <FormAlert variant="error">{historyError}</FormAlert>
                    ) : historyEvents.length === 0 ? (
                      <p className="text-sm text-[#718096]">
                        Nenhum evento de histórico registrado.
                      </p>
                    ) : (
                      <ul className="space-y-2">
                        {historyEvents.map((event) => {
                          const diffKeys = changedDataKeys(event);
                          return (
                            <li
                              key={event.id}
                              className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span
                                  className={cn(
                                    "rounded border px-2 py-1 text-[10px] font-semibold uppercase tracking-wider",
                                    HISTORY_ACTION_STYLE[event.action] ??
                                      "border-[#E1E7EC] bg-[#F5F7F9] text-[#718096]"
                                  )}
                                >
                                  {HISTORY_ACTION_LABEL[event.action] ??
                                    event.action}
                                </span>
                                <span className="text-[11px] text-[#718096]">
                                  {formatDateTimeForLocale(event.created_at, locale)}
                                </span>
                              </div>
                              <p className="mt-1.5 text-xs text-[#718096]">
                                Ator:{" "}
                                <span className="text-[#1B2A38]">
                                  {event.actor_name ?? event.actor_email ?? "—"}
                                </span>
                                {event.actor_email &&
                                  event.actor_name &&
                                  ` (${event.actor_email})`}
                              </p>
                              {diffKeys.length > 0 && (
                                <div className="mt-2">
                                  <p className="mb-1 text-[10px] uppercase tracking-wider text-[#94A3B8]">
                                    Campos alterados
                                  </p>
                                  <div className="flex flex-wrap gap-1.5">
                                    {diffKeys.map((key) => (
                                      <span
                                        key={key}
                                        className="rounded border border-[#E1E7EC] bg-[#F5F7F9] px-1.5 py-0.5 text-[10px] text-[#718096]"
                                      >
                                        {getFieldLabel(key, activeBankProfile)}
                                      </span>
                                    ))}
                                  </div>
                                  <details className="mt-2">
                                    <summary className="cursor-pointer text-[10px] uppercase tracking-wider text-[#94A3B8] hover:text-[#718096]">
                                      Antes / depois (auditoria)
                                    </summary>
                                    <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap break-words rounded bg-[#F5F7F9] p-2 font-mono text-[10px] text-[#718096]">
                                      {JSON.stringify(
                                        {
                                          before: event.before_data,
                                          after: event.after_data,
                                        },
                                        null,
                                        2
                                      )}
                                    </pre>
                                  </details>
                                </div>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </Card>
                </>
              ) : (
                <Card>
                  <div className="flex items-center gap-2 text-sm text-[#718096]">
                    <Copy className="h-4 w-4" />
                    Nenhuma extração disponível. Processe o documento com OCR.
                  </div>
                </Card>
              )}
            </>
          )}
        </div>
      </div>

      {/* Modal de confirmação obrigatória para exclusão definitiva */}
      {deleteTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-doc-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#14212C]/60 p-4 backdrop-blur-[1px]"
        >
          <Card className="w-full max-w-md p-6 shadow-xl">
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#FDECEE] text-[#E05265]">
                <Trash2 className="h-5 w-5" />
              </span>
              <div>
                <h3
                  id="delete-doc-title"
                  className="text-base font-bold text-[#1B2A38]"
                >
                  Excluir comprovante?
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-[#718096]">
                  Tem certeza de que deseja excluir este comprovante? Esta ação
                  removerá definitivamente o documento e os lançamentos
                  financeiros vinculados a ele.
                </p>
              </div>
            </div>

            <div className="mt-4 space-y-1.5 rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] p-3.5 text-xs">
              <div className="flex justify-between gap-2">
                <span className="text-[#718096]">Arquivo:</span>
                <span className="truncate font-semibold text-[#1B2A38]">
                  {deleteTarget.original_filename}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[#718096]">Data:</span>
                <span className="font-mono text-[#1B2A38]">
                  {deleteTarget.dateLabel}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[#718096]">Valor identificado:</span>
                <span className="font-semibold text-[#1B2A38]">
                  {deleteTarget.amount ? formatMoney(deleteTarget.amount) : "—"}
                </span>
              </div>
            </div>

            <div className="mt-5 flex justify-end gap-2.5">
              <Button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
              >
                Cancelar
              </Button>
              <Button
                type="button"
                disabled={deleting}
                onClick={() => void handleConfirmDelete()}
                className="border-[#E05265] bg-[#E05265] text-white hover:bg-[#C83E51]"
              >
                <Trash2 className="mr-1.5 h-4 w-4" />
                {deleting ? "Excluindo..." : "Excluir definitivamente"}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

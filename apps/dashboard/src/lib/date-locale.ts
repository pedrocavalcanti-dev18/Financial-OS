/**
 * Padronização brasileira de datas e horários (Ordem 008).
 *
 * O backend armazena e troca datas sempre em ISO 8601 (AAAA-MM-DD).
 * Toda apresentação na interface segue o padrão brasileiro:
 *   - Datas: DD/MM/AAAA
 *   - Data e horário: DD/MM/AAAA HH:mm
 *   - Valores monetários: R$ 1.250,99
 */

export type DateOrder = "DMY" | "MDY" | "YMD";

export function getSystemLocale(_preferredLocale?: string | null): string {
  return "pt-BR";
}

export function getDateOrderForLocale(_locale = "pt-BR"): {
  order: DateOrder;
  separator: string;
} {
  return { order: "DMY", separator: "/" };
}

export function getDatePlaceholder(_locale = "pt-BR"): string {
  return "dd/mm/aaaa";
}

export function formatIsoDateForLocale(
  isoDate: string | null | undefined,
  _locale = "pt-BR"
): string {
  if (!isoDate) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!match) return isoDate;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const utc = new Date(Date.UTC(year, month - 1, day));
  if (
    utc.getUTCFullYear() !== year ||
    utc.getUTCMonth() + 1 !== month ||
    utc.getUTCDate() !== day
  ) {
    return isoDate;
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(day)}/${pad(month)}/${year}`;
}

function isValidCalendarDate(year: number, month: number, day: number): boolean {
  if (year < 1990 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) {
    return false;
  }
  const utc = new Date(Date.UTC(year, month - 1, day));
  return (
    utc.getUTCFullYear() === year &&
    utc.getUTCMonth() + 1 === month &&
    utc.getUTCDate() === day
  );
}

function toIsoDate(year: number, month: number, day: number): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${year}-${pad(month)}-${pad(day)}`;
}

export function parseLocaleDateInput(
  rawValue: string,
  _locale = "pt-BR"
): { iso: string | null; error: string | null } {
  const trimmed = rawValue.trim();
  if (!trimmed) return { iso: null, error: null };

  // Aceita ISO AAAA-MM-DD diretamente
  const isoMatch = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(trimmed);
  if (isoMatch) {
    const year = Number(isoMatch[1]);
    const month = Number(isoMatch[2]);
    const day = Number(isoMatch[3]);
    if (!isValidCalendarDate(year, month, day)) {
      return { iso: null, error: "Data inválida. Use o formato dd/mm/aaaa." };
    }
    return { iso: toIsoDate(year, month, day), error: null };
  }

  // Padrão brasileiro DD/MM/AAAA (ou separadores - e .)
  const numMatch = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$/.exec(trimmed);
  if (!numMatch) {
    return { iso: null, error: "Formato de data inválido. Use dd/mm/aaaa." };
  }

  const day = Number(numMatch[1]);
  const month = Number(numMatch[2]);
  let year = Number(numMatch[3]);
  if (year < 100) {
    year = year < 70 ? 2000 + year : 1900 + year;
  }
  if (!isValidCalendarDate(year, month, day)) {
    return { iso: null, error: "Data inválida. Use o formato dd/mm/aaaa." };
  }
  return { iso: toIsoDate(year, month, day), error: null };
}

export function formatDateTimeForLocale(
  value: string | null | undefined,
  _locale = "pt-BR"
): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatShortDateForLocale(
  value: string | null | undefined,
  _locale = "pt-BR"
): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
}

export function formatCurrencyBRL(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "R$ 0,00";
  const num = typeof value === "number" ? value : Number(value);
  if (Number.isNaN(num)) return String(value);
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(num);
}

/**
 * Retorna o mês e ano atuais no fuso horário brasileiro (America/Sao_Paulo).
 */
export function getCurrentBrazilYearMonth(): { year: number; month: number } {
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Sao_Paulo",
      year: "numeric",
      month: "2-digit",
    }).formatToParts(new Date());
    const year = Number(parts.find((p) => p.type === "year")?.value);
    const month = Number(parts.find((p) => p.type === "month")?.value);
    if (year >= 1990 && month >= 1 && month <= 12) {
      return { year, month };
    }
  } catch {
    // fallback para relógio local
  }
  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
}

/**
 * Formata horários estritamente no padrão brasileiro de 24 horas (HH:mm).
 * Converte formatos AM/PM (ex.: "09:00 PM" -> "21:00") e HH:mm:ss -> HH:mm.
 */
export function formatTime24h(value: string | null | undefined): string {
  if (!value) return "—";
  const trimmed = value.trim();
  if (!trimmed) return "—";

  const ampm = /^(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])$/.exec(trimmed);
  if (ampm) {
    let h = Number(ampm[1]);
    const m = Number(ampm[2]);
    const period = ampm[3].toUpperCase();
    if (period === "PM" && h < 12) h += 12;
    if (period === "AM" && h === 12) h = 0;
    if (h >= 0 && h <= 23 && m >= 0 && m <= 59) {
      return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
    }
  }

  const h24 = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(trimmed);
  if (h24) {
    const h = Number(h24[1]);
    const m = Number(h24[2]);
    if (h >= 0 && h <= 23 && m >= 0 && m <= 59) {
      return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
    }
  }

  return trimmed;
}

/**
 * Valida entrada manual de horário no formato 24h (HH:mm).
 */
export function parseTime24hInput(raw: string): {
  time: string | null;
  error: string | null;
} {
  const trimmed = raw.trim();
  if (!trimmed) return { time: null, error: null };
  const formatted = formatTime24h(trimmed);
  if (!/^\d{2}:\d{2}$/.test(formatted)) {
    return {
      time: null,
      error: "Horário inválido. Use o formato 24 horas (HH:mm, ex.: 21:00).",
    };
  }
  return { time: formatted, error: null };
}

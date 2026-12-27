"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import {
  ArrowRight,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  Compass,
  FileCheck2,
  FileText,
  Layers,
  LineChart,
  Menu,
  MessageSquare,
  ShieldCheck,
  Sparkles,
  Table,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import { FINANCE_APP_NAME } from "@/lib/brand";
import { cn } from "@/lib/cn";

const NAV_LINKS = [
  { href: "#quem-somos", label: "Quem somos" },
  { href: "#servicos", label: "Serviços" },
  { href: "#experts", label: "Experts" },
  { href: "#contatos", label: "Contatos" },
] as const;

const SERVICES = [
  {
    icon: Wallet,
    title: "Gestão de movimentações",
    description:
      "Acompanhe recebimentos, pagamentos e histórico financeiro.",
  },
  {
    icon: FileText,
    title: "Comprovantes",
    description:
      "Centralize documentos financeiros e acompanhe seu processamento.",
  },
  {
    icon: FileCheck2,
    title: "Conferência inteligente",
    description:
      "Organize as informações extraídas dos comprovantes e mantenha a confirmação sob controle humano.",
  },
  {
    icon: Table,
    title: "Planilhas financeiras",
    description:
      "Consulte movimentações organizadas em uma visualização online e exporte seus dados.",
  },
  {
    icon: BarChart3,
    title: "Relatórios",
    description:
      "Analise recebimentos, pagamentos, saldos e indicadores financeiros.",
  },
  {
    icon: CalendarClock,
    title: "Pagamentos parcelados",
    description:
      "Acompanhe parcelas, vencimentos e pagamentos.",
  },
] as const;

const EXPERT_PILLARS = [
  {
    icon: Layers,
    title: "Organização financeira",
    description:
      "Estrutura clara para centralizar comprovantes, lançamentos e compromissos mensais sem dispersão.",
  },
  {
    icon: ShieldCheck,
    title: "Controle de movimentações",
    description:
      "Rastreabilidade completa de cada entrada e saída confirmada, com conferência humana dedicada.",
  },
  {
    icon: LineChart,
    title: "Análise de resultados",
    description:
      "Indicadores objetivos de recebimentos, gastos e saldo para acompanhar a evolução do período.",
  },
  {
    icon: Compass,
    title: "Planejamento financeiro",
    description:
      "Visibilidade antecipada de parcelas futuras e vencimentos para decisões mais previsíveis.",
  },
  {
    icon: TrendingUp,
    title: "Eficiência operacional",
    description:
      "Fluxo contínuo entre captura de comprovantes, conferência, planilhas mensais e relatórios.",
  },
] as const;

function Reveal({
  children,
  className,
  delayMs = 0,
}: {
  children: ReactNode;
  className?: string;
  delayMs?: number;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -40px 0px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      style={{ transitionDelay: `${delayMs}ms` }}
      className={cn(
        "transition-all duration-700 ease-out",
        visible ? "translate-y-0 opacity-100" : "translate-y-6 opacity-0",
        className
      )}
    >
      {children}
    </div>
  );
}

export function InstitutionalLanding() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [headerElevated, setHeaderElevated] = useState(false);

  useEffect(() => {
    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let rafId = 0;
    const onScroll = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        const y = window.scrollY || 0;
        setHeaderElevated(y > 24);
        if (!reducedMotion) {
          const vh = Math.max(window.innerHeight, 600);
          setScrollProgress(Math.min(1, Math.max(0, y / (vh * 0.85))));
        }
      });
    };

    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, []);

  const heroBlurPx = Math.round(scrollProgress * 8 * 10) / 10;
  const heroScale = 1 + scrollProgress * 0.06;
  const heroOverlayOpacity = 0.18 + scrollProgress * 0.62;

  return (
    <div
      data-keep-light="true"
      className="min-h-screen bg-white text-[#1B2A38] selection:bg-[#1B2A38] selection:text-white"
    >
      {/* Header Institucional Sticky */}
      <header
        className={cn(
          "sticky top-0 z-50 w-full border-b transition-all duration-300",
          headerElevated
            ? "border-[#E1E7EC] bg-white/95 shadow-sm backdrop-blur-md"
            : "border-transparent bg-white/85 backdrop-blur-md"
        )}
      >
        <div className="mx-auto flex h-20 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          {/* Esquerda: Logo + Finance OS */}
          <a
            href="#inicio"
            className="flex items-center gap-3 focus:outline-none"
          >
            <span className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-xl border border-[#E1E7EC] bg-white p-1.5 shadow-sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/logo.png"
                alt={FINANCE_APP_NAME}
                className="h-full w-full object-contain"
              />
            </span>
            <div className="leading-tight">
              <span className="block text-base font-bold tracking-tight text-[#1B2A38]">
                {FINANCE_APP_NAME}
              </span>
              <span className="block text-[10px] font-semibold uppercase tracking-[0.16em] text-[#718096]">
                Gestão Financeira
              </span>
            </div>
          </a>

          {/* Centro: Navegação */}
          <nav
            aria-label="Navegação institucional"
            className="hidden items-center gap-8 md:flex"
          >
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="text-sm font-medium text-[#263B4D] transition-colors hover:text-[#1B2A38]"
              >
                {item.label}
              </a>
            ))}
          </nav>

          {/* Direita: Botão Entrar + Menu Mobile */}
          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="inline-flex items-center gap-2 rounded-xl bg-[#1B2A38] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-[#263B4D]"
            >
              <span>Entrar</span>
              <ArrowRight className="h-4 w-4" />
            </Link>

            <button
              type="button"
              aria-label={mobileOpen ? "Fechar menu" : "Abrir menu"}
              onClick={() => setMobileOpen((v) => !v)}
              className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#E1E7EC] bg-white text-[#1B2A38] md:hidden"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Menu Mobile */}
        {mobileOpen && (
          <div className="border-t border-[#E1E7EC] bg-white px-4 py-4 md:hidden">
            <nav className="flex flex-col space-y-2">
              {NAV_LINKS.map((item) => (
                <a
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3 py-2.5 text-sm font-medium text-[#1B2A38] hover:bg-[#F5F7F9]"
                >
                  {item.label}
                </a>
              ))}
            </nav>
          </div>
        )}
      </header>

      {/* Hero — Imagem Principal em Tela Cheia com Degradê e Desfoque Progressivo */}
      <section
        id="inicio"
        className="relative h-[calc(100vh-5rem)] min-h-[560px] w-full overflow-hidden bg-[#1B2A38]"
      >
        <div
          className="absolute inset-0 will-change-transform"
          style={{
            transform: `scale(${heroScale})`,
            filter: heroBlurPx > 0 ? `blur(${heroBlurPx}px)` : "none",
          }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/hero-finance-os.jpg"
            alt="Estratégia e clareza financeira no Finance OS"
            className="h-full w-full object-cover object-center"
          />
        </div>

        {/* Véu esbranquiçado progressivo conforme a rolagem */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 transition-opacity duration-150"
          style={{
            background:
              "linear-gradient(180deg, rgba(27,42,56,0.28) 0%, rgba(27,42,56,0.12) 38%, rgba(255,255,255,0.72) 78%, rgba(255,255,255,1) 100%)",
          }}
        />
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-white"
          style={{ opacity: Math.max(0, heroOverlayOpacity - 0.18) }}
        />

        {/* Sutil assinatura visual na base do Hero */}
        <div className="relative z-10 mx-auto flex h-full max-w-7xl flex-col justify-end px-4 pb-14 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <span className="inline-flex items-center gap-2 rounded-full border border-[#1B2A38]/15 bg-white/90 px-3.5 py-1 text-xs font-semibold uppercase tracking-[0.14em] text-[#1B2A38] shadow-sm backdrop-blur">
              <Sparkles className="h-3.5 w-3.5 text-[#263B4D]" />
              Finance OS — Gestão Financeira
            </span>
            <h1 className="mt-4 text-3xl font-bold tracking-tight text-[#1B2A38] sm:text-5xl">
              Clareza, organização e controle em um único ambiente.
            </h1>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl bg-[#1B2A38] px-6 py-3 text-sm font-semibold text-white shadow-md transition-all hover:bg-[#263B4D]"
              >
                Acessar plataforma
                <ArrowRight className="h-4 w-4" />
              </Link>
              <a
                href="#apresentacao"
                className="inline-flex items-center gap-2 rounded-xl border border-[#1B2A38]/20 bg-white/90 px-5 py-3 text-sm font-semibold text-[#1B2A38] backdrop-blur transition-all hover:bg-white"
              >
                Conhecer o Finance OS
              </a>
            </div>
          </div>
        </div>
      </section>

      {/* Seção 6 — Apresentação Finance OS (composição editorial moderna) */}
      <section
        id="apresentacao"
        className="relative bg-white py-20 sm:py-28"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <Reveal>
            <div className="max-w-3xl">
              <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#718096]">
                Propósito
              </span>
              <h2 className="mt-3 text-3xl font-bold tracking-tight text-[#1B2A38] sm:text-4xl">
                Organização financeira começa com clareza.
              </h2>
            </div>
          </Reveal>

          <div className="mt-12 grid gap-8 lg:grid-cols-12">
            <Reveal className="space-y-5 lg:col-span-6" delayMs={80}>
              <p className="text-base leading-relaxed text-[#263B4D] sm:text-lg">
                Em um cenário onde cada movimentação importa, ter controle sobre
                as finanças deixou de ser apenas uma necessidade e passou a ser
                uma vantagem estratégica.
              </p>
              <p className="text-base leading-relaxed text-[#718096]">
                O Finance OS nasceu com o propósito de tornar a gestão
                financeira mais simples, organizada e transparente.
              </p>
              <p className="text-base leading-relaxed text-[#718096]">
                Mais do que acompanhar números, acreditamos que uma boa gestão
                começa com informações confiáveis, processos organizados e uma
                visão clara de cada movimentação.
              </p>
            </Reveal>

            <Reveal className="space-y-5 lg:col-span-6" delayMs={160}>
              <div className="rounded-2xl border border-[#E1E7EC] bg-[#F5F7F9] p-6 sm:p-8">
                <p className="text-base leading-relaxed text-[#263B4D]">
                  Com uma plataforma centralizada, o Finance OS permite
                  acompanhar recebimentos, pagamentos, comprovantes e relatórios
                  financeiros em um único ambiente.
                </p>
                <p className="mt-4 text-base leading-relaxed text-[#718096]">
                  Cada informação importa. Cada movimentação conta. E cada
                  decisão pode representar um novo passo em direção a uma gestão
                  mais eficiente.
                </p>
                <div className="mt-6 border-t border-[#E1E7EC] pt-5">
                  <p className="text-sm font-bold text-[#1B2A38] sm:text-base">
                    Finance OS — Mais clareza para suas finanças. Mais controle
                    para suas decisões.
                  </p>
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      {/* Seção 7 — Quem somos */}
      <section
        id="quem-somos"
        className="border-y border-[#E1E7EC] bg-[#F5F7F9] py-20 sm:py-24"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid items-center gap-10 lg:grid-cols-12">
            <Reveal className="lg:col-span-5">
              <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#718096]">
                Quem somos
              </span>
              <h2 className="mt-3 text-3xl font-bold tracking-tight text-[#1B2A38] sm:text-4xl">
                Tecnologia a serviço da organização financeira.
              </h2>
            </Reveal>

            <Reveal className="space-y-5 lg:col-span-7" delayMs={100}>
              <div className="rounded-2xl border border-[#E1E7EC] bg-white p-7 shadow-card sm:p-9">
                <p className="text-base leading-relaxed text-[#263B4D]">
                  O Finance OS busca transformar tarefas financeiras dispersas
                  em processos centralizados, permitindo que informações
                  importantes sejam consultadas de maneira simples e organizada.
                </p>
                <p className="mt-4 text-base leading-relaxed text-[#718096]">
                  Nossa proposta é unir tecnologia, praticidade e transparência
                  para oferecer uma experiência mais eficiente na gestão
                  financeira.
                </p>
                <div className="mt-6 grid gap-3 sm:grid-cols-3">
                  {[
                    "Processos centralizados",
                    "Conferência humana",
                    "Visão transparente",
                  ].map((pill) => (
                    <div
                      key={pill}
                      className="flex items-center gap-2 rounded-xl bg-[#F5F7F9] px-3.5 py-2.5 text-xs font-semibold text-[#1B2A38]"
                    >
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-[#16A36A]" />
                      <span>{pill}</span>
                    </div>
                  ))}
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      {/* Seção 8 — Serviços */}
      <section id="servicos" className="bg-white py-20 sm:py-24">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <Reveal>
            <div className="max-w-2xl">
              <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#718096]">
                Serviços
              </span>
              <h2 className="mt-3 text-3xl font-bold tracking-tight text-[#1B2A38] sm:text-4xl">
                Recursos pensados para a rotina financeira real.
              </h2>
              <p className="mt-3 text-base text-[#718096]">
                Todas as ferramentas essenciais reunidas em uma plataforma
                integrada e organizada.
              </p>
            </div>
          </Reveal>

          <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {SERVICES.map((svc, idx) => {
              const Icon = svc.icon;
              return (
                <Reveal key={svc.title} delayMs={idx * 60}>
                  <div className="group h-full rounded-2xl border border-[#E1E7EC] bg-white p-6 shadow-card transition-all duration-300 hover:-translate-y-1 hover:border-[#344B5D]/40 hover:shadow-card-hover">
                    <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#EAF0F3] text-[#1B2A38] transition-colors group-hover:bg-[#1B2A38] group-hover:text-white">
                      <Icon className="h-5 w-5" />
                    </span>
                    <h3 className="mt-5 text-base font-bold text-[#1B2A38]">
                      {svc.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-[#718096]">
                      {svc.description}
                    </p>
                  </div>
                </Reveal>
              );
            })}
          </div>
        </div>
      </section>

      {/* Seção 9 — Experts (pilares editoriais sem simular equipe fictícia) */}
      <section
        id="experts"
        className="border-y border-[#E1E7EC] bg-[#F5F7F9] py-20 sm:py-24"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <Reveal>
            <div className="max-w-2xl">
              <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#718096]">
                Experts
              </span>
              <h2 className="mt-3 text-3xl font-bold tracking-tight text-[#1B2A38] sm:text-4xl">
                Boas práticas e fundamentos em gestão financeira.
              </h2>
              <p className="mt-3 text-base text-[#718096]">
                Pilares que orientam o desenho do Finance OS para oferecer mais
                previsibilidade e organização operacional.
              </p>
            </div>
          </Reveal>

          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
            {EXPERT_PILLARS.map((pillar, idx) => {
              const Icon = pillar.icon;
              return (
                <Reveal key={pillar.title} delayMs={idx * 60}>
                  <div className="flex h-full flex-col rounded-2xl border border-[#E1E7EC] bg-white p-5 shadow-card transition-all hover:border-[#1B2A38]/30">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1B2A38] text-white">
                      <Icon className="h-4 w-4" />
                    </span>
                    <h3 className="mt-4 text-sm font-bold text-[#1B2A38]">
                      {pillar.title}
                    </h3>
                    <p className="mt-2 text-xs leading-relaxed text-[#718096]">
                      {pillar.description}
                    </p>
                  </div>
                </Reveal>
              );
            })}
          </div>
        </div>
      </section>

      {/* Seção 10 — Contatos */}
      <section id="contatos" className="bg-white py-20 sm:py-24">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <Reveal>
            <div className="grid items-center gap-8 rounded-3xl border border-[#E1E7EC] bg-[#F5F7F9] p-8 sm:p-12 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#718096]">
                  Contatos
                </span>
                <h2 className="mt-3 text-3xl font-bold tracking-tight text-[#1B2A38]">
                  Conheça o Finance OS na prática.
                </h2>
                <p className="mt-3 text-base leading-relaxed text-[#718096]">
                  Acesse a plataforma com sua conta para acompanhar
                  movimentações, comprovantes, planilhas online e relatórios
                  financeiros.
                </p>
                <div className="mt-6 rounded-2xl border border-[#E1E7EC] bg-white p-4">
                  <div className="flex items-start gap-3">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
                      <MessageSquare className="h-4 w-4" />
                    </span>
                    <div>
                      <p className="text-sm font-bold text-[#1B2A38]">
                        Canais oficiais de atendimento
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-[#718096]">
                        Espaço reservado para os canais oficiais de contato e
                        suporte assim que forem configurados para este ambiente.
                      </p>
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex flex-col items-start gap-4 lg:col-span-5 lg:items-end">
                <Link
                  href="/login"
                  className="inline-flex items-center gap-2 rounded-xl bg-[#1B2A38] px-7 py-3.5 text-sm font-semibold text-white shadow-md transition-all hover:bg-[#263B4D]"
                >
                  Acessar a plataforma
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <p className="text-xs text-[#718096]">
                  Acesso restrito a contas autenticadas.
                </p>
              </div>
            </div>
          </Reveal>
        </div>
      </section>

      {/* Seção 11 — Rodapé Institucional em #1B2A38 */}
      <footer className="bg-[#1B2A38] text-white">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
          <div className="flex flex-col justify-between gap-8 border-b border-white/10 pb-8 md:flex-row md:items-center">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-xl bg-white p-1.5 shadow-sm">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src="/logo.png"
                  alt={FINANCE_APP_NAME}
                  className="h-full w-full object-contain"
                />
              </span>
              <div>
                <span className="block text-base font-bold tracking-tight text-white">
                  {FINANCE_APP_NAME}
                </span>
                <span className="block text-xs text-white/60">
                  Gestão Financeira
                </span>
              </div>
            </div>

            <nav className="flex flex-wrap items-center gap-6 text-sm text-white/75">
              {NAV_LINKS.map((item) => (
                <a
                  key={item.href}
                  href={item.href}
                  className="transition-colors hover:text-white"
                >
                  {item.label}
                </a>
              ))}
              <Link
                href="/login"
                className="font-semibold text-white underline-offset-4 hover:underline"
              >
                Acessar plataforma
              </Link>
            </nav>
          </div>

          <div className="mt-6 flex flex-col items-center justify-between gap-2 text-xs text-white/50 sm:flex-row">
            <p>© {new Date().getFullYear()} {FINANCE_APP_NAME}. Todos os direitos reservados.</p>
            <p>Finance OS — Gestão Financeira</p>
          </div>
        </div>
      </footer>
    </div>
  );
}

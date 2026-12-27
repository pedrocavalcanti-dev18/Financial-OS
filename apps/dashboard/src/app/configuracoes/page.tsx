"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Camera,
  Database,
  Moon,
  Palette,
  RefreshCw,
  Save,
  Server,
  ShieldCheck,
  Sun,
  Trash2,
  User as UserIcon,
  Users,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useTheme } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import {
  deleteMyAvatar,
  getMyAvatarUrl,
  getSystemStatus,
  updateMyProfile,
  uploadMyAvatar,
  type FinanceHealth,
} from "@/lib/finance-api";
import { cn } from "@/lib/cn";

type SettingsTab = "conta" | "usuarios" | "preferencias" | "sistema";

function ConfiguracoesContent() {
  const searchParams = useSearchParams();
  const { user, setUserData, avatarVersion, bumpAvatarVersion } = useAuth();
  const { theme, setTheme, saving: themeSaving } = useTheme();
  const isAdmin = user?.role === "admin";

  const initialTabParam = searchParams.get("tab") as SettingsTab | null;
  const [activeTab, setActiveTab] = useState<SettingsTab>(
    initialTabParam &&
      ["conta", "usuarios", "preferencias", "sistema"].includes(initialTabParam)
      ? initialTabParam
      : "conta"
  );

  // Estado de Minha Conta
  const [displayName, setDisplayName] = useState(user?.name ?? "");
  const [savingName, setSavingName] = useState(false);
  const [profileNotice, setProfileNotice] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  // Estado de Foto de Perfil
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const [removingAvatar, setRemovingAvatar] = useState(false);

  // Estado de Saúde do Sistema
  const [health, setHealth] = useState<FinanceHealth | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [loadingHealth, setLoadingHealth] = useState(true);

  useEffect(() => {
    if (user?.name) setDisplayName(user.name);
  }, [user?.name]);

  useEffect(() => {
    const t = searchParams.get("tab") as SettingsTab | null;
    if (t && ["conta", "usuarios", "preferencias", "sistema"].includes(t)) {
      if ((t === "usuarios" || t === "sistema") && !isAdmin) {
        setActiveTab("conta");
      } else {
        setActiveTab(t);
      }
    }
  }, [searchParams, isAdmin]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const loadHealth = useCallback(() => {
    if (!isAdmin) {
      setLoadingHealth(false);
      return;
    }
    setLoadingHealth(true);
    setHealthError(null);
    getSystemStatus()
      .then(setHealth)
      .catch((err: unknown) =>
        setHealthError(
          err instanceof Error ? err.message : "Erro ao consultar serviços"
        )
      )
      .finally(() => setLoadingHealth(false));
  }, [isAdmin]);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  const handleSaveName = async (event: React.FormEvent) => {
    event.preventDefault();
    setProfileError(null);
    setProfileNotice(null);
    const cleaned = displayName.trim();
    if (cleaned.length < 2) {
      setProfileError("O nome de exibição deve ter pelo menos 2 caracteres.");
      return;
    }
    setSavingName(true);
    try {
      const updated = await updateMyProfile({ name: cleaned });
      setUserData(updated);
      setProfileNotice("Nome de exibição atualizado com sucesso.");
    } catch (err) {
      setProfileError(
        err instanceof Error ? err.message : "Erro ao salvar nome de exibição."
      );
    } finally {
      setSavingName(false);
    }
  };

  const handlePickAvatar = (event: React.ChangeEvent<HTMLInputElement>) => {
    setProfileError(null);
    setProfileNotice(null);
    const file = event.target.files?.[0] ?? null;
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setProfileError("Selecione uma imagem PNG, JPG ou WEBP.");
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setProfileError("A imagem deve ter no máximo 2 MB.");
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const handleUploadAvatar = async () => {
    if (!selectedFile) return;
    setUploadingAvatar(true);
    setProfileError(null);
    setProfileNotice(null);
    try {
      const updated = await uploadMyAvatar(selectedFile);
      setUserData(updated);
      bumpAvatarVersion();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      setProfileNotice("Foto de perfil atualizada com sucesso.");
    } catch (err) {
      setProfileError(
        err instanceof Error ? err.message : "Falha ao enviar foto de perfil."
      );
    } finally {
      setUploadingAvatar(false);
    }
  };

  const handleRemoveAvatar = async () => {
    setRemovingAvatar(true);
    setProfileError(null);
    setProfileNotice(null);
    try {
      const updated = await deleteMyAvatar();
      setUserData(updated);
      bumpAvatarVersion();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      setSelectedFile(null);
      setProfileNotice("Foto de perfil removida.");
    } catch (err) {
      setProfileError(
        err instanceof Error ? err.message : "Falha ao remover foto de perfil."
      );
    } finally {
      setRemovingAvatar(false);
    }
  };

  const tabs: Array<{
    id: SettingsTab;
    label: string;
    icon: React.ElementType;
    adminOnly?: boolean;
  }> = [
    { id: "conta", label: "Minha Conta", icon: UserIcon },
    { id: "usuarios", label: "Usuários", icon: Users, adminOnly: true },
    { id: "preferencias", label: "Preferências", icon: Palette },
    { id: "sistema", label: "Sistema", icon: Server, adminOnly: true },
  ];

  const visibleTabs = tabs.filter((t) => !t.adminOnly || isAdmin);
  const currentAvatarSrc =
    previewUrl ?? (user?.has_avatar ? getMyAvatarUrl(avatarVersion) : null);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[#1B2A38]">
            Configurações
          </h1>
          <p className="mt-1 text-sm text-[#718096]">
            Gerencie sua conta, aparência, usuários autorizados e status da operação financeira.
          </p>
        </div>
      </div>

      {/* Navegação interna por abas */}
      <div className="flex flex-wrap gap-2 border-b border-[#E1E7EC] pb-3">
        {visibleTabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "inline-flex items-center gap-2 rounded-xl border px-4 py-2 text-xs font-semibold transition-all",
                active
                  ? "border-[#1B2A38] bg-[#1B2A38] text-white shadow-sm"
                  : "border-[#E1E7EC] bg-white text-[#718096] hover:bg-[#EAF0F3] hover:text-[#1B2A38]"
              )}
            >
              <Icon className="h-4 w-4" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* ABA: MINHA CONTA */}
      {activeTab === "conta" && (
        <div className="grid gap-6 lg:grid-cols-12">
          <Card className="lg:col-span-5">
            <h2 className="text-sm font-bold uppercase tracking-wider text-[#718096]">
              Foto de perfil
            </h2>
            <p className="mt-1 text-xs text-[#718096]">
              Formatos aceitos: PNG, JPG ou WEBP (máximo 2 MB).
            </p>

            <div className="mt-5 flex flex-col items-center gap-4">
              <div className="flex h-28 w-28 items-center justify-center overflow-hidden rounded-full border-2 border-[#E1E7EC] bg-[#EAF0F3] text-[#1B2A38] shadow-sm">
                {currentAvatarSrc ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={currentAvatarSrc}
                    alt={user?.name ?? "Foto de perfil"}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <UserIcon className="h-12 w-12 text-[#718096]" />
                )}
              </div>

              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={handlePickAvatar}
                className="hidden"
              />

              <div className="flex flex-wrap justify-center gap-2">
                <Button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Camera className="mr-2 h-4 w-4" />
                  {user?.has_avatar ? "Substituir foto" : "Selecionar foto"}
                </Button>

                {selectedFile && (
                  <Button
                    type="button"
                    variant="emerald"
                    disabled={uploadingAvatar}
                    onClick={() => void handleUploadAvatar()}
                  >
                    <Save className="mr-2 h-4 w-4" />
                    {uploadingAvatar ? "Salvando..." : "Salvar foto"}
                  </Button>
                )}

                {user?.has_avatar && !selectedFile && (
                  <Button
                    type="button"
                    variant="ghost"
                    disabled={removingAvatar}
                    onClick={() => void handleRemoveAvatar()}
                    className="text-[#E05265] hover:bg-[#FDECEE] hover:text-[#E05265]"
                  >
                    <Trash2 className="mr-1.5 h-4 w-4" />
                    {removingAvatar ? "Removendo..." : "Remover"}
                  </Button>
                )}
              </div>

              {selectedFile && (
                <p className="text-xs text-[#718096]">
                  Pré-visualização pronta: <strong>{selectedFile.name}</strong>.
                  Clique em <strong>Salvar foto</strong> para aplicar.
                </p>
              )}
            </div>
          </Card>

          <Card className="lg:col-span-7">
            <h2 className="text-sm font-bold uppercase tracking-wider text-[#718096]">
              Dados de identificação
            </h2>
            <p className="mt-1 text-xs text-[#718096]">
              Personalize como seu nome aparece no cabeçalho do Finance OS.
            </p>

            <div className="mt-4 space-y-3">
              {profileError && <FormAlert variant="error">{profileError}</FormAlert>}
              {profileNotice && (
                <FormAlert variant="success">{profileNotice}</FormAlert>
              )}
            </div>

            <form onSubmit={handleSaveName} className="mt-4 space-y-4">
              <Field label="Nome de exibição" htmlFor="display-name">
                <input
                  id="display-name"
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Seu nome"
                  maxLength={160}
                  className={inputClass}
                />
              </Field>

              <Field
                label="E-mail de acesso (somente leitura)"
                htmlFor="account-email"
              >
                <input
                  id="account-email"
                  type="email"
                  value={user?.email ?? ""}
                  disabled
                  className={inputClass}
                />
              </Field>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <Button
                  type="submit"
                  variant="emerald"
                  disabled={savingName}
                >
                  <Save className="mr-2 h-4 w-4" />
                  {savingName ? "Salvando..." : "Salvar alterações"}
                </Button>

                <Link
                  href="/settings/account"
                  className="text-xs font-semibold text-[#263B4D] hover:underline"
                >
                  Alterar senha e segurança da conta →
                </Link>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* ABA: USUÁRIOS (Somente ADMIN) */}
      {activeTab === "usuarios" && isAdmin && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
                <Users className="h-5 w-5" />
              </span>
              <div>
                <h2 className="text-base font-bold text-[#1B2A38]">
                  Gerenciamento de usuários
                </h2>
                <p className="text-xs text-[#718096]">
                  Área restrita a administradores para gerenciar contas, perfis (ADMIN, OPERATOR, VIEWER) e sessões.
                </p>
              </div>
            </div>
            <Link
              href="/admin/users"
              className="inline-flex items-center gap-2 rounded-xl bg-[#1B2A38] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#263B4D]"
            >
              <Users className="h-4 w-4" />
              Abrir painel de usuários
            </Link>
          </div>
        </Card>
      )}

      {/* ABA: PREFERÊNCIAS (Tema Claro / Escuro simplificado — Ordem 012) */}
      {activeTab === "preferencias" && (
        <Card>
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#718096]">
            Aparência do sistema
          </h2>

          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <button
              type="button"
              disabled={themeSaving}
              onClick={() => void setTheme("light")}
              className={cn(
                "flex items-center gap-3.5 rounded-2xl border px-4 py-3.5 text-left transition-all",
                theme === "light"
                  ? "border-[#1B2A38] bg-[#EAF0F3] ring-2 ring-[#1B2A38]/20"
                  : "border-[#E1E7EC] bg-white hover:bg-[#F5F7F9]"
              )}
            >
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-[#1B2A38] shadow-sm">
                <Sun className="h-5 w-5 text-[#E8AD42]" />
              </span>
              <span className="text-sm font-bold text-[#1B2A38]">Tema claro</span>
            </button>

            <button
              type="button"
              disabled={themeSaving}
              onClick={() => void setTheme("dark")}
              className={cn(
                "flex items-center gap-3.5 rounded-2xl border px-4 py-3.5 text-left transition-all",
                theme === "dark"
                  ? "border-[#1B2A38] bg-[#EAF0F3] ring-2 ring-[#526778]"
                  : "border-[#E1E7EC] bg-white hover:bg-[#F5F7F9]"
              )}
            >
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#101820] text-white shadow-sm">
                <Moon className="h-5 w-5" />
              </span>
              <span className="text-sm font-bold text-[#1B2A38]">Tema escuro</span>
            </button>
          </div>
        </Card>
      )}

      {/* ABA: SISTEMA (Somente ADMIN — Ordem 014) */}
      {activeTab === "sistema" && isAdmin && (
        <div className="space-y-5">
          <Card>
            <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span
                  className={cn(
                    "h-2.5 w-2.5 rounded-full",
                    loadingHealth
                      ? "bg-[#94A3B8]"
                      : health?.status === "ok"
                        ? "bg-[#16A36A]"
                        : "bg-[#E8AD42]"
                  )}
                />
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#718096]">
                  Status da operação financeira
                </h2>
              </div>
              <div className="flex items-center gap-2">
                {health && (
                  <span className="rounded-full border border-[#E1E7EC] bg-[#EAF0F3] px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-[#1B2A38]">
                    {health.service} v{health.version}
                  </span>
                )}
                <Button size="sm" onClick={loadHealth} disabled={loadingHealth}>
                  <RefreshCw
                    className={cn("mr-1.5 h-3.5 w-3.5", loadingHealth && "animate-spin")}
                  />
                  Atualizar
                </Button>
              </div>
            </div>
            {healthError ? (
              <p className="text-sm font-medium text-[#E05265]">{healthError}</p>
            ) : !health ? (
              <p className="text-sm text-[#718096]">Consultando serviços...</p>
            ) : (
              <div className="space-y-3">
                {[
                  {
                    label: "API financeira",
                    value: health.services.api,
                    icon: Server,
                  },
                  {
                    label: `Banco de dados (${health.database_schema})`,
                    value:
                      health.services.database === "ok" && health.schema_ready
                        ? "ok"
                        : "down",
                    icon: Database,
                  },
                ].map((svc) => {
                  const Icon = svc.icon;
                  const online = svc.value === "ok";
                  return (
                    <div
                      key={svc.label}
                      className="flex items-center justify-between rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-4 py-3"
                    >
                      <span className="flex items-center gap-3 text-sm font-medium text-[#1B2A38]">
                        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-white text-[#263B4D] shadow-sm">
                          <Icon className="h-4 w-4" />
                        </span>
                        {svc.label}
                      </span>
                      <span
                        className={cn(
                          "rounded-full px-3 py-1 text-[11px] font-semibold uppercase tracking-wider",
                          online
                            ? "bg-[#E8F7F0] text-[#16A36A]"
                            : "bg-[#FDECEE] text-[#E05265]"
                        )}
                      >
                        {online ? "Online" : "Offline"}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>

          <Card>
            <div className="mb-2 flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#EAF0F3] text-[#1B2A38]">
                <ShieldCheck className="h-4 w-4" />
              </span>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[#718096]">
                Segurança e isolamento
              </h2>
            </div>
            <p className="text-sm text-[#718096]">
              Autenticação protegida com Argon2id, sessões revogáveis, isolamento
              individual de dados financeiros por conta e auditoria de acessos.
            </p>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function ConfiguracoesPage() {
  return (
    <Suspense
      fallback={
        <div className="p-6 text-sm text-[#718096]">Carregando configurações...</div>
      }
    >
      <ConfiguracoesContent />
    </Suspense>
  );
}

/**
 * Política de segurança em três níveis (Ordem 003):
 * VERDE  — permitido pelas permissões do agente/usuário.
 * AMARELO — permitido com regras adicionais.
 * VERMELHO — exige autorização explícita do proprietário (approval).
 */

export type SecurityLevel = "GREEN" | "YELLOW" | "RED";

export type ActorType = "owner" | "agent" | "system";

export interface ActionEvaluation {
  action: string;
  level: SecurityLevel;
  allowed: boolean;
  requiresOwnerApproval: boolean;
  reason: string;
}

const RULES: Array<{ pattern: RegExp; level: SecurityLevel; reason: string }> = [
  // VERMELHO
  {
    pattern: /^(agent\.)?permissions\.|^agent\.permissions\.update$/i,
    level: "RED",
    reason: "Alteração de permissões exige autorização do proprietário",
  },
  {
    pattern: /^secret(s)?\.|^credential\.|^auth\.keys?\./i,
    level: "RED",
    reason: "Acesso a segredos exige autorização do proprietário",
  },
  {
    pattern: /^(payment|purchase|billing)\./i,
    level: "RED",
    reason: "Compras/pagamentos exigem autorização do proprietário",
  },
  {
    pattern: /^external\.|^contract\.|^commitment\./i,
    level: "RED",
    reason: "Compromissos externos exigem autorização do proprietário",
  },
  {
    pattern: /^(shell\.(command|exec)|command\.(exec|dangerous))$/i,
    level: "RED",
    reason: "Comandos perigosos exigem autorização do proprietário",
  },
  {
    pattern: /^(file|data|memory|agent|task)\.(delete|destroy|drop)$/i,
    level: "RED",
    reason: "Exclusão de informações importantes exige autorização do proprietário",
  },
  {
    pattern: /^system\.(config|admin|dangerous)/i,
    level: "RED",
    reason: "Operação administrativa sensível exige autorização do proprietário",
  },
  // AMARELO
  {
    pattern: /^agent\.(create|update|pause|activate|disable|instructions\.update)$/i,
    level: "YELLOW",
    reason: "Ação administrativa de agente (regras adicionais; somente proprietário/admin na API)",
  },
  {
    pattern: /^memory\.store\.(project|shared)$/i,
    level: "YELLOW",
    reason: "Compartilhamento de memória além do escopo individual/departamental",
  },
  {
    pattern: /^model_route\./i,
    level: "YELLOW",
    reason: "Alteração de roteamento de modelos (regras adicionais)",
  },
  {
    pattern: /^task\.cancel$/i,
    level: "YELLOW",
    reason: "Cancelamento de tarefa em execução",
  },
];

export function classifyAction(action: string): {
  level: SecurityLevel;
  reason: string;
} {
  const normalized = action.trim();
  for (const rule of RULES) {
    if (rule.pattern.test(normalized)) {
      return { level: rule.level, reason: rule.reason };
    }
  }
  return {
    level: "GREEN",
    reason: "Ação permitida pelas permissões padrão",
  };
}

const PERMISSION_RE = /permission|privilege|elevat|role|secret/i;

export function evaluateAction(context: {
  actorType: ActorType;
  action: string;
  actorId?: string;
  targetAgentId?: string;
}): ActionEvaluation {
  const { level, reason } = classifyAction(context.action);
  const action = context.action.trim();

  // Nenhum agente pode alterar suas próprias permissões/elevar privilégios
  if (
    context.actorType === "agent" &&
    PERMISSION_RE.test(action) &&
    (!context.targetAgentId || context.targetAgentId === context.actorId)
  ) {
    return {
      action,
      level: "RED",
      allowed: false,
      requiresOwnerApproval: true,
      reason:
        "Agente não pode alterar as próprias permissões nem elevar privilégios",
    };
  }

  if (context.actorType === "owner") {
    return {
      action,
      level,
      allowed: true,
      requiresOwnerApproval: false,
      reason,
    };
  }

  if (context.actorType === "agent") {
    if (level === "RED") {
      return {
        action,
        level,
        allowed: false,
        requiresOwnerApproval: true,
        reason: `${reason}; requer aprovação do proprietário`,
      };
    }
    if (level === "YELLOW") {
      return {
        action,
        level,
        allowed: true,
        requiresOwnerApproval: false,
        reason: `${reason} (regra adicional aplicada)`,
      };
    }
    return {
      action,
      level,
      allowed: true,
      requiresOwnerApproval: false,
      reason,
    };
  }

  // system
  return {
    action,
    level,
    allowed: level !== "RED",
    requiresOwnerApproval: level === "RED",
    reason,
  };
}

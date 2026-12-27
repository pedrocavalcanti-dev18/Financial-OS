/**
 * Serviço de autenticação: cadastro/bootstrap, login e verificação de JWT.
 */

import { randomUUID } from "node:crypto";
import { ok, err, type Result } from "@ai-company-os/shared";
import type { PublicUser, User, UserRepository } from "../auth/types.js";
import { hashPassword, verifyPassword } from "../security/password.js";
import {
  USER_ROLES,
  signJwt,
  verifyJwt,
  type JwtPayload,
  type UserRole,
} from "../security/jwt.js";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export interface AuthServiceOptions {
  now?: () => Date;
  newId?: () => string;
}

export interface AuthResult {
  token: string;
  expiresAt: string;
  user: PublicUser;
}

export interface CreateUserInput {
  email: string;
  password: string;
  name?: string;
  role: UserRole;
}

function toPublicUser(user: User): PublicUser {
  const { passwordHash: _passwordHash, ...publicUser } = user;
  return publicUser;
}

export class AuthService {
  private readonly now: () => Date;
  private readonly newId: () => string;

  constructor(
    private readonly users: UserRepository,
    private readonly jwtSecret: string,
    private readonly jwtExpiresIn: string,
    options: AuthServiceOptions = {}
  ) {
    this.now = options.now ?? (() => new Date());
    this.newId =
      options.newId ??
      (() => `user_${randomUUID().replace(/-/g, "").slice(0, 12)}`);
  }

  private nowIso(): string {
    return this.now().toISOString();
  }

  private normalizeEmail(email: string): string {
    return email.trim().toLowerCase();
  }

  async countUsers(): Promise<number> {
    return this.users.count();
  }

  async createUser(
    input: CreateUserInput
  ): Promise<Result<PublicUser, Error>> {
    const email = this.normalizeEmail(input.email ?? "");
    if (!EMAIL_RE.test(email)) {
      return err(new Error("E-mail inválido"));
    }
    if (!input.password || input.password.length < 8) {
      return err(new Error("Senha deve ter pelo menos 8 caracteres"));
    }
    if (!USER_ROLES.includes(input.role)) {
      return err(new Error(`Role inválida: use ${USER_ROLES.join(", ")}`));
    }
    const existing = await this.users.findByEmail(email);
    if (existing) {
      return err(new Error("Já existe um usuário com este e-mail"));
    }

    const user: User = {
      id: this.newId(),
      email,
      name: input.name?.trim() || email.split("@")[0],
      role: input.role,
      passwordHash: await hashPassword(input.password),
      createdAt: this.nowIso(),
    };
    const created = await this.users.create(user);
    return ok(toPublicUser(created));
  }

  /**
   * Registro público permitido apenas enquanto não existir nenhum usuário.
   * O primeiro usuário criado é admin.
   */
  async registerFirstAdmin(input: {
    email: string;
    password: string;
    name?: string;
  }): Promise<Result<PublicUser, Error>> {
    if ((await this.users.count()) > 0) {
      return err(
        new Error(
          "Registro público desabilitado: já existe usuário. Crie novos usuários via /auth/users como admin."
        )
      );
    }
    const created = await this.createUser({ ...input, role: "admin" });
    if (!created.ok) return created;
    return created;
  }

  async login(
    emailInput: string,
    password: string
  ): Promise<Result<AuthResult, Error>> {
    const email = this.normalizeEmail(emailInput ?? "");
    const user = await this.users.findByEmail(email);
    if (!user) {
      return err(new Error("Credenciais inválidas"));
    }
    const valid = await verifyPassword(password, user.passwordHash);
    if (!valid) {
      return err(new Error("Credenciais inválidas"));
    }
    const signed = signJwt(
      { sub: user.id, email: user.email, role: user.role },
      this.jwtSecret,
      this.jwtExpiresIn
    );
    return ok({
      token: signed.token,
      expiresAt: signed.expiresAt,
      user: toPublicUser(user),
    });
  }

  verifyRequestToken(token: string): JwtPayload | null {
    return verifyJwt(token, this.jwtSecret);
  }

  async getUserFromToken(token: string): Promise<PublicUser | undefined> {
    const payload = this.verifyRequestToken(token);
    if (!payload) return undefined;
    const user = await this.users.findById(payload.sub);
    return user ? toPublicUser(user) : undefined;
  }
}

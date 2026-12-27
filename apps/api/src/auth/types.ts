/**
 * Tipos de usuário e porta de persistência de usuários.
 */

import type { UserRole } from "../security/jwt.js";

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  passwordHash: string;
  createdAt: string;
}

export type PublicUser = Omit<User, "passwordHash">;

export interface UserRepository {
  count(): Promise<number>;
  findByEmail(email: string): Promise<User | undefined>;
  findById(id: string): Promise<User | undefined>;
  create(user: User): Promise<User>;
}

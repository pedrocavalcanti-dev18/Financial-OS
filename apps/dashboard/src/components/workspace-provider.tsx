"use client";

import * as React from "react";
import { useAuth } from "@/components/auth-provider";
import {
  FINANCE_WORKSPACE_EVENT,
  listWorkspaces,
  setActiveWorkspaceHeader,
  switchWorkspaceApi,
  type WorkspaceItem,
} from "@/lib/finance-api";

interface WorkspaceContextValue {
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  loading: boolean;
  switchWorkspace: (workspaceId: string) => Promise<void>;
  refreshWorkspaces: () => Promise<void>;
}

const WorkspaceContext = React.createContext<WorkspaceContextValue>({
  workspaces: [],
  activeWorkspace: null,
  loading: false,
  switchWorkspace: async () => {},
  refreshWorkspaces: async () => {},
});

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [workspaces, setWorkspaces] = React.useState<WorkspaceItem[]>([]);
  const [activeWorkspace, setActiveWorkspace] =
    React.useState<WorkspaceItem | null>(null);
  const [loading, setLoading] = React.useState(false);

  const refreshWorkspaces = React.useCallback(async () => {
    if (!user) {
      setWorkspaces([]);
      setActiveWorkspace(null);
      setActiveWorkspaceHeader(null);
      return;
    }
    setLoading(true);
    try {
      const items = await listWorkspaces();
      setWorkspaces(items);
      const current =
        items.find((item) => item.is_active_workspace) ?? items[0] ?? null;
      setActiveWorkspace(current);
      setActiveWorkspaceHeader(current?.id ?? null);
    } catch {
      // mantém estado atual em caso de falha transitória
    } finally {
      setLoading(false);
    }
  }, [user]);

  React.useEffect(() => {
    void refreshWorkspaces();
  }, [refreshWorkspaces]);

  const switchWorkspace = React.useCallback(
    async (workspaceId: string) => {
      const selected = await switchWorkspaceApi(workspaceId);
      setActiveWorkspace(selected);
      setActiveWorkspaceHeader(selected.id);
      setWorkspaces((prev) =>
        prev.map((item) => ({
          ...item,
          is_active_workspace: item.id === selected.id,
        }))
      );
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent(FINANCE_WORKSPACE_EVENT, { detail: selected })
        );
        window.location.reload();
      }
    },
    []
  );

  return (
    <WorkspaceContext.Provider
      value={{
        workspaces,
        activeWorkspace,
        loading,
        switchWorkspace,
        refreshWorkspaces,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace(): WorkspaceContextValue {
  return React.useContext(WorkspaceContext);
}

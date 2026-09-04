export type Pane =
  | "home"
  | "matters"
  | "libraries"
  | "workflows"
  | "review-tables"
  | "recent-matters"
  | "assistant-history"
  | "new-matter"
  | "agents"
  | "vaults"
  | "command-center"
  | "skills"
  | "more"
  | "history"
  | "matter"
  | "admin-providers"
  | "admin-storage"
  | "admin-knowledge"
  | "admin-users"
  | "profile"
  | "privacy"
  | "settings";

export const PANE_TITLE: Record<Pane, string> = {
  home: "Legal Assistant",
  matters: "Matters",
  libraries: "Libraries",
  workflows: "Workflows",
  "review-tables": "Review Tables",
  "recent-matters": "Recent Matters",
  "assistant-history": "Assistant History",
  "new-matter": "New Matter",
  agents: "Agents",
  vaults: "Libraries",
  "command-center": "Command Center",
  skills: "Skills",
  more: "More",
  history: "History",
  matter: "Matter",
  "admin-providers": "Model Providers",
  "admin-storage": "Storage",
  "admin-knowledge": "Knowledge",
  "admin-users": "Users/Groups",
  profile: "Profile",
  privacy: "Privacy",
  settings: "Settings",
};

export type OpenMatter = (id: string, title?: string) => void;

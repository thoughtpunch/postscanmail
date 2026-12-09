import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Typed client for the PostScan Mail Virtual Mailbox API (account-docs v2).
 * Spec: https://github.com/PostScanMail/api-docs
 */

const DOTENV_ALLOWED_KEYS = new Set([
  "PSM_API_KEY",
  "POSTSCANMAIL_API_KEY",
  "PSM_DATA_DIR",
  "MAIL_STORAGE_PATH",
  "MAIL_STORAGE_ENGINE",
  "MAIL_STORAGE_ENDPOINT",
  "MAIL_STORAGE_USER",
  "MAIL_STORAGE_PASSWORD",
  "MAIL_STORAGE_REGION",
  "PSM_OCR_ENGINE",
  "PSM_LLM_MODEL",
  "PSM_LLM_API_KEY",
]);

/**
 * Load allowlisted keys from trusted .env files into process.env without overriding
 * existing values or accepting URL/proxy/CA overrides.
 */
export function loadDotenv(): void {
  const candidates: string[] = [];
  if (process.env.PSM_ENV_FILE) candidates.push(path.resolve(process.env.PSM_ENV_FILE));
  candidates.push(
    path.join(os.homedir(), ".config", "postscanmail", ".env"),
    path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", ".env"),
    path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", ".env"),
  );
  for (const file of candidates) {
    if (!fs.existsSync(file)) continue;
    for (const raw of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
      const line = raw.trim();
      if (!line || line.startsWith("#")) continue;
      const m = /^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/.exec(line);
      if (!m || !DOTENV_ALLOWED_KEYS.has(m[1])) continue;
      let v = m[2].trim();
      if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
      if (process.env[m[1]] === undefined) process.env[m[1]] = v;
    }
  }
}

export function redactUrl(raw: string | null | undefined): string | null | undefined {
  if (!raw) return raw;
  try {
    const u = new URL(raw);
    u.search = "";
    u.hash = "";
    return u.toString();
  } catch {
    return raw;
  }
}

export function redactItemUrls<T extends { cover_image?: string | null; pdf_content?: string | null }>(item: T): T {
  return {
    ...item,
    cover_image: redactUrl(item.cover_image),
    pdf_content: redactUrl(item.pdf_content),
  };
}

export const DEFAULT_BASE_URL = "https://api.postscanmail.com/api/account-docs/v2";

export type SortOrder = "asc" | "desc";
export type AutomationName = "auto_scan" | "auto_shred" | "auto_discard" | "auto_ai_summary";

export interface MailItem {
  mail_id: string;
  sender_name: string;
  /** Documented as a string; the live API returns an integer. */
  address_id: string | number;
  cover_image?: string | null;
  pdf_content?: string | null;
  ai_summary: string[];
  ai_summary_version: string | null;
  pdf_metadata?: {
    received_at?: string;
    current_status?: string;
    assigned_user?: string;
    current_folder_name?: string;
    uploaded_from_address?: { city?: string; state?: string; postal_code?: string };
  };
}

export interface SystemRule {
  user_full_name: string;
  auto_scan: boolean;
  auto_shred: boolean;
  auto_discard: boolean;
  auto_ai_summary: boolean;
  last_changed_at: string;
}

export interface Page<T> {
  data: T[];
  current_page: number;
  per_page: number;
  total: number;
  /** Present on the live API (Laravel paginator); absent in the docs. */
  last_page?: number;
  next_page_url?: string | null;
}

export interface ActionResult {
  status: number;
  message: string;
}

export interface ListOptions {
  page?: number;
  sort_order?: SortOrder;
}

export class PostScanMailError extends Error {
  constructor(
    public readonly httpStatus: number,
    public readonly code: number | undefined,
    message: string,
    public readonly body: unknown,
  ) {
    super(message);
    this.name = "PostScanMailError";
  }
}

export interface ClientOptions {
  apiKey?: string;
  baseUrl?: string;
  fetch?: typeof fetch;
}

const ADDRESS_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

export class PostScanMailClient {
  private readonly apiKey: string;
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(opts: ClientOptions = {}) {
    const apiKey = opts.apiKey ?? process.env.PSM_API_KEY ?? process.env.POSTSCANMAIL_API_KEY;
    if (!apiKey) {
      throw new Error("Missing API key: set PSM_API_KEY (or POSTSCANMAIL_API_KEY) or pass { apiKey }.");
    }
    const rawBase = (opts.baseUrl ?? process.env.PSM_BASE_URL ?? DEFAULT_BASE_URL).replace(/\/+$/, "");
    let parsedBase: URL;
    try {
      parsedBase = new URL(rawBase);
    } catch {
      throw new Error("baseUrl must be a valid https URL without embedded credentials");
    }
    if (parsedBase.protocol !== "https:" || parsedBase.username || parsedBase.password) {
      throw new Error("baseUrl must be a valid https URL without embedded credentials");
    }
    this.apiKey = apiKey;
    this.baseUrl = rawBase;
    this.fetchImpl = opts.fetch ?? fetch;
  }

  private async request<T>(method: string, reqPath: string, init: { query?: Record<string, string | number | undefined>; body?: unknown } = {}): Promise<T> {
    const url = new URL(`${this.baseUrl}${reqPath}`);
    for (const [k, v] of Object.entries(init.query ?? {})) {
      if (v !== undefined) url.searchParams.set(k, String(v));
    }
    let res!: Response;
    for (let attempt = 0; attempt < 4; attempt++) {
      res = await this.fetchImpl(url, {
        method,
        redirect: "error",
        headers: { "x-api-key": this.apiKey, "Content-Type": "application/json", Accept: "application/json" },
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
      });
      if (res.status === 429 && attempt < 3) {
        await new Promise((r) => setTimeout(r, 2 ** attempt * 1000));
        continue;
      }
      break;
    }
    const text = await res.text();
    let parsed: unknown = text;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      /* non-JSON body; keep raw text */
    }
    const obj = parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
    if (!res.ok || obj?.status === 0) {
      // Docs show `{code, message}`; the live API returns `{status: 0, errors: [{code, msg, uuid}]}`.
      const p = obj as { code?: number; message?: string; errors?: { code?: number; msg?: string; message?: string }[] } | null;
      const first = Array.isArray(p?.errors) ? p?.errors[0] : undefined;
      const code = first?.code ?? p?.code;
      const message = first?.msg ?? first?.message ?? p?.message ?? `HTTP ${res.status}`;
      throw new PostScanMailError(res.status, code, message, parsed);
    }
    return parsed as T;
  }

  private static normalisePage<T>(raw: unknown): Page<T> {
    let page = raw as Page<T | string> & { status?: number; data: unknown };
    if (page && !Array.isArray(page.data) && page.data && typeof page.data === "object" && "data" in page.data) {
      page = page.data as Page<T | string>;
    }
    const data = Array.isArray(page?.data) ? page.data : [];
    return { ...page, data: data.filter((d): d is T => typeof d !== "string") };
  }

  // ---- Mail items -------------------------------------------------------

  async listItems(opts: ListOptions = {}): Promise<Page<MailItem>> {
    return PostScanMailClient.normalisePage<MailItem>(await this.request("GET", "/items", { query: { ...opts } }));
  }

  /** Walk every page of items. */
  async *iterateItems(sort_order: SortOrder = "desc"): AsyncGenerator<MailItem> {
    let page = 1;
    for (;;) {
      const res = await this.listItems({ page, sort_order });
      for (const item of res.data) yield item;
      const last = res.last_page ?? Math.ceil(res.total / res.per_page);
      if (res.data.length === 0 || page >= last) return;
      page++;
    }
  }

  // ---- Automation rules -------------------------------------------------

  async listSystemRules(opts: ListOptions = {}): Promise<Page<SystemRule>> {
    return PostScanMailClient.normalisePage<SystemRule>(await this.request("GET", "/user-defined-rules/system-user-defined-rules", { query: { ...opts } }));
  }

  /** Enable/disable a system automation rule for all users on the account. */
  setSystemRule(automation_name: AutomationName, is_active: boolean): Promise<ActionResult> {
    return this.request("PUT", "/user-defined-rules/update-system-user-defined-rule", {
      body: { automation_name, is_active: is_active ? 1 : 0 },
    });
  }

  // ---- Item actions (address-scoped) -------------------------------------

  private action(addressId: string, action: string, body: unknown): Promise<ActionResult> {
    if (!ADDRESS_ID_RE.test(addressId)) {
      throw new Error("Invalid address_id");
    }
    return this.request("POST", `/addresses/${encodeURIComponent(addressId)}/items/actions/${action}`, { body });
  }

  openItems(addressId: string, mailIds: string[]) {
    return this.action(addressId, "open", { mail_ids: mailIds });
  }
  cancelOpenItems(addressId: string, mailIds: string[]) {
    return this.action(addressId, "open/cancel", { mail_ids: mailIds });
  }

  discardItem(addressId: string, mailId: string, deleteDigitalCopy = false) {
    return this.action(addressId, "discard", { mail_id: mailId, delete_digital_copy: deleteDigitalCopy });
  }
  cancelDiscardItems(addressId: string, mailIds: string[]) {
    return this.action(addressId, "discard/cancel", { mail_ids: mailIds });
  }

  shredItem(addressId: string, mailId: string, deleteDigitalCopy = false) {
    return this.action(addressId, "shred", { mail_id: mailId, delete_digital_copy: deleteDigitalCopy });
  }
  cancelShredItems(addressId: string, mailIds: string[]) {
    return this.action(addressId, "shred/cancel", { mail_ids: mailIds });
  }

  rescanItem(addressId: string, mailId: string, rescanType: number, comment?: string) {
    return this.action(addressId, "rescan", { mail_id: mailId, rescan_type: rescanType, comment });
  }
  cancelRescanItem(addressId: string, mailId: string) {
    return this.action(addressId, "rescan/cancel", { mail_id: mailId });
  }
}

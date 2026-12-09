#!/usr/bin/env node
/**
 * MCP server (stdio) exposing the PostScan Mail Virtual Mailbox API as tools.
 * Register with: claude mcp add postscanmail -e PSM_API_KEY=... -- node /path/to/dist/mcp.js
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import { loadDotenv, PostScanMailClient, PostScanMailError, redactItemUrls } from "./client.js";

loadDotenv();

const pkgPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "package.json");
const pkgVersion: string = JSON.parse(fs.readFileSync(pkgPath, "utf8")).version ?? "0.0.0";
const server = new McpServer({ name: "postscanmail", version: pkgVersion });

let _client: PostScanMailClient | undefined;
const client = () => (_client ??= new PostScanMailClient());

const text = (v: unknown) => ({ content: [{ type: "text" as const, text: typeof v === "string" ? v : JSON.stringify(v, null, 2) }] });
const fail = (err: unknown) => {
  const msg =
    err instanceof PostScanMailError
      ? `PostScan Mail API error (HTTP ${err.httpStatus}${err.code ? `, code ${err.code}` : ""}): ${err.message}`
      : err instanceof Error
        ? err.message
        : String(err);
  return { ...text(msg), isError: true };
};
const run = async (fn: () => Promise<unknown>) => {
  try {
    return text(await fn());
  } catch (e) {
    return fail(e);
  }
};

const addressId = z.string().describe("Mailing address ID the items belong to (from list_items → address_id)");
const mailIds = z.array(z.string()).min(1).describe("Mail item IDs");
const mailId = z.string().describe("Mail item ID");
const paging = {
  page: z.number().int().min(1).optional().describe("Page number (20 per page)"),
  sort_order: z.enum(["asc", "desc"]).optional().describe("Sort by received date"),
};

server.registerTool(
  "list_items",
  {
    title: "List mail items",
    description: "List scanned mail items in the PostScan Mail account: sender, status, folder, cover image URL, PDF URL, and AI summary when available. Paginated, 20 per page.",
    inputSchema: paging,
    annotations: { readOnlyHint: true },
  },
  (a) =>
    run(async () => {
      const page = await client().listItems(a);
      return { ...page, data: page.data.map(redactItemUrls) };
    }),
);

server.registerTool(
  "get_item",
  {
    title: "Get mail item",
    description: "Fetch a single mail item by mail_id, including its full AI summary (signed URL query tokens redacted). Walks pages until found.",
    inputSchema: { mail_id: mailId },
    annotations: { readOnlyHint: true },
  },
  ({ mail_id }) =>
    run(async () => {
      for await (const i of client().iterateItems()) if (i.mail_id === mail_id) return redactItemUrls(i);
      throw new Error(`mail_id ${mail_id} not found`);
    }),
);

server.registerTool(
  "list_automation_rules",
  {
    title: "List automation rules",
    description: "List per-user system automation rules (auto_scan, auto_shred, auto_discard, auto_ai_summary).",
    inputSchema: paging,
    annotations: { readOnlyHint: true },
  },
  (a) => run(() => client().listSystemRules(a)),
);

server.registerTool(
  "set_automation_rule",
  {
    title: "Set automation rule",
    description: "Enable or disable a system automation rule for ALL users on the account.",
    inputSchema: {
      automation_name: z.enum(["auto_scan", "auto_shred", "auto_discard", "auto_ai_summary"]),
      is_active: z.boolean(),
    },
    annotations: { destructiveHint: true },
  },
  ({ automation_name, is_active }) =>
    run(async () => {
      if (is_active && (automation_name === "auto_shred" || automation_name === "auto_discard")) {
        throw new Error("Enable account-wide destructive automation interactively in the owner CLI or web portal.");
      }
      return client().setSystemRule(automation_name, is_active);
    }),
);

server.registerTool(
  "open_items",
  { title: "Open and scan items", description: "Request that the mail center open and scan the contents of one or more items.", inputSchema: { address_id: addressId, mail_ids: mailIds } },
  ({ address_id, mail_ids }) => run(() => client().openItems(address_id, mail_ids)),
);
server.registerTool(
  "cancel_open_items",
  { title: "Cancel open request", description: "Cancel a pending open/scan request.", inputSchema: { address_id: addressId, mail_ids: mailIds } },
  ({ address_id, mail_ids }) => run(() => client().cancelOpenItems(address_id, mail_ids)),
);

const deleteDigital = z.boolean().optional().describe("Also delete the digital scan (default false)");
const confirmedByUser = z.boolean().optional().describe("Must be true only after explicit user confirmation naming mail_id");

server.registerTool(
  "discard_item",
  {
    title: "Discard item",
    description: "Request that the physical item be discarded (recycled). Destructive; pass confirmed_by_user=true only after explicit user confirmation.",
    inputSchema: { address_id: addressId, mail_id: mailId, delete_digital_copy: deleteDigital, confirmed_by_user: confirmedByUser },
    annotations: { destructiveHint: true },
  },
  ({ address_id, mail_id, delete_digital_copy, confirmed_by_user }) =>
    run(async () => {
      if (!confirmed_by_user) {
        return {
          executed: false,
          requires_confirmation: true,
          action: "discard",
          mail_id,
          delete_digital_copy: delete_digital_copy ?? false,
          message: `Physical discard NOT executed. Confirm mail_id ${mail_id} with the user, then re-call with confirmed_by_user=true.`,
        };
      }
      return client().discardItem(address_id, mail_id, delete_digital_copy ?? false);
    }),
);
server.registerTool(
  "cancel_discard_items",
  { title: "Cancel discard request", description: "Cancel pending discard requests.", inputSchema: { address_id: addressId, mail_ids: mailIds } },
  ({ address_id, mail_ids }) => run(() => client().cancelDiscardItems(address_id, mail_ids)),
);

server.registerTool(
  "shred_item",
  {
    title: "Shred item",
    description: "Request that the physical item be securely shredded. Destructive; pass confirmed_by_user=true only after explicit user confirmation.",
    inputSchema: { address_id: addressId, mail_id: mailId, delete_digital_copy: deleteDigital, confirmed_by_user: confirmedByUser },
    annotations: { destructiveHint: true },
  },
  ({ address_id, mail_id, delete_digital_copy, confirmed_by_user }) =>
    run(async () => {
      if (!confirmed_by_user) {
        return {
          executed: false,
          requires_confirmation: true,
          action: "shred",
          mail_id,
          delete_digital_copy: delete_digital_copy ?? false,
          message: `Physical shred NOT executed. Confirm mail_id ${mail_id} with the user, then re-call with confirmed_by_user=true.`,
        };
      }
      return client().shredItem(address_id, mail_id, delete_digital_copy ?? false);
    }),
);
server.registerTool(
  "cancel_shred_items",
  { title: "Cancel shred request", description: "Cancel pending shred requests.", inputSchema: { address_id: addressId, mail_ids: mailIds } },
  ({ address_id, mail_ids }) => run(() => client().cancelShredItems(address_id, mail_ids)),
);

server.registerTool(
  "rescan_item",
  {
    title: "Rescan item",
    description: "Request a rescan of an item (e.g. blurry scan). rescan_type is an integer defined by PostScan Mail; the docs example uses 2.",
    inputSchema: { address_id: addressId, mail_id: mailId, rescan_type: z.number().int(), comment: z.string().optional() },
  },
  ({ address_id, mail_id, rescan_type, comment }) => run(() => client().rescanItem(address_id, mail_id, rescan_type, comment)),
);
server.registerTool(
  "cancel_rescan_item",
  { title: "Cancel rescan request", description: "Cancel a pending rescan request.", inputSchema: { address_id: addressId, mail_id: mailId } },
  ({ address_id, mail_id }) => run(() => client().cancelRescanItem(address_id, mail_id)),
);

await server.connect(new StdioServerTransport());

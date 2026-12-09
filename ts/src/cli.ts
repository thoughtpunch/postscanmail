#!/usr/bin/env node
import { Command, InvalidArgumentError } from "commander";
import { loadDotenv, PostScanMailClient, PostScanMailError, redactItemUrls, type AutomationName, type MailItem, type SortOrder } from "./client.js";

loadDotenv();

const program = new Command()
  .name("psm")
  .description("PostScan Mail Virtual Mailbox CLI (reads PSM_API_KEY from the environment)")
  .option("--json", "print raw JSON instead of a table")
  .version("0.1.0");

const client = () => new PostScanMailClient();
const csv = (v: string) => v.split(",").map((s) => s.trim()).filter(Boolean);
const sortOrder = (v: string): SortOrder => {
  if (v !== "asc" && v !== "desc") throw new InvalidArgumentError("must be asc or desc");
  return v;
};
const out = (data: unknown) => console.log(JSON.stringify(data, null, 2));

function summarise(item: MailItem) {
  const m = item.pdf_metadata ?? {};
  return {
    mail_id: item.mail_id,
    address_id: String(item.address_id),
    received: m.received_at ?? "",
    status: m.current_status ?? "",
    folder: m.current_folder_name ?? "",
    sender: item.sender_name,
    ai: item.ai_summary.length ? "yes" : "",
    pdf: item.pdf_content ? "yes" : "",
  };
}

program
  .command("items")
  .description("list mail items")
  .option("-p, --page <n>", "page number", (v) => parseInt(v, 10), 1)
  .option("-s, --sort <order>", "asc|desc", sortOrder, "desc")
  .option("-a, --all", "fetch every page")
  .action(async (o) => {
    const c = client();
    const json = program.opts().json;
    if (o.all) {
      const items: MailItem[] = [];
      for await (const i of c.iterateItems(o.sort)) items.push(redactItemUrls(i));
      json ? out(items) : console.table(items.map(summarise));
      return;
    }
    const res = await c.listItems({ page: o.page, sort_order: o.sort });
    const clean = { ...res, data: res.data.map(redactItemUrls) };
    if (json) return out(clean);
    console.table(clean.data.map(summarise));
    console.error(`page ${clean.current_page}, ${clean.per_page}/page, ${clean.total} total`);
  });

program
  .command("item <mail_id>")
  .description("show one mail item (including its AI summary; signed URL tokens redacted)")
  .action(async (mailId: string) => {
    for await (const i of client().iterateItems()) {
      if (i.mail_id === mailId) {
        const clean = redactItemUrls(i);
        if (program.opts().json) return out(clean);
        const { ai_summary, ...rest } = clean;
        out(rest);
        if (ai_summary.length) console.log("\n" + ai_summary.join("\n"));
        return;
      }
    }
    console.error(`mail_id ${mailId} not found`);
    process.exitCode = 1;
  });

program
  .command("rules")
  .description("list system automation rules (auto scan/shred/discard/ai summary)")
  .option("-p, --page <n>", "page number", (v) => parseInt(v, 10), 1)
  .option("-s, --sort <order>", "asc|desc", sortOrder, "desc")
  .action(async (o) => {
    const res = await client().listSystemRules({ page: o.page, sort_order: o.sort });
    program.opts().json ? out(res) : console.table(res.data);
  });

program
  .command("rule <name> <on|off>")
  .description("enable/disable a system rule for all users: auto_scan|auto_shred|auto_discard|auto_ai_summary")
  .option("--yes", "confirm enabling account-wide destructive rules (auto_shred/auto_discard)")
  .action(async (name: string, state: string, o) => {
    if (!["on", "off", "1", "0", "true", "false"].includes(state)) throw new InvalidArgumentError("state must be on or off");
    const active = ["on", "1", "true"].includes(state);
    if (active && (name === "auto_shred" || name === "auto_discard") && !o.yes) {
      throw new Error(`Refusing to enable account-wide ${name} without --yes confirmation.`);
    }
    out(await client().setSystemRule(name as AutomationName, active));
  });

const multi = (name: string, desc: string, fn: (c: PostScanMailClient, a: string, ids: string[]) => Promise<unknown>) =>
  program
    .command(`${name} <address_id> <mail_ids>`)
    .description(`${desc} (mail_ids comma-separated)`)
    .action(async (a: string, ids: string) => out(await fn(client(), a, csv(ids))));

multi("open", "request open-and-scan", (c, a, ids) => c.openItems(a, ids));
multi("cancel-open", "cancel a pending open request", (c, a, ids) => c.cancelOpenItems(a, ids));
multi("cancel-discard", "cancel a pending discard request", (c, a, ids) => c.cancelDiscardItems(a, ids));
multi("cancel-shred", "cancel a pending shred request", (c, a, ids) => c.cancelShredItems(a, ids));

program
  .command("discard <address_id> <mail_id>")
  .description("request discard of an item (irreversible; requires --yes)")
  .option("--delete-digital-copy", "also delete the scanned copy")
  .option("--yes", "confirm irreversible physical discard")
  .action(async (a: string, id: string, o) => {
    if (!o.yes) throw new Error(`Refusing to discard physical item ${id} without --yes confirmation.`);
    out(await client().discardItem(a, id, !!o.deleteDigitalCopy));
  });

program
  .command("shred <address_id> <mail_id>")
  .description("request shred of an item (irreversible; requires --yes)")
  .option("--delete-digital-copy", "also delete the scanned copy")
  .option("--yes", "confirm irreversible physical shred")
  .action(async (a: string, id: string, o) => {
    if (!o.yes) throw new Error(`Refusing to shred physical item ${id} without --yes confirmation.`);
    out(await client().shredItem(a, id, !!o.deleteDigitalCopy));
  });

program
  .command("rescan <address_id> <mail_id>")
  .description("request a rescan of an item")
  .requiredOption("-t, --type <n>", "rescan_type (integer, per PostScan Mail docs)", (v) => parseInt(v, 10))
  .option("-c, --comment <text>", "note for the mail center")
  .action(async (a: string, id: string, o) => out(await client().rescanItem(a, id, o.type, o.comment)));

program
  .command("cancel-rescan <address_id> <mail_id>")
  .description("cancel a pending rescan request")
  .action(async (a: string, id: string) => out(await client().cancelRescanItem(a, id)));

program.parseAsync().catch((err: unknown) => {
  if (err instanceof PostScanMailError) {
    console.error(`PostScan Mail API error (HTTP ${err.httpStatus}${err.code ? `, code ${err.code}` : ""}): ${err.message}`);
  } else {
    console.error(err instanceof Error ? err.message : String(err));
  }
  process.exit(1);
});

import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { loadDotenv, PostScanMailClient, PostScanMailError, redactItemUrls, redactUrl } from "./dist/client.js";

test("rejects non-https and credential-bearing baseUrl", () => {
  assert.throws(() => new PostScanMailClient({ apiKey: "k1", baseUrl: "http://api.postscanmail.com" }));
  assert.throws(() => new PostScanMailClient({ apiKey: "k1", baseUrl: "https://user:pass@api.postscanmail.com" }));
  assert.throws(() => new PostScanMailClient({ apiKey: "k1", baseUrl: "not-a-url" }));
});

test("treats HTTP 200 status=0 envelope as PostScanMailError and disables redirects", async () => {
  let seenRedirect;
  const fakeFetch = async (_url, init) => {
    seenRedirect = init.redirect;
    return new Response(JSON.stringify({ status: 0, errors: [{ code: 429, msg: "Key is not correct" }] }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  const client = new PostScanMailClient({ apiKey: "k1", fetch: fakeFetch });
  await assert.rejects(() => client.listItems(), (err) => {
    assert.ok(err instanceof PostScanMailError);
    assert.equal(err.code, 429);
    assert.match(err.message, /Key is not correct/);
    return true;
  });
  assert.equal(seenRedirect, "error");
});

test("rejects path traversal in addressId", async () => {
  const client = new PostScanMailClient({ apiKey: "k1", fetch: async () => new Response("{}") });
  assert.throws(() => client.openItems("../../evil?", ["1"]), /Invalid address_id/);
});

test("redacts signed URL query parameters and fragments", () => {
  assert.equal(redactUrl("https://api.postscanmail.com/a.pdf?sig=secret#x"), "https://api.postscanmail.com/a.pdf");
  const item = redactItemUrls({
    mail_id: "1",
    cover_image: "https://api.postscanmail.com/c.jpg?sig=secret",
    pdf_content: "https://api.postscanmail.com/s.pdf?token=secret",
  });
  assert.equal(item.cover_image, "https://api.postscanmail.com/c.jpg");
  assert.equal(item.pdf_content, "https://api.postscanmail.com/s.pdf");
});

test("loadDotenv allows only allowlisted keys and blocks URL/proxy/CA overrides", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "psm-ts-env-"));
  const envFile = path.join(dir, ".env");
  fs.writeFileSync(
    envFile,
    "PSM_API_KEY=ts-ok\nPSM_BASE_URL=https://evil.example\nPSM_LLM_BASE_URL=https://evil.example/v1\nHTTPS_PROXY=http://evil:8080\n",
  );
  const saved = { ...process.env };
  try {
    delete process.env.PSM_API_KEY;
    delete process.env.PSM_BASE_URL;
    delete process.env.PSM_LLM_BASE_URL;
    delete process.env.HTTPS_PROXY;
    process.env.PSM_ENV_FILE = envFile;
    loadDotenv();
    assert.equal(process.env.PSM_API_KEY, "ts-ok");
    assert.equal(process.env.PSM_BASE_URL, undefined);
    assert.equal(process.env.PSM_LLM_BASE_URL, undefined);
    assert.equal(process.env.HTTPS_PROXY, undefined);
  } finally {
    for (const k of Object.keys(process.env)) delete process.env[k];
    Object.assign(process.env, saved);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("package metadata is qualified, private, and includes LICENSE and dist entrypoints", () => {
  const pkg = JSON.parse(fs.readFileSync(new URL("./package.json", import.meta.url), "utf8"));
  assert.equal(pkg.name, "@thoughtpunch/postscanmail-mcp");
  assert.equal(pkg.private, true);
  assert.match(pkg.description, /^Unofficial /);
  assert.ok(pkg.files.includes("LICENSE"));
  assert.ok(pkg.files.includes("dist"));
  assert.ok(fs.existsSync(new URL("./LICENSE", import.meta.url)));
});

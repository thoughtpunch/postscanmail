import assert from "node:assert/strict";
import test from "node:test";
import { PostScanMailClient, PostScanMailError, redactItemUrls, redactUrl } from "./dist/client.js";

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

// Verifica che il codice JavaScript di docs/index.html produca ESATTAMENTE gli stessi risultati di Python.
// Uso: node tests/web_core_test.mjs <cartella-fixture>   (richiede Node >= 20)
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

const html = readFileSync(new URL("../docs/index.html", import.meta.url), "utf8");
const core = html.split("/*CORE-START*/")[1].split("/*CORE-END*/")[0];
const PSCore = new Function("crypto", `${core}; return PSCore;`)(globalThis.crypto);

const fx = JSON.parse(readFileSync(process.argv[2] + "/fixture.json", "utf8"));
const fromHex = (h) => Uint8Array.from(h.match(/../g), (b) => parseInt(b, 16));
const img = (name) => ({ w: fx.images[name].w, h: fx.images[name].h, data: fromHex(fx.images[name].rgba_hex) });

for (const name of Object.keys(fx.images)) {
  const i = img(name);
  assert.equal(PSCore.dhashRGBA(i.data, i.w, i.h), fx.images[name].dhash, `dhash ${name} diverso da Python`);
}
console.log("ok: dHash identico a Python su", Object.keys(fx.images).join(", "));

const o = img("orig"), s = img("small"), x = img("other");
assert.ok(PSCore.hamming(PSCore.dhashRGBA(o.data, o.w, o.h), PSCore.dhashRGBA(s.data, s.w, s.h)) <= 0.10);
assert.ok(PSCore.hamming(PSCore.dhashRGBA(o.data, o.w, o.h), PSCore.dhashRGBA(x.data, x.w, x.h)) > 0.25);
console.log("ok: ridimensionata vicina, foto diversa lontana");

const good = await PSCore.verifySigned(fx.signed);
assert.equal(good.valid, true);
assert.equal(good.fingerprint, fx.fingerprint);
assert.equal((await PSCore.verifySigned(fx.tampered)).valid, false);
console.log("ok: firma Ed25519 di Python verificata in JS; manifest alterato rifiutato");

const png = fromHex(fx.orig_png_hex);
const r1 = await PSCore.check(o, png, fx.signed, fx.fingerprint);
assert.equal(r1.status, "okofficial");
assert.equal((await PSCore.check(s, new Uint8Array([1, 2, 3]), fx.signed, "")).status, "ok");
assert.equal((await PSCore.check(x, new Uint8Array([1, 2, 3]), fx.signed, fx.fingerprint)).status, "nomatch");
assert.equal((await PSCore.check(o, png, fx.signed, "f".repeat(32))).status, "wrongkey");
assert.equal((await PSCore.check(o, png, fx.tampered, "")).status, "badsig");
console.log("ok: verdetti (okofficial, ok, nomatch, wrongkey, badsig)");

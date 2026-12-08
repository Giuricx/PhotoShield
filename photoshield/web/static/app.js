"use strict";
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  /* ---------------------------------------------------------------- token */
  const params = new URLSearchParams(location.search);
  const urlToken = params.get("t");
  if (urlToken) {
    sessionStorage.setItem("photoshield.token", urlToken);
    params.delete("t");
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? `?${query}` : ""));
  }
  const META_TOKEN = document.querySelector('meta[name="photoshield-token"]')?.content || "";
  // In preview mode the page token wins; locally the token comes from the printed URL.
  const TOKEN = META_TOKEN || sessionStorage.getItem("photoshield.token") || "";

  const state = {
    meta: null,
    engine: false,
    file: null,
    previewUrl: null,
    jobId: null,
    result: null,
    pngBlob: null,
    manifestBlob: null,
    signedBlob: null,
    privatePem: null,
    publicPem: null,
    fingerprint: null,
    verify: null,
    clean: null,
    objectUrls: [],
    busy: false,
  };

  class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.status = status;
    }
  }

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set("X-PhotoShield-Token", TOKEN);
    const response = await fetch(path, { ...options, headers });
    if (!response.ok) {
      let detail = response.statusText || `errore ${response.status}`;
      try {
        const body = await response.json();
        detail = body.detail || detail;
      } catch (_) { /* risposta non JSON */ }
      throw new ApiError(detail, response.status);
    }
    return response;
  }

  function fail(error) {
    const message = error instanceof ApiError && error.status === 401
      ? "Token mancante: apri il link stampato nel terminale."
      : (error.message || "Qualcosa è andato storto.");
    toast(message, true);
  }

  let toastTimer = null;
  function toast(message, bad = false) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.toggle("bad", bad);
    el.hidden = false;
    requestAnimationFrame(() => el.classList.add("show"));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.remove("show");
      setTimeout(() => { el.hidden = true; }, 220);
    }, 4600);
  }

  function downloadBlob(name, blob) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  const downloadText = (name, text, type = "application/json") =>
    downloadBlob(name, new Blob([text], { type }));

  const fmtBytes = (bytes) => {
    if (!bytes && bytes !== 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));

  /* ---------------------------------------------------------------- panels */
  function showPanel(name) {
    $$(".panel").forEach((panel) => { panel.hidden = panel.dataset.panel !== name; });
    $$(".nav-item").forEach((btn) => btn.classList.toggle("is-active", btn.dataset.panel === name));
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  $$(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      showPanel(btn.dataset.panel);
      if (btn.dataset.panel === "sign") syncSignAvailability();
    });
  });

  /* ---------------------------------------------------------------- meta */
  async function loadMeta() {
    try {
      const meta = await (await api("/api/meta")).json();
      state.meta = meta;
      state.engine = Boolean(meta.engine);
      $("#version").textContent = `v${meta.version}`;
      $("#maxMb").textContent = meta.limits.upload_mb;
      const dot = $("#engineDot");
      const label = $("#engineLabel");
      if (meta.engine) {
        dot.className = "dot ok";
        label.textContent = `locale · motore ${meta.device}`;
      } else {
        dot.className = "dot warn";
        label.textContent = "motore non installato";
        const alert = $("#engineAlert");
        alert.hidden = false;
        alert.textContent = "Il motore di protezione non è installato: esegui `pip install -r requirements-ml.txt` e riavvia. Verifica e firma funzionano già.";
      }
      syncProtectAvailability();
    } catch (error) {
      $("#engineDot").className = "dot warn";
      $("#engineLabel").textContent = "token mancante";
      fail(error);
    }
  }

  /* ---------------------------------------------------------------- file */
  const input = $("#file");

  function setFile(file) {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) {
      toast("Formato non supportato: usa JPG, PNG o WEBP.", true);
      return;
    }
    if (file.size > (state.meta?.limits?.upload_mb || 32) * 1024 * 1024) {
      toast("File troppo grande per questa sessione.", true);
      return;
    }
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.file = file;
    state.previewUrl = URL.createObjectURL(file);
    const img = $("#previewImg");
    img.src = state.previewUrl;
    img.onload = () => {
      $("#previewSize").textContent = `${img.naturalWidth}×${img.naturalHeight} px · ${fmtBytes(file.size)}`;
    };
    $("#previewName").textContent = file.name;
    $("#preview").hidden = false;
    $("#drop").hidden = true;
    syncProtectAvailability();
  }

  input.addEventListener("change", () => setFile(input.files[0]));
  $("#changeFile").addEventListener("click", () => input.click());

  const drop = $("#drop");
  ["dragenter", "dragover"].forEach((type) => drop.addEventListener(type, (event) => {
    event.preventDefault();
    drop.classList.add("is-over");
  }));
  ["dragleave", "drop"].forEach((type) => drop.addEventListener(type, (event) => {
    event.preventDefault();
    drop.classList.remove("is-over");
  }));
  drop.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (file) setFile(file);
  });

  /* ---------------------------------------------------------------- protect */
  function syncProtectAvailability() {
    $("#protectBtn").disabled = state.busy || !state.file || !state.engine;
  }

  function setProgress(fraction, phase) {
    const pct = Math.round(Math.max(0, Math.min(1, fraction)) * 100);
    $("#bar").style.width = `${pct}%`;
    $("#pct").textContent = `${pct}%`;
    if (phase) $("#phase").textContent = phase;
  }

  function setBusy(busy) {
    state.busy = busy;
    $("#progress").hidden = !busy;
    $("#protectBtn").setAttribute("aria-busy", String(busy));
    $("#protectBtn span:first-child").textContent = busy ? "Protezione in corso…" : "Proteggi la foto";
    syncProtectAvailability();
    if (busy) setProgress(0, "In coda");
  }

  function clearResultUrls() {
    state.objectUrls.forEach((url) => URL.revokeObjectURL(url));
    state.objectUrls = [];
  }

  async function startProtect() {
    if (!state.file || state.busy) return;
    clearResultUrls();
    const form = new FormData();
    form.append("image", state.file);
    form.append("profile", $('input[name="profile"]:checked').value);
    form.append("side", $("#side").value);
    form.append("ensemble", $("#ensemble").checked ? "true" : "false");
    setBusy(true);
    try {
      const body = await (await api("/api/protect", { method: "POST", body: form })).json();
      state.jobId = body.job_id;
      pollJob(body.job_id);
    } catch (error) {
      setBusy(false);
      fail(error);
    }
  }

  async function pollJob(jobId) {
    try {
      const job = await (await api(`/api/jobs/${jobId}`)).json();
      setProgress(job.progress, job.phase);
      if (job.status === "done") {
        state.result = job.result;
        await prepareResult(job.result, jobId);
        setBusy(false);
        await openDrawer(job.result, jobId);
      } else if (job.status === "error") {
        setBusy(false);
        showJobError(job.error || "Errore sconosciuto.");
      } else {
        setTimeout(() => pollJob(jobId), 850);
      }
    } catch (error) {
      setBusy(false);
      fail(error);
    }
  }

  async function prepareResult(result, jobId) {
    const base = `/api/jobs/${jobId}/file/`;
    const [png, manifest, original] = await Promise.all([
      api(`${base}png`).then((r) => r.blob()),
      api(`${base}manifest`).then((r) => r.blob()),
      api(`${base}original`).then((r) => r.blob()),
    ]);
    state.pngBlob = png;
    state.manifestBlob = manifest;
    state.originalUrl = URL.createObjectURL(original);
    state.pngUrl = URL.createObjectURL(png);
    state.objectUrls.push(state.originalUrl, state.pngUrl);
    state.manifestText = await manifest.text();
    state.manifestName = `${result.name}_photoshield.json`;
    // Il manifest serve anche alla scheda Firma.
    $("#useLastManifest").disabled = false;
  }

  $("#protectBtn").addEventListener("click", startProtect);

  $("#side").addEventListener("change", updateHint);
  $("#ensemble").addEventListener("change", updateHint);

  function updateHint() {
    const hint = $("#hint");
    if (!state.meta) return;
    const heavy = $("#side").value === "piena" || $("#ensemble").checked;
    if (heavy && state.meta.device === "cpu") {
      hint.hidden = false;
      hint.innerHTML = "<b>Tempo.</b> Su CPU questa combinazione può richiedere molti minuti. Per una prova rapida usa 512 px senza ensemble.";
    } else {
      hint.hidden = true;
    }
  }

  /* ---------------------------------------------------------------- drawer */
  const drawer = $("#drawer");
  const scrim = $("#scrim");

  function openDrawerShell(jobLabel) {
    $("#drawerJob").textContent = jobLabel ? `/ ${jobLabel}` : "";
    $("#drawerBody").scrollTop = 0;
    drawer.hidden = false;
    scrim.hidden = false;
    drawer.setAttribute("aria-hidden", "false");
    document.body.classList.add("locked");
    requestAnimationFrame(() => {
      drawer.classList.add("open");
      scrim.classList.add("open");
      $("#drawerClose").focus({ preventScroll: true });
    });
  }

  function closeDrawer() {
    if (!drawer.classList.contains("open")) return;
    drawer.classList.remove("open");
    scrim.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    document.body.classList.remove("locked");
    setTimeout(() => {
      drawer.hidden = true;
      scrim.hidden = true;
    }, 460);
    $("#protectBtn").focus({ preventScroll: true });
  }

  $("#drawerClose").addEventListener("click", closeDrawer);
  scrim.addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeDrawer();
  });

  const metric = (label, value, unit = "") => `
    <div class="metric">
      <span class="m-label">${label}</span>
      <span class="m-value">${value}${unit ? `<small>${unit}</small>` : ""}</span>
    </div>`;

  const barRow = (label, value, negative = false) => `
    <div class="bar-row">
      <span>${label}</span>
      <span class="track"><i class="fill${negative ? " neg" : ""}" style="width:${Math.min(100, Math.max(1.5, Math.abs(value)))}%"></i></span>
      <b>${value > 0 ? "+" : ""}${value}%</b>
    </div>`;

  async function openDrawer(result, jobId) {
    const report = result.report;
    const quality = report.quality_vs_original;
    const jpeg = report.jpeg || {};
    const scales = Array.isArray(report.per_scale) ? report.per_scale : [];
    $("#drawerTitle").textContent = "La foto è protetta.";
    $("#drawerBody").innerHTML = `
      <div class="result-top">
        <figure class="shot">
          <img src="${state.originalUrl}" alt="Originale alla risoluzione di lavoro">
          <figcaption><b>01 / Originale</b><span>${result.size[0]}×${result.size[1]} px</span></figcaption>
        </figure>
        <figure class="shot">
          <img src="${state.pngUrl}" alt="Foto protetta">
          <figcaption><b>02 / Protetta</b><span>${report.steps} passi · ${report.eps_8bit}/255</span></figcaption>
        </figure>
      </div>
      <div class="metrics">
        ${metric("PSNR", Number(quality.psnr).toFixed(1), "dB")}
        ${metric("SSIM", Number(quality.ssim).toFixed(3))}
        ${metric("Δ pixel max", report.max_pixel_delta)}
        ${metric("Tempo", report.seconds, "s")}
      </div>
      <div class="bars">
        ${barRow("Spostamento latente", report.latent_shift_toward_target_pct)}
        ${barRow("Rumore pari energia", report.latent_shift_random_baseline_pct, true)}
        ${barRow(`Dopo JPEG ${jpeg.quality ?? 75}`, jpeg.shift_pct ?? 0)}
      </div>
      <p class="reading">
        Il vettore si avvicina al target del <strong>${report.latent_shift_toward_target_pct}%</strong>
        (rumore casuale di pari ampiezza: ${report.latent_shift_random_baseline_pct}%).
        Dopo ricompressione JPEG ${jpeg.quality ?? 75} resta al <strong>${jpeg.shift_pct ?? 0}%</strong>,
        retention ${jpeg.retention ?? "—"}. Misura sul VAE locale, <strong>non</strong> prova di protezione
        contro un altro modello: quella richiede la validazione su Stable Diffusion.
      </p>
      <div class="drawer-actions">
        <button class="btn-acid" data-act="png" type="button">Scarica PNG protetto</button>
        <button class="btn-paper" data-act="manifest" type="button">Scarica manifest</button>
        <button class="btn-text" data-act="sign" type="button">Firma il manifest →</button>
      </div>
      <details class="report">
        <summary>Report tecnico e per-scala</summary>
        ${scales.length ? `<table class="scale-table">
          <thead><tr><th>Scala</th><th>Shift</th><th>Rumore</th><th>Loss</th></tr></thead>
          <tbody>${scales.map((row) => `<tr>
            <td>${row.size[0]}×${row.size[1]}</td>
            <td>${row.shift_pct}%</td>
            <td>${row.shift_random_pct}%</td>
            <td>${row.loss_export_png}</td>
          </tr>`).join("")}</tbody>
        </table>` : ""}
        <pre>${escapeHtml(JSON.stringify(report, null, 2))}</pre>
      </details>`;
    openDrawerShell(jobId);
  }

  function showJobError(message) {
    $("#drawerTitle").textContent = "Protezione non riuscita.";
    $("#drawerBody").innerHTML = `
      <div class="drawer-error">
        <p>${escapeHtml(message)}</p>
        <p class="mono">Suggerimenti: controlla di aver installato requirements-ml.txt, usa una risoluzione più piccola, riprova con un'immagine JPG o PNG.</p>
      </div>`;
    openDrawerShell();
  }

  $("#drawerBody").addEventListener("click", (event) => {
    const button = event.target.closest("[data-act]");
    if (!button || !state.result) return;
    const action = button.dataset.act;
    if (action === "png" && state.pngBlob) {
      downloadBlob(`${state.result.name}_photoshield.png`, state.pngBlob);
    } else if (action === "manifest" && state.manifestBlob) {
      downloadBlob(`${state.result.name}_photoshield.json`, state.manifestBlob);
    } else if (action === "sign") {
      closeDrawer();
      showPanel("sign");
      $("#useLastManifest").checked = true;
      syncSignAvailability();
      toast("Manifest dell'ultima protezione pronto: serve la tua chiave privata.");
    }
  });

  /* ---------------------------------------------------------------- verify */
  const verifyImg = $("#verifyImg");
  const verifyManifest = $("#verifyManifest");
  const verifyFp = $("#verifyFp");
  const verifyBtn = $("#verifyBtn");
  const verifyResult = $("#verifyResult");

  function bindSlot(inputEl) {
    const slot = inputEl.closest(".slot");
    const fileLabel = slot.querySelector("[data-file]");
    inputEl.addEventListener("change", () => {
      const file = inputEl.files[0];
      slot.classList.toggle("has-file", Boolean(file));
      fileLabel.textContent = file ? `${file.name} · ${fmtBytes(file.size)}` : "nessun file";
      verifyResult.hidden = true;
      verifyBtn.disabled = !(verifyImg.files[0] && verifyManifest.files[0]);
    });
  }

  bindSlot(verifyImg);
  bindSlot(verifyManifest);
  verifyFp.addEventListener("input", () => { verifyResult.hidden = true; });

  async function runVerify() {
    const image = verifyImg.files[0];
    const manifest = verifyManifest.files[0];
    if (!image || !manifest) return;
    const form = new FormData();
    form.append("image", image);
    form.append("manifest", manifest);
    form.append("fingerprint", verifyFp.value.trim());
    verifyBtn.disabled = true;
    verifyBtn.querySelector("span:first-child").textContent = "Controllo…";
    try {
      const result = await (await api("/api/verify", { method: "POST", body: form })).json();
      state.verify = { image, manifest, fingerprint: verifyFp.value.trim(), result };
      renderVerify(result);
    } catch (error) {
      fail(error);
    } finally {
      verifyBtn.disabled = false;
      verifyBtn.querySelector("span:first-child").textContent = "Verifica";
    }
  }

  function renderVerify(result) {
    const signature = result.signature || {};
    const image = result.image || {};
    const distance = Math.min(
      image.distance_to_original ?? 1,
      image.distance_to_protected ?? 1,
    );
    let tone = "warn";
    if (!signature.valid) tone = "bad";
    else if (signature.matches_expected_key === false) tone = "bad";
    else if (image.exact_match || distance <= 0.10) tone = "ok";

    verifyResult.className = `verdict ${tone}`;
    verifyResult.hidden = false;
    $("#verdictLabel").textContent = {
      ok: "esito / l'immagine corrisponde",
      warn: "esito / da controllare a mano",
      bad: "esito / non fidarti di questo file",
    }[tone];
    $("#verdictText").textContent = result.verdict || "Controllo completato.";

    const rows = [];
    rows.push(["Firma", signature.valid ? "valida" : (signature.reason || "non valida")]);
    if (signature.fingerprint) rows.push(["Fingerprint", signature.fingerprint.replace(/(.{4})/g, "$1 ").trim()]);
    if (signature.handle) rows.push(["Nome indicato", signature.handle]);
    if (signature.signed_utc) rows.push(["Firmato il (UTC)", signature.signed_utc]);
    if (image.distance_to_original !== undefined) {
      rows.push(["Distanza dall'originale", `${(image.distance_to_original * 100).toFixed(1)}%`]);
      rows.push(["Distanza dal protetto", `${(image.distance_to_protected * 100).toFixed(1)}%`]);
    }
    if (result.file?.sha256) rows.push(["SHA-256 del file", result.file.sha256]);

    const dl = $("#verdictRows");
    dl.replaceChildren();
    rows.forEach(([key, value]) => {
      const dt = document.createElement("dt");
      dt.textContent = key;
      const dd = document.createElement("dd");
      dd.textContent = value;
      dl.append(dt, dd);
    });
    $("#verdictNote").textContent = "Verifica indicativa, non una prova legale: un'immagine senza firma non è per forza falsa.";
    $("#evidenceBtn").hidden = false;
    verifyResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  verifyBtn.addEventListener("click", runVerify);

  $("#evidenceBtn").addEventListener("click", async () => {
    if (!state.verify) return;
    const button = $("#evidenceBtn");
    button.disabled = true;
    try {
      const form = new FormData();
      form.append("image", state.verify.image);
      form.append("manifest", state.verify.manifest);
      form.append("fingerprint", state.verify.fingerprint);
      const blob = await (await api("/api/evidence", { method: "POST", body: form })).blob();
      downloadBlob("photoshield-prove.zip", blob);
      toast("Pacchetto prove scaricato: hash ed esito, senza l'immagine sospetta.");
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });

  /* ---------------------------------------------------------------- trust kit */
  const keyResult = $("#keyResult");

  $("#keyBtn").addEventListener("click", async () => {
    const passphrase = $("#keyPass").value;
    const handle = $("#keyHandle").value.trim();
    if (passphrase.length < 8) {
      toast("La passphrase deve avere almeno 8 caratteri.", true);
      $("#keyPass").focus();
      return;
    }
    const button = $("#keyBtn");
    button.disabled = true;
    try {
      const form = new FormData();
      form.append("passphrase", passphrase);
      form.append("handle", handle);
      const body = await (await api("/api/keys", { method: "POST", body: form })).json();
      state.privatePem = body.private_pem;
      state.publicPem = body.public_pem;
      state.fingerprint = body.fingerprint;
      $("#keyFingerprint").textContent = body.pretty_fingerprint;
      keyResult.hidden = false;
      $("#keyPass").value = "";
      if (!$("#signHandle").value) $("#signHandle").value = handle;
      if (!$("#regHandle").value) $("#regHandle").value = handle;
      $("#useSessionKey").disabled = false;
      $("#useSessionPub").disabled = false;
      syncSignAvailability();
      toast("Chiave creata. Scarica la chiave privata e conservala: non verrà mostrata di nuovo.");
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });

  $("#dlPrivate").addEventListener("click", () => {
    if (state.privatePem) downloadText("photoshield_private.pem", state.privatePem, "application/x-pem-file");
  });
  $("#dlPublic").addEventListener("click", () => {
    if (state.publicPem) downloadText("photoshield_public.pem", state.publicPem, "application/x-pem-file");
  });

  /* ---------------------------------------------------------------- sign */
  const signManifest = $("#signManifest");
  const signKey = $("#signKey");
  const useLastManifest = $("#useLastManifest");
  const useSessionKey = $("#useSessionKey");

  bindSlot(signManifest);
  bindSlot(signKey);

  useLastManifest.addEventListener("change", () => {
    $("#signManifest").closest(".slot").style.opacity = useLastManifest.checked ? "0.45" : "1";
  });
  useSessionKey.addEventListener("change", () => {
    $("#signKey").closest(".slot").style.opacity = useSessionKey.checked ? "0.45" : "1";
  });

  function syncSignAvailability() {
    $("#useSessionKey").disabled = !state.privatePem;
    $("#useSessionPub").disabled = !state.publicPem;
    $("#useLastManifest").disabled = !state.manifestBlob;
  }

  $("#signBtn").addEventListener("click", async () => {
    const passphrase = $("#signPass").value;
    const handle = $("#signHandle").value.trim();
    let manifestFile = signManifest.files[0];
    let keyFile = signKey.files[0];

    if (useLastManifest.checked && state.manifestBlob) {
      manifestFile = new File([state.manifestBlob], "manifest.json", { type: "application/json" });
    }
    if (useSessionKey.checked && state.privatePem) {
      keyFile = new File([state.privatePem], "photoshield_private.pem", { type: "application/x-pem-file" });
    }
    if (!manifestFile) { toast("Serve un manifest: proteggi una foto o carica il file .json.", true); return; }
    if (!keyFile) { toast("Serve la chiave privata (.pem).", true); return; }
    if (!passphrase) { toast("Inserisci la passphrase della chiave.", true); return; }

    const button = $("#signBtn");
    button.disabled = true;
    try {
      const form = new FormData();
      form.append("manifest", manifestFile);
      form.append("key", keyFile);
      form.append("passphrase", passphrase);
      form.append("handle", handle);
      const signed = await (await api("/api/sign", { method: "POST", body: form })).json();
      const text = JSON.stringify(signed, null, 2);
      state.signedBlob = new Blob([text], { type: "application/json" });
      $("#signResultText").textContent = `Firmato da ${signed.payload_json ? JSON.parse(signed.payload_json).handle || "(senza nome)" : "(senza nome)"}. Conserva il file accanto alla foto.`;
      $("#signResult").hidden = false;
      $("#stampHelp").hidden = true;
      $("#signPass").value = "";
      toast("Manifest firmato. Ora pubblicalo o conservalo come prova.");
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });

  $("#dlSigned").addEventListener("click", () => {
    if (!state.signedBlob) return;
    const stem = state.result ? state.result.name : "foto";
    downloadBlob(`${stem}_photoshield_signed.json`, state.signedBlob);
  });

  $("#stampBtn").addEventListener("click", async () => {
    if (!state.signedBlob) return;
    const button = $("#stampBtn");
    button.disabled = true;
    try {
      const form = new FormData();
      form.append("manifest", new File([state.signedBlob], "signed.json", { type: "application/json" }));
      const result = await (await api("/api/stamp", { method: "POST", body: form })).json();
      const help = $("#stampHelp");
      help.hidden = false;
      if (result.ok && result.proof_b64) {
        const bytes = Uint8Array.from(atob(result.proof_b64), (c) => c.charCodeAt(0));
        downloadBlob("foto_photoshield_signed.json.ots", new Blob([bytes], { type: "application/octet-stream" }));
        help.textContent = "Prova OpenTimestamps scaricata. Aggiornala con `ots upgrade` tra qualche ora.";
      } else {
        help.textContent = result.reason || "OpenTimestamps non disponibile su questo computer.";
      }
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });

  /* ---------------------------------------------------------------- registry */
  const regKey = $("#regKey");
  bindSlot(regKey);

  $("#regBtn").addEventListener("click", async () => {
    let keyFile = regKey.files[0];
    if ($("#useSessionPub").checked && state.publicPem) {
      keyFile = new File([state.publicPem], "photoshield_public.pem", { type: "application/x-pem-file" });
    }
    if (!keyFile) { toast("Serve la chiave pubblica (.pem).", true); return; }
    const handle = $("#regHandle").value.trim();
    const button = $("#regBtn");
    button.disabled = true;
    try {
      const form = new FormData();
      form.append("public_key", keyFile);
      form.append("handle", handle);
      const result = await (await api("/api/registry", { method: "POST", body: form })).json();
      state.registryHtml = new Blob([result.html], { type: "text/html" });
      state.registryJson = new Blob([result.json], { type: "application/json" });
      $("#regResultText").textContent = `Fingerprint ${result.fingerprint.replace(/(.{4})/g, "$1 ").trim()}`;
      $("#regResult").hidden = false;
      toast("Pagina pronta: carica index.html e fingerprint.json sul tuo sito.");
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  });

  $("#dlRegHtml").addEventListener("click", () => {
    if (state.registryHtml) downloadBlob("index.html", state.registryHtml);
  });
  $("#dlRegJson").addEventListener("click", () => {
    if (state.registryJson) downloadBlob("fingerprint.json", state.registryJson);
  });

  /* ---------------------------------------------------------------- clean */
  const cleanInput = $("#cleanFile");
  const cleanPreview = $("#cleanPreview");
  const cleanPreviewImg = $("#cleanPreviewImg");
  const cleanBtn = $("#cleanBtn");
  let cleanPreviewUrl = null;

  const CLEAN_LABELS = {
    gps: "Posizione GPS",
    device: "Dispositivo",
    dates: "Date di scatto",
    software: "Software",
    author: "Autore e copyright",
    description: "Descrizione e commenti",
    xmp: "Metadati XMP",
    iptc: "Metadati IPTC",
    icc: "Profilo colore",
    comment: "Commento o testo",
    thumbnail: "Miniatura EXIF",
  };

  function cleanDetail(key, report) {
    const found = report.found || {};
    if (key === "gps") return "coordinate e altitudine";
    if (key === "device") {
      return [found.make, found.model, found.lens].filter(Boolean).join(" ") || "marca, modello, seriale";
    }
    if (key === "dates") return found.datetime_original || found.datetime || found.datetime_digitized || "data e ora";
    if (key === "software") return found.software || "software";
    if (key === "author") return found.artist || found.copyright || "autore";
    if (key === "description") return found.description || found.user_comment || "testo";
    return "rimosso";
  }

  function setCleanFile(file) {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp|heic|heif)$/.test(file.type)) {
      toast("Formato non supportato: usa JPG, PNG, WEBP o HEIC.", true);
      return;
    }
    if (file.size > (state.meta?.limits?.upload_mb || 32) * 1024 * 1024) {
      toast("File troppo grande per questa sessione.", true);
      return;
    }
    if (cleanPreviewUrl) URL.revokeObjectURL(cleanPreviewUrl);
    cleanPreviewUrl = URL.createObjectURL(file);
    cleanPreviewImg.src = cleanPreviewUrl;
    $("#cleanName").textContent = file.name;
    $("#cleanSize").textContent = fmtBytes(file.size);
    cleanPreview.hidden = false;
    cleanBtn.disabled = false;
    $("#cleanResult").hidden = true;
    state.clean = null;
  }

  cleanInput.addEventListener("change", () => setCleanFile(cleanInput.files[0]));
  $("#cleanChange").addEventListener("click", () => cleanInput.click());

  function renderClean(report, blob, name) {
    const removed = report.removed || [];
    const box = $("#cleanResult");
    box.className = "verdict ok";
    box.hidden = false;
    $("#cleanLabel").textContent = removed.length
      ? "esito / metadati rimossi"
      : "esito / nessun metadato personale";
    $("#cleanText").textContent = removed.length
      ? `${removed.length} categorie rimosse · ${report.format}`
      : `Il file era già pulito · ${report.format}`;
    const rows = [
      ["Da", fmtBytes(report.bytes_in)],
      ["A", fmtBytes(report.bytes_out)],
      ["Dimensioni", `${report.width} × ${report.height}`],
    ];
    if (report.orientation_applied) rows.push(["Orientamento", "foto raddrizzata secondo l'EXIF"]);
    if (report.reencoded) {
      rows.push(["Ricodifica", report.format === "HEIC"
        ? "HEIC ricodificato a qualità 90"
        : "ricodificata dopo la rotazione"]);
    }
    removed.forEach((key) => rows.push([CLEAN_LABELS[key] || key, cleanDetail(key, report)]));
    const dl = $("#cleanRows");
    dl.replaceChildren();
    rows.forEach(([key, value]) => {
      const dt = document.createElement("dt");
      dt.textContent = key;
      const dd = document.createElement("dd");
      dd.textContent = value;
      dl.append(dt, dd);
    });
    state.clean = { blob, report, name };
    $("#cleanDownload").hidden = false;
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  cleanBtn.addEventListener("click", async () => {
    const file = cleanInput.files[0];
    if (!file) return;
    cleanBtn.disabled = true;
    cleanBtn.querySelector("span:first-child").textContent = "Pulisco…";
    try {
      const form = new FormData();
      form.append("image", file);
      const response = await api("/api/sanitize", { method: "POST", body: form });
      const blob = await response.blob();
      let report = {};
      try {
        report = JSON.parse(response.headers.get("X-PhotoShield-Report") || "{}");
      } catch (_) { /* report assente: si mostra comunque il download */ }
      const stem = file.name.replace(/\.[^.]+$/, "") || "foto";
      const ext = { JPEG: ".jpg", PNG: ".png", WEBP: ".webp", HEIC: ".heic" }[report.format] || "";
      renderClean(report, blob, `${stem}-pulita${ext}`);
      toast("Metadati rimossi. La foto è pronta da scaricare.");
    } catch (error) {
      fail(error);
    } finally {
      cleanBtn.disabled = false;
      cleanBtn.querySelector("span:first-child").textContent = "Rimuovi i metadati";
    }
  });

  $("#cleanDownload").addEventListener("click", () => {
    if (state.clean) downloadBlob(state.clean.name, state.clean.blob);
  });

  /* ---------------------------------------------------------------- boot */
  syncSignAvailability();
  loadMeta();
  updateHint();
})();

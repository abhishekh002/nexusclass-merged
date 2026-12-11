/* Shared client-side utilities for Nexusclass AI:
 * - Toast notifications
 * - Safe Markdown renderer
 * - Web Speech TTS playback
 * - WebRTC Webcam frame capture
 * - Pure Web Audio API WAV recorder (no ffmpeg required on server)
 */

window.NX = (function () {
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(message, type = "info") {
    let container = document.getElementById("nx-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "nx-toast-container";
      container.className = "fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-sm";
      document.body.appendChild(container);
    }
    const colors = {
      success: "bg-success-container text-on-success-container border-success/30",
      error: "bg-light-error-container text-light-on-error-container border-light-error/30",
      warning: "bg-warning-container text-on-warning-container border-warning/30",
      info: "bg-light-primary text-light-on-primary border-light-primary-container",
    };
    const el = document.createElement("div");
    el.className = `px-4 py-3 rounded-md border shadow-lg font-body text-body-md flex items-center gap-2 transition-opacity ${colors[type] || colors.info}`;
    el.innerHTML = `<span>${esc(message)}</span>`;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 250);
    }, 4200);
  }

  function renderMarkdown(md) {
    const src = String(md || "");
    const blocks = [];
    let text = src.replace(/```([\w-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
      const idx = blocks.length;
      blocks.push(`<pre><code>${esc(code.trimEnd())}</code></pre>`);
      return `\x00BLOCK${idx}\x00`;
    });

    const lines = text.split(/\r?\n/);
    const out = [];
    let inList = false;
    for (let raw of lines) {
      if (raw.includes("\x00BLOCK")) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(raw.replace(/\x00BLOCK(\d+)\x00/g, (_, i) => blocks[Number(i)]));
        continue;
      }
      const line = raw.trimEnd();
      if (/^###\s+/.test(line)) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h3>${inlineMd(line.replace(/^###\s+/, ""))}</h3>`);
      } else if (/^##\s+/.test(line)) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h2>${inlineMd(line.replace(/^##\s+/, ""))}</h2>`);
      } else if (/^#\s+/.test(line)) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h1>${inlineMd(line.replace(/^#\s+/, ""))}</h1>`);
      } else if (/^[-*]\s+/.test(line.trim())) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${inlineMd(line.trim().replace(/^[-*]\s+/, ""))}</li>`);
      } else if (/^\d+\.\s+/.test(line.trim())) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${inlineMd(line.trim().replace(/^\d+\.\s+/, ""))}</li>`);
      } else if (!line.trim()) {
        if (inList) { out.push("</ul>"); inList = false; }
      } else {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<p>${inlineMd(line)}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return `<div class="nx-md">${out.join("")}</div>`;
  }

  function inlineMd(s) {
    let safe = esc(s);
    safe = safe.replace(/`([^`]+)`/g, "<code>$1</code>");
    safe = safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return safe;
  }

  let activeSpeechBtn = null;
  function toggleSpeak(btn, text) {
    if (!("speechSynthesis" in window)) {
      toast("Speech synthesis is unavailable in this browser.", "warning");
      return;
    }
    const label = btn.querySelector("[data-tts-label]");
    const icon = btn.querySelector(".material-symbols-outlined");
    const wasPlaying = btn.dataset.playing === "1";

    window.speechSynthesis.cancel();
    if (activeSpeechBtn && activeSpeechBtn !== btn) {
      activeSpeechBtn.dataset.playing = "0";
      const prevIcon = activeSpeechBtn.querySelector(".material-symbols-outlined");
      const prevLbl = activeSpeechBtn.querySelector("[data-tts-label]");
      if (prevIcon) prevIcon.textContent = "play_arrow";
      if (prevLbl) prevLbl.textContent = "Play";
    }

    if (wasPlaying) {
      btn.dataset.playing = "0";
      if (icon) icon.textContent = "play_arrow";
      if (label) label.textContent = "Play";
      activeSpeechBtn = null;
      return;
    }

    const clean = String(text || "").replace(/[#*`]/g, " ").trim();
    if (!clean) return;
    const utt = new SpeechSynthesisUtterance(clean.slice(0, 4000));
    utt.rate = 1.0;
    utt.onend = utt.onerror = () => {
      btn.dataset.playing = "0";
      if (icon) icon.textContent = "play_arrow";
      if (label) label.textContent = "Play";
      activeSpeechBtn = null;
    };
    btn.dataset.playing = "1";
    activeSpeechBtn = btn;
    if (icon) icon.textContent = "stop";
    if (label) label.textContent = "Stop";
    window.speechSynthesis.speak(utt);
  }

  function createWavRecorder() {
    let audioCtx = null;
    let stream = null;
    let source = null;
    let processor = null;
    let chunks = [];
    let recording = false;
    let sampleRate = 16000;

    async function start() {
      chunks = [];
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioContextCls = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AudioContextCls({ sampleRate: 16000 });
      sampleRate = audioCtx.sampleRate;
      source = audioCtx.createMediaStreamSource(stream);
      processor = audioCtx.createScriptProcessor(4096, 1, 1);
      processor.onaudioprocess = (e) => {
        if (!recording) return;
        chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(audioCtx.destination);
      recording = true;
    }

    async function stop() {
      recording = false;
      if (processor) processor.disconnect();
      if (source) source.disconnect();
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (audioCtx && audioCtx.state !== "closed") await audioCtx.close();

      let totalLen = 0;
      for (const c of chunks) totalLen += c.length;
      const merged = new Float32Array(totalLen);
      let offset = 0;
      for (const c of chunks) {
        merged.set(c, offset);
        offset += c.length;
      }
      return encodeWav(merged, sampleRate);
    }

    function encodeWav(samples, rate) {
      const buffer = new ArrayBuffer(44 + samples.length * 2);
      const view = new DataView(buffer);
      function writeStr(off, str) {
        for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
      }
      writeStr(0, "RIFF");
      view.setUint32(4, 36 + samples.length * 2, true);
      writeStr(8, "WAVE");
      writeStr(12, "fmt ");
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, 1, true);
      view.setUint32(24, rate, true);
      view.setUint32(28, rate * 2, true);
      view.setUint16(32, 2, true);
      view.setUint16(34, 16, true);
      writeStr(36, "data");
      view.setUint32(40, samples.length * 2, true);
      let pos = 44;
      for (let i = 0; i < samples.length; i++) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(pos, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        pos += 2;
      }
      return new Blob([view], { type: "audio/wav" });
    }

    return { start, stop, isRecording: () => recording };
  }

  async function captureVideoFrame(videoEl) {
    const canvas = document.createElement("canvas");
    canvas.width = videoEl.videoWidth || 640;
    canvas.height = videoEl.videoHeight || 480;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
    return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
  }

  return { esc, toast, renderMarkdown, toggleSpeak, createWavRecorder, captureVideoFrame };
})();

window.openTelegramConfigModal = async function () {
  let modal = document.getElementById("nx-tg-modal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "nx-tg-modal";
    modal.className = "hidden fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm items-center justify-center p-4";
    modal.innerHTML = `
      <div class="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl max-w-2xl w-full p-gutter-lg shadow-xl flex flex-col gap-gutter-md max-h-[90vh] overflow-y-auto">
        <div class="flex items-center justify-between border-b border-light-outline-variant pb-gutter-sm">
          <div>
            <span class="font-mono text-mono-sm uppercase text-light-secondary">TELEGRAM ALERTS · MTPROTO &amp; BOT API</span>
            <h3 class="font-headline text-headline-md text-light-on-surface">Configure Telegram Notifications</h3>
          </div>
          <button type="button" onclick="document.getElementById('nx-tg-modal').classList.add('hidden');document.getElementById('nx-tg-modal').classList.remove('flex')" class="w-9 h-9 rounded-md border border-light-outline-variant flex items-center justify-center hover:bg-light-surface-container-low">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <div id="nx-tg-body" class="flex flex-col gap-gutter-md">Loading Telegram status...</div>
      </div>
    `;
    document.body.appendChild(modal);
  }
  modal.classList.remove("hidden");
  modal.classList.add("flex");
  await window._refreshTelegramModal();
};

window._refreshTelegramModal = async function () {
  const body = document.getElementById("nx-tg-body");
  if (!body) return;
  const res = await fetch("/api/telegram/status");
  const st = await res.json();
  const esc = window.NX.esc;
  if (!res.ok) {
    const isAuth = res.status === 401;
    body.innerHTML = `
      <div class="p-gutter-md rounded-xl border ${isAuth ? "border-light-outline-variant bg-light-surface-container-low text-light-on-surface" : "border-light-error/30 bg-light-error-container text-light-on-error-container"} flex flex-col gap-2">
        <p class="font-title text-title-md">${esc(st.detail || "Could not load Telegram settings.")}</p>
        <p class="font-body text-body-sm opacity-90">
          ${isAuth
            ? 'Please sign in with an authorized teacher account first.'
            : 'Ask the administrator to add your teacher email to <code>TELEGRAM_ADMIN_EMAILS</code> in <code>.env</code> (comma-separated), then restart the server.'}
        </p>
        ${isAuth ? '<a href="/teacher/auth" class="w-fit mt-1 px-4 py-2 rounded-full bg-light-primary text-light-on-primary font-body text-label-sm">Sign in as Teacher</a>' : ''}
      </div>
    `;
    return;
  }

  body.innerHTML = `
    <div class="p-gutter-md rounded-md ${st.mtproto_connected ? "bg-success-container text-on-success-container" : "bg-warning-container text-on-warning-container"} flex flex-wrap items-center justify-between gap-2">
      <div class="font-body text-body-sm">
        ${st.mtproto_connected ? `<strong>MTProto Connected:</strong> ${esc(st.mtproto_user?.name || "")} (${esc(st.mtproto_user?.phone || "")})` : "Telegram Account: Not signed in yet"}
      </div>
      <span class="font-mono text-mono-sm uppercase">API ID: ${esc(st.api_id || "Unset")}</span>
    </div>

    <div class="p-gutter-md rounded-lg border border-light-outline-variant bg-light-surface-container-low flex flex-col gap-3">
      <div>
        <span class="font-mono text-mono-sm uppercase text-light-primary">TELEGRAM ACCOUNT · API ID</span>
        <h4 class="font-headline text-headline-sm">Phone + OTP Login</h4>
        <p class="font-body text-body-sm text-light-on-surface-variant">Uses your configured api_id &amp; api_hash for live test alerts.</p>
      </div>

      ${st.mtproto_connected ? `
        <label class="flex flex-col gap-1">
          <span class="font-label text-label-sm">Target Chat (Saved Messages = <code>me</code>, or @username / chat ID)</span>
          <div class="flex gap-2">
            <input id="tg-target-chat" value="${esc(st.target_chat || "me")}" class="flex-1 rounded-md border border-light-outline-variant px-3 py-1.5 font-mono text-mono-sm">
            <button type="button" onclick="window._tgSaveTarget()" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Save</button>
          </div>
        </label>
        <button type="button" onclick="window._tgLogoutMtproto()" class="px-3 py-1.5 rounded-md border border-light-outline-variant text-light-error font-label text-label-sm hover:bg-light-error-container">Disconnect Telegram Account</button>
      ` : `
        <div id="tg-step-phone" class="flex flex-col gap-2">
          <input id="tg-phone" type="tel" placeholder="+919876543210" class="rounded-md border border-light-outline-variant px-3 py-2 font-mono text-mono-md">
          <button type="button" onclick="window._tgSendCode()" class="py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Send Telegram Login Code</button>
        </div>
        <div id="tg-step-code" class="hidden flex-col gap-2">
          <input id="tg-otp" type="text" placeholder="5-digit Telegram code" class="rounded-md border border-light-outline-variant px-3 py-2 font-mono text-mono-md">
          <input id="tg-2fa" type="password" placeholder="2FA Cloud Password (only if enabled)" class="rounded-md border border-light-outline-variant px-3 py-2 font-body text-body-sm">
          <input id="tg-init-target" type="text" value="me" placeholder="Target chat (default: me)" class="rounded-md border border-light-outline-variant px-3 py-2 font-mono text-mono-sm">
          <button type="button" onclick="window._tgVerifyCode()" class="py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Verify &amp; Connect</button>
        </div>
      `}
    </div>

    <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-light-outline-variant">
      <span class="font-body text-body-sm text-light-on-surface-variant">Used automatically for Live Test alerts &amp; Teacher Password Reset OTPs.</span>
      <button type="button" onclick="window._tgSendTest()" class="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md hover:bg-light-primary-container">
        <span class="material-symbols-outlined text-body-md">send</span>
        <span>Send Test Alert</span>
      </button>
    </div>
  `;
};

window._tgSendCode = async function () {
  const phone = document.getElementById("tg-phone").value.trim();
  const res = await fetch("/api/telegram/mtproto/send-code", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || "Failed to send code", "error");
  window.NX.toast(data.message, "success");
  document.getElementById("tg-step-phone").classList.add("hidden");
  document.getElementById("tg-step-code").classList.remove("hidden");
  document.getElementById("tg-step-code").classList.add("flex");
};

window._tgVerifyCode = async function () {
  const res = await fetch("/api/telegram/mtproto/verify-code", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code: document.getElementById("tg-otp").value,
      password: document.getElementById("tg-2fa").value,
      target_chat: document.getElementById("tg-init-target").value,
    }),
  });
  const data = await res.json();
  if (data.needs_password) return window.NX.toast(data.error, "warning");
  if (!res.ok || !data.ok) return window.NX.toast(data.error || "Verification failed", "error");
  window.NX.toast("Telegram connected!", "success");
  await window._refreshTelegramModal();
};

window._tgSaveTarget = async function () {
  const res = await fetch("/api/telegram/target", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_chat: document.getElementById("tg-target-chat").value }),
  });
  const data = await res.json();
  if (data.ok) window.NX.toast("Target chat saved: " + data.target_chat, "success");
};

window._tgLogoutMtproto = async function () {
  await fetch("/api/telegram/mtproto/logout", { method: "POST" });
  window.NX.toast("Telegram disconnected.", "info");
  await window._refreshTelegramModal();
};

window._tgDetectChatId = async function () {
  const res = await fetch("/api/telegram/bot/detect-chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      bot_token: document.getElementById("tg-bot-token")?.value || "",
    }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || "Could not detect Chat ID", "error");
  window.NX.toast(`Detected & saved Chat ID: ${data.chat_id} (${data.label})`, "success");
  await window._refreshTelegramModal();
};

window._tgSaveBot = async function () {
  const res = await fetch("/api/telegram/bot/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      bot_token: document.getElementById("tg-bot-token").value,
      chat_id: document.getElementById("tg-bot-chat").value,
    }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || "Failed to save bot", "error");
  window.NX.toast(data.message, "success");
  await window._refreshTelegramModal();
};

window._tgSendTest = async function () {
  const res = await fetch("/api/telegram/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || "Test alert failed", "error");
  window.NX.toast("Test alert sent via " + data.channel + "!", "success");
};

window.toggleMobileNav = function () {
  const nav = document.getElementById("mobile-nav");
  const btn = document.getElementById("mobile-menu-toggle");
  if (!nav) return;
  const isHidden = nav.hasAttribute("hidden");
  if (isHidden) {
    nav.removeAttribute("hidden");
  } else {
    nav.setAttribute("hidden", "");
  }
  if (btn) btn.setAttribute("aria-expanded", String(isHidden));
};

window.openWalkthroughModal = function () {
  let modal = document.getElementById("nx-walkthrough-modal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "nx-walkthrough-modal";
    modal.className = "hidden fixed inset-0 z-50 bg-light-on-surface/60 backdrop-blur-sm items-center justify-center p-4";
    modal.innerHTML = `
      <div class="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl max-w-4xl w-full p-gutter-lg shadow-xl flex flex-col gap-gutter-md">
        <div class="flex items-center justify-between border-b border-light-outline-variant pb-gutter-sm">
          <div>
            <span class="font-mono text-mono-sm uppercase text-light-secondary">NEXUSCLASS AI · WALKTHROUGH</span>
            <h3 class="font-headline text-headline-md text-light-on-surface">A quick tour of your classroom</h3>
          </div>
          <button type="button" onclick="window.closeWalkthroughModal()" aria-label="Close walkthrough" class="w-9 h-9 rounded-md border border-light-outline-variant flex items-center justify-center hover:bg-light-surface-container-low">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <div class="aspect-video w-full rounded-lg overflow-hidden border border-light-outline-variant bg-light-surface-container">
          <iframe id="nx-walkthrough-iframe" class="w-full h-full" src="" title="Nexusclass AI walkthrough" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
  }
  const f = document.getElementById("nx-walkthrough-iframe");
  if (f) f.src = "https://www.youtube.com/embed/3TwQtB3KcM4?rel=0";
  modal.classList.remove("hidden");
  modal.classList.add("flex");
};

window.closeWalkthroughModal = function () {
  const modal = document.getElementById("nx-walkthrough-modal");
  const f = document.getElementById("nx-walkthrough-iframe");
  if (f) f.src = "";
  if (modal) {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  }
};

window.openFeedbackModal = function () {
  let modal = document.getElementById("nx-feedback-modal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "nx-feedback-modal";
    modal.className = "hidden fixed inset-0 z-50 bg-light-on-surface/60 backdrop-blur-sm items-center justify-center p-4";
    modal.innerHTML = `
      <div class="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl max-w-xl w-full max-h-[92vh] overflow-y-auto shadow-xl">
        <div class="flex items-center justify-between px-gutter-lg py-gutter-md border-b border-light-outline-variant">
          <div>
            <span class="font-mono text-mono-sm uppercase text-light-secondary">NEXUSCLASS AI · USER FEEDBACK</span>
            <h3 class="font-headline text-headline-md text-light-on-surface">Share your experience</h3>
          </div>
          <button type="button" onclick="window.closeFeedbackModal()" aria-label="Close feedback form" class="w-9 h-9 rounded-md border border-light-outline-variant flex items-center justify-center hover:bg-light-surface-container-low">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <form id="nx-feedback-form" class="p-gutter-lg flex flex-col gap-gutter-md">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
            <label class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-md text-light-on-surface">I am a</span>
              <select name="role" required class="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface">
                <option value="">Select role</option>
                <option value="student">Student</option>
                <option value="teacher">Teacher</option>
                <option value="administrator">Administrator</option>
                <option value="other">Other</option>
              </select>
            </label>
            <label class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-md text-light-on-surface">Feature</span>
              <select name="feature" required class="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface">
                <option value="">Select feature</option>
                <option value="dashboard">Dashboard</option>
                <option value="ai-studio">AI Learning Studio</option>
                <option value="attendance">Attendance</option>
                <option value="examspace">ExamSpace</option>
                <option value="assessments">Assessments</option>
                <option value="notifications">Telegram Alerts</option>
                <option value="other">Other</option>
              </select>
            </label>
          </div>
          <fieldset class="flex flex-col gap-gutter-sm">
            <legend class="font-label text-label-md text-light-on-surface">Overall experience</legend>
            <div id="nx-feedback-rating" class="flex items-center gap-gutter-xs" role="radiogroup" aria-label="Overall experience rating">
              ${[1,2,3,4,5].map((rating) => `
                <label class="cursor-pointer">
                  <input class="sr-only" type="radio" name="rating" value="${rating}" required>
                  <button type="button" data-rating="${rating}" aria-label="${rating} out of 5" class="nx-feedback-star w-10 h-10 rounded-md border border-light-outline-variant flex items-center justify-center text-light-on-surface-variant hover:border-light-primary hover:text-light-primary">
                    <span class="material-symbols-outlined">star</span>
                  </button>
                </label>
              `).join("")}
            </div>
          </fieldset>
          <label class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-md text-light-on-surface">Comments</span>
            <textarea name="comments" required minlength="10" maxlength="2000" rows="5" placeholder="Tell us what worked well or what should improve..." class="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface resize-y"></textarea>
          </label>
          <label class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-md text-light-on-surface">Email <span class="text-light-on-surface-variant">(optional)</span></span>
            <input name="email" type="email" placeholder="you@example.com" class="rounded-md border border-light-outline-variant bg-light-surface-container-lowest px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface">
          </label>
          <button type="submit" class="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change ease-state-change">
            <span class="material-symbols-outlined text-title-md" aria-hidden="true">send</span>
            <span class="font-label text-label-lg">Submit Feedback</span>
          </button>
        </form>
      </div>
    `;
    document.body.appendChild(modal);

    const form = document.getElementById("nx-feedback-form");
    const ratingButtons = modal.querySelectorAll("[data-rating]");
    ratingButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const rating = Number(button.dataset.rating);
        const radio = modal.querySelector(`input[name="rating"][value="${rating}"]`);
        if (radio) radio.checked = true;
        ratingButtons.forEach((item) => {
          const active = Number(item.dataset.rating) <= rating;
          item.classList.toggle("bg-light-primary", active);
          item.classList.toggle("text-light-on-primary", active);
          item.classList.toggle("border-light-primary", active);
          item.classList.toggle("text-light-on-surface-variant", !active);
        });
      });
    });

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      window.closeFeedbackModal();
      window.NX.toast("Thanks for sharing your feedback.", "success");
      form.reset();
      ratingButtons.forEach((item) => item.classList.remove("bg-light-primary", "text-light-on-primary", "border-light-primary"));
    });
  }
  modal.classList.remove("hidden");
  modal.classList.add("flex");
};

window.closeFeedbackModal = function () {
  const modal = document.getElementById("nx-feedback-modal");
  if (modal) {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  }
};

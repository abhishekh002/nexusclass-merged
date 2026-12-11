(() => {
  const form = document.getElementById("teacher-registration-form");
  const feedback = document.getElementById("teacher-registration-message");
  const continueLink = document.getElementById("teacher-registration-continue");
  const submit = form.querySelector("button[type=submit]");

  const emailInput = document.getElementById("teacher-registration-email");
  const emailBadge = document.getElementById("teacher-email-badge");
  const sendOtpBtn = document.getElementById("teacher-send-otp-btn");
  const otpBox = document.getElementById("teacher-otp-box");
  const otpInput = document.getElementById("teacher-otp-input");
  const verifyOtpBtn = document.getElementById("teacher-verify-otp-btn");
  const resendOtpBtn = document.getElementById("teacher-resend-otp-btn");
  const countdownEl = document.getElementById("teacher-otp-countdown");

  let verifiedEmail = "";
  let resendAt = 0;
  let resendTimer = null;
  let otpBusy = false;

  function showMessage(message, kind = "error") {
    feedback.textContent = message;
    feedback.dataset.kind = kind;
    feedback.hidden = false;
    feedback.focus();
  }

  function setBadgeState(state, text) {
    emailBadge.dataset.state = state;
    emailBadge.textContent = text;
  }

  function updateOtpControls() {
    const remaining = Math.max(0, Math.ceil((resendAt - Date.now()) / 1000));
    const clock = Math.floor(remaining / 60) + ":" + String(remaining % 60).padStart(2, "0");
    countdownEl.textContent = remaining ? `Resend in ${clock}` : "";
    resendOtpBtn.disabled = otpBusy || remaining > 0;
    sendOtpBtn.disabled = otpBusy || Boolean(verifiedEmail && verifiedEmail === emailInput.value.trim().toLowerCase());
    verifyOtpBtn.disabled = otpBusy;
    if (remaining === 0 && resendTimer !== null) {
      clearInterval(resendTimer);
      resendTimer = null;
    }
  }

  function startCooldown(seconds) {
    if (resendTimer !== null) clearInterval(resendTimer);
    resendAt = Date.now() + seconds * 1000;
    resendTimer = seconds > 0 ? setInterval(updateOtpControls, 250) : null;
    updateOtpControls();
  }

  emailInput.addEventListener("input", () => {
    const current = emailInput.value.trim().toLowerCase();
    if (verifiedEmail && current !== verifiedEmail) {
      verifiedEmail = "";
      setBadgeState("unverified", "Unverified");
      sendOtpBtn.textContent = "Verify Email";
      otpBox.hidden = true;
      otpInput.value = "";
      startCooldown(0);
    }
    updateOtpControls();
  });

  async function requestEmailOtp() {
    if (otpBusy) return;
    const email = emailInput.value.trim();
    if (!email || !emailInput.checkValidity()) {
      showMessage("Enter a valid institutional email address first.");
      emailInput.focus();
      return;
    }
    feedback.hidden = true;
    otpBusy = true;
    updateOtpControls();
    const prevLabel = sendOtpBtn.textContent;
    sendOtpBtn.textContent = "Sending OTP...";

    const fd = new FormData();
    fd.append("email", email);
    try {
      const response = await fetch("/api/auth/teacher/register/send-otp", { method: "POST", body: fd });
      const result = await response.json();
      if (response.status === 429 && Number.isFinite(result.retry_after_seconds)) {
        otpBox.hidden = false;
        startCooldown(result.retry_after_seconds);
        showMessage("A verification code was already sent. Check your inbox or wait to resend.");
        otpInput.focus();
        return;
      }
      if (!response.ok || !result.ok) {
        showMessage(result.error || "Could not send verification OTP. Try again.");
        sendOtpBtn.textContent = prevLabel;
        return;
      }
      otpBox.hidden = false;
      setBadgeState("sent", "Code Sent");
      sendOtpBtn.textContent = "OTP Sent";
      startCooldown(result.resend_after_seconds || 60);
      const warn = result.warning ? " " + result.warning : "";
      showMessage((result.message || "6-digit verification code sent.") + warn, "success");
      otpInput.focus();
    } catch {
      sendOtpBtn.textContent = prevLabel;
      showMessage("Could not reach Nexusclass to send the OTP. Check your connection.");
    } finally {
      otpBusy = false;
      updateOtpControls();
    }
  }

  async function verifyEmailOtp() {
    if (otpBusy) return;
    const email = emailInput.value.trim().toLowerCase();
    const code = otpInput.value.trim();
    if (!/^\d{6}$/.test(code)) {
      showMessage("Enter the 6-digit verification code sent to your email.");
      otpInput.focus();
      return;
    }
    feedback.hidden = true;
    otpBusy = true;
    updateOtpControls();

    const fd = new FormData();
    fd.append("email", email);
    fd.append("code", code);
    try {
      const response = await fetch("/api/auth/teacher/register/verify-otp", { method: "POST", body: fd });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        showMessage(result.error || "Invalid verification code.");
        return;
      }
      verifiedEmail = email;
      setBadgeState("verified", "Verified ✓");
      sendOtpBtn.textContent = "Verified ✓";
      otpBox.hidden = true;
      startCooldown(0);
      showMessage(result.message || "Email verified! Complete your registration below.", "success");
    } catch {
      showMessage("Could not verify OTP. Check your connection and try again.");
    } finally {
      otpBusy = false;
      updateOtpControls();
    }
  }

  sendOtpBtn.addEventListener("click", requestEmailOtp);
  resendOtpBtn.addEventListener("click", requestEmailOtp);
  verifyOtpBtn.addEventListener("click", verifyEmailOtp);

  form.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.dataset.passwordToggle);
    const label = input.name === "confirm_password" ? "password confirmation" : "password";
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", (show ? "Hide " : "Show ") + label);
      button.textContent = show ? "Hide" : "Show";
    });
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    feedback.hidden = true;
    const currentEmail = emailInput.value.trim().toLowerCase();
    if (!verifiedEmail || verifiedEmail !== currentEmail) {
      showMessage("Please verify your institutional email with the 6-digit OTP first.");
      if (otpBox.hidden) {
        sendOtpBtn.focus();
      } else {
        otpInput.focus();
      }
      return;
    }
    const fields = new FormData(form);
    if (fields.get("password") !== fields.get("confirm_password")) {
      showMessage("The passwords do not match.");
      return;
    }
    submit.disabled = true;
    try {
      const response = await fetch(form.action, { method: "POST", body: fields });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        showMessage(result.error || "Could not create your teacher account. Try again.");
        return;
      }
      form.reset();
      form.hidden = true;
      continueLink.hidden = false;
      const warning = result.warning ? " " + result.warning : "";
      showMessage((result.message || "Account created. You can now sign in.") + warning, "success");
    } catch {
      showMessage("Could not reach Nexusclass. Check your connection and try again.");
    } finally {
      submit.disabled = false;
    }
  });
})();

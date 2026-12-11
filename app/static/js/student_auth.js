(() => {
  const byId = (id) => document.getElementById(id);
  const form = byId("student-auth-form");
  const registering = form.getAttribute("action").endsWith("/register");
  const alert = byId("student-auth-alert");
  const video = byId("bio-video");
  const image = byId("bio-preview");
  const viewport = byId("face-viewport");
  const status = byId("face-status");
  const camera = byId("capture-face-btn");
  const cameraLabel = byId("capture-face-label");
  const picker = byId("face-file-input");
  const record = byId("record-voice-btn");
  const submit = form.querySelector("button[type=submit]");

  let stream = null;
  let photo = null;
  let voice = null;
  let recorder = null;

  function showError(message) {
    alert.textContent = message;
    alert.hidden = false;
    alert.focus();
  }

  function closeCamera() {
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    video.srcObject = null;
    video.hidden = true;
  }

  function setPhoto(blob) {
    if (!blob?.size) throw new Error("Empty photo");
    photo = blob;
    closeCamera();
    if (image.src.startsWith("blob:")) URL.revokeObjectURL(image.src);
    image.src = URL.createObjectURL(blob);
    image.hidden = false;
    viewport.hidden = false;
    status.textContent = "Photo ready";
    cameraLabel.textContent = "Retake photo";
    alert.hidden = true;
  }

  camera.addEventListener("click", async () => {
    camera.disabled = true;
    try {
      if (stream) {
        setPhoto(await window.NX.captureVideoFrame(video));
      } else {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } });
        video.srcObject = stream;
        image.hidden = true;
        viewport.hidden = false;
        video.hidden = false;
        await video.play();
        status.textContent = "Camera live";
        cameraLabel.textContent = "Take photo";
        alert.hidden = true;
      }
    } catch {
      closeCamera();
      image.hidden = !photo;
      viewport.hidden = !photo;
      status.textContent = photo ? "Photo ready" : "Photo required";
      cameraLabel.textContent = photo ? "Retake photo" : "Capture Face ID";
      showError("Could not capture a photo. Try the camera again or upload a photo.");
    } finally {
      camera.disabled = false;
    }
  });

  byId("upload-face-btn").addEventListener("click", () => picker.click());
  picker.addEventListener("change", () => {
    const file = picker.files[0];
    if (file?.size) setPhoto(file);
  });

  if (record) {
    record.addEventListener("click", async () => {
      const label = byId("voice-btn-label");
      const voiceStatus = byId("voice-status-text");
      record.disabled = true;
      try {
        recorder ??= window.NX.createWavRecorder();
        if (recorder.isRecording()) {
          const sample = await recorder.stop();
          if (sample.size <= 44) throw new Error("Empty audio");
          voice = sample;
          const audio = byId("voice-audio-preview");
          if (audio.src.startsWith("blob:")) URL.revokeObjectURL(audio.src);
          audio.src = URL.createObjectURL(voice);
          audio.hidden = false;
          label.textContent = "Record again";
          voiceStatus.textContent = "Voiceprint ready";
        } else {
          await recorder.start();
          label.textContent = "Stop recording";
          voiceStatus.textContent = "Recording";
        }
        alert.hidden = true;
      } catch {
        label.textContent = voice ? "Record again" : "Record voiceprint";
        voiceStatus.textContent = voice ? "Voiceprint ready" : "Optional";
        showError("Could not record a voiceprint. You can continue with just your photo.");
      } finally {
        record.disabled = false;
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled || camera.disabled) return;
    if (record?.disabled || recorder?.isRecording()) {
      showError("Finish your voice recording before continuing.");
      return;
    }
    submit.disabled = true;
    try {
      if (stream) setPhoto(await window.NX.captureVideoFrame(video));
      if (!photo) {
        showError("Capture a Face ID photo or upload one before continuing.");
        return;
      }
      alert.hidden = true;
      const fields = new FormData(form);
      fields.set(registering ? "face_image" : "image", photo, photo.name || "face.jpg");
      if (registering && voice) fields.set("voice_audio", voice, "voice.wav");
      const response = await fetch(form.action, { method: "POST", body: fields });
      const result = await response.json();
      if (response.ok && result.ok) {
        window.location.assign(result.redirect || "/student");
      } else {
        showError(result.error || (registering ? "Registration failed. Try again." : "Face not recognized."));
      }
    } catch {
      showError("Could not finish Face ID. Check your camera or connection and try again.");
    } finally {
      submit.disabled = false;
    }
  });

  window.addEventListener("pagehide", () => {
    closeCamera();
    if (recorder?.isRecording()) recorder.stop().catch(() => {});
  });
})();

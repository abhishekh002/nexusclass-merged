/* Teacher Workspace controller for Nexusclass AI */

let T_STATE = {
  teacher: null,
  subjects: [],
  notes: [],
  attendance_logs: [],
  live_tests: [],
  assessments: [],
  stagedPhotos: [],
  lastReviewedAttendance: null,
  draftQuestions: [],
};

function switchTeacherTab(tabKey) {
  const tabs = ['attendance', 'subjects', 'records', 'livetests', 'notes', 'studio'];
  tabs.forEach((k) => {
    const panel = document.getElementById('tpanel-' + k);
    const nav = document.getElementById('tnav-' + k);
    if (!panel || !nav) return;
    if (k === tabKey) {
      panel.classList.remove('hidden');
      if (k !== 'attendance') panel.classList.add('flex');
      nav.classList.add('bg-light-primary', 'text-light-on-primary');
      nav.classList.remove('text-light-on-surface-variant', 'hover:bg-light-surface-container');
    } else {
      panel.classList.add('hidden');
      panel.classList.remove('flex');
      nav.classList.remove('bg-light-primary', 'text-light-on-primary');
      nav.classList.add('text-light-on-surface-variant', 'hover:bg-light-surface-container');
    }
  });
}

function openModal(kicker, title, html) {
  document.getElementById('nx-modal-kicker').textContent = kicker;
  document.getElementById('nx-modal-title').textContent = title;
  const body = document.getElementById('nx-modal-body');
  body.innerHTML = html;
  const m = document.getElementById('nx-modal');
  m.classList.remove('hidden');
  m.classList.add('flex');
}

function closeModal() {
  const m = document.getElementById('nx-modal');
  m.classList.add('hidden');
  m.classList.remove('flex');
  if (window._activeModalStream) {
    window._activeModalStream.getTracks().forEach((t) => t.stop());
    window._activeModalStream = null;
  }
}

async function logoutTeacher() {
  await fetch('/api/auth/logout', { method: 'POST' });
  window.location.href = '/';
}

async function loadTeacherDashboard() {
  try {
    const res = await fetch('/api/teacher/dashboard');
    if (res.status === 401) { window.location.href = '/teacher/auth'; return; }
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Failed to load dashboard');
    T_STATE.teacher = data.teacher;
    T_STATE.subjects = data.subjects || [];
    T_STATE.notes = data.notes || [];
    T_STATE.attendance_logs = data.attendance_logs || [];
    T_STATE.live_tests = data.live_tests || [];
    T_STATE.assessments = data.assessments || [];
    renderAllTeacherSections();
  } catch (err) {
    window.NX.toast(err.message || 'Could not load dashboard', 'error');
  }
}

function renderAllTeacherSections() {
  // Subject dropdowns
  const attSel = document.getElementById('att-subject-select');
  const recSel = document.getElementById('records-subject-filter');
  if (T_STATE.subjects.length === 0) {
    attSel.innerHTML = '<option value="">No subjects yet — create one first</option>';
  } else {
    attSel.innerHTML = T_STATE.subjects.map((s) =>
      `<option value="${window.NX.esc(s.subject_id)}">${window.NX.esc(s.name)} - ${window.NX.esc(s.subject_code)} (Section ${window.NX.esc(s.section)})</option>`
    ).join('');
  }
  recSel.innerHTML = '<option value="">All subjects</option>' + T_STATE.subjects.map((s) =>
    `<option value="${window.NX.esc(s.subject_id)}">${window.NX.esc(s.name)} (${window.NX.esc(s.subject_code)})</option>`
  ).join('');
  updateAttendanceSubjectBadge();

  document.getElementById('teacher-assessments-count').textContent = `${T_STATE.assessments.length} published`;
  const ltCountEl = document.getElementById('teacher-livetests-count');
  if (ltCountEl) ltCountEl.textContent = `${T_STATE.live_tests.length} Active`;

  // Next Live Test Spotlight
  const nextBox = document.getElementById('teacher-next-test-card');
  if (T_STATE.live_tests.length > 0) {
    const t = T_STATE.live_tests[0];
    nextBox.innerHTML = `
      <span>Title: ${window.NX.esc(t.title)}</span>
      <span>Schedule: ${window.NX.esc(t.start_local || '')} (${t.duration_minutes} min)</span>
      <span>Topics: ${window.NX.esc((t.topics || []).join(', '))}</span>
    `;
  } else {
    nextBox.innerHTML = '<span>No live tests scheduled yet. Publish one to notify students.</span>';
  }

  renderTeacherSubjects();
  renderAttendanceRecords();
  renderTeacherLiveTests();
  renderTeacherNotes();
}

function updateAttendanceSubjectBadge() {
  const sid = document.getElementById('att-subject-select').value;
  const subj = T_STATE.subjects.find((s) => String(s.subject_id) === String(sid));
  document.getElementById('att-enrolled-badge').textContent = `${subj ? subj.total_students : 0} enrolled`;
}

// --- Attendance Photos & Camera ---
function stageAttendancePhotos(fileList) {
  for (const f of fileList) {
    T_STATE.stagedPhotos.push({ file: f, url: URL.createObjectURL(f) });
  }
  renderStagedPhotos();
}

function clearStagedPhotos() {
  T_STATE.stagedPhotos = [];
  document.getElementById('att-photo-input').value = '';
  renderStagedPhotos();
}

function renderStagedPhotos() {
  const grid = document.getElementById('att-staged-grid');
  const clearBtn = document.getElementById('att-clear-photos-btn');
  if (T_STATE.stagedPhotos.length === 0) {
    grid.classList.add('hidden');
    clearBtn.classList.add('hidden');
    grid.innerHTML = '';
    return;
  }
  grid.classList.remove('hidden');
  clearBtn.classList.remove('hidden');
  grid.innerHTML = T_STATE.stagedPhotos.map((p, idx) => `
    <div class="relative rounded-md overflow-hidden border border-light-outline-variant bg-white aspect-video">
      <img src="${p.url}" alt="Photo ${idx + 1}" class="w-full h-full object-cover">
      <span class="absolute bottom-1 left-1 px-1.5 py-0.5 rounded bg-slate-900/75 text-white font-mono text-[10px]">Angle ${idx + 1}</span>
    </div>
  `).join('');
}

async function openClassroomCameraModal() {
  openModal('SMART ATTENDANCE · LIVE CAMERA', 'Capture Classroom Angles', `
    <div class="flex flex-col gap-3">
      <div class="rounded-lg overflow-hidden bg-slate-900 aspect-video">
        <video id="cls-cam-video" autoplay playsinline muted class="w-full h-full object-cover"></video>
      </div>
      <div class="flex justify-between items-center">
        <span id="cls-cam-count" class="font-mono text-mono-sm text-light-on-surface-variant">${T_STATE.stagedPhotos.length} photo(s) staged</span>
        <div class="flex gap-2">
          <button type="button" onclick="captureClassroomFrame()" class="px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Capture Angle</button>
          <button type="button" onclick="closeModal()" class="px-4 py-2 rounded-md border border-light-outline-variant font-label text-label-md">Done</button>
        </div>
      </div>
    </div>
  `);
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true });
    window._activeModalStream = stream;
    document.getElementById('cls-cam-video').srcObject = stream;
  } catch (err) {
    window.NX.toast('Camera permission denied.', 'error');
  }
}

async function captureClassroomFrame() {
  const vid = document.getElementById('cls-cam-video');
  const blob = await window.NX.captureVideoFrame(vid);
  const f = new File([blob], `camera_${Date.now()}.jpg`, { type: 'image/jpeg' });
  T_STATE.stagedPhotos.push({ file: f, url: URL.createObjectURL(blob) });
  renderStagedPhotos();
  document.getElementById('cls-cam-count').textContent = `${T_STATE.stagedPhotos.length} photo(s) staged`;
  window.NX.toast('Captured angle!', 'success');
}

async function runFaceAttendance() {
  const sid = document.getElementById('att-subject-select').value;
  if (!sid) return window.NX.toast('Create and select a subject first.', 'warning');
  if (T_STATE.stagedPhotos.length === 0) return window.NX.toast('Add classroom photos or capture via Live Camera first.', 'warning');

  const btn = document.getElementById('btn-run-face-att');
  btn.disabled = true;
  btn.querySelector('span:last-child').textContent = 'Analyzing faces...';
  const fd = new FormData();
  fd.append('subject_id', sid);
  T_STATE.stagedPhotos.forEach((p, idx) => fd.append('photos', p.file, p.file.name || `photo_${idx}.jpg`));

  try {
    const res = await fetch('/api/teacher/attendance/face', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Face analysis failed.', 'error');
    renderAttendanceReview(data);
  } catch (err) {
    window.NX.toast('Network error analyzing faces.', 'error');
  } finally {
    btn.disabled = false;
    btn.querySelector('span:last-child').textContent = 'Run Face Analysis';
  }
}

function renderAttendanceReview(data) {
  T_STATE.lastReviewedAttendance = { subject_id: data.subject_id, results: data.results };
  document.getElementById('att-review-box').classList.remove('hidden');
  document.getElementById('att-review-summary').textContent =
    `${data.present_count} / ${data.total_enrolled} Present (${data.faces_detected || 0} faces detected)`;
  const rows = document.getElementById('att-review-rows');
  rows.innerHTML = data.results.map((r, idx) => `
    <label class="flex items-center justify-between p-2.5 rounded-md bg-light-surface-container-lowest border border-light-outline-variant cursor-pointer">
      <div>
        <div class="font-title text-title-md text-light-on-surface">${window.NX.esc(r.name)}</div>
        <div class="font-mono text-mono-sm text-light-on-surface-variant">Reg. ${window.NX.esc(r.registration_number || 'N/A')}</div>
      </div>
      <div class="flex items-center gap-2">
        <input type="checkbox" ${r.is_present ? 'checked' : ''} onchange="T_STATE.lastReviewedAttendance.results[${idx}].is_present = this.checked" class="rounded text-light-primary focus:ring-light-primary">
        <span class="font-label text-label-sm ${r.is_present ? 'text-success' : 'text-light-on-surface-variant'}">${r.is_present ? 'Present' : 'Absent'}</span>
      </div>
    </label>
  `).join('');
}

async function saveReviewedAttendance() {
  if (!T_STATE.lastReviewedAttendance) return;
  const res = await fetch('/api/teacher/attendance/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      subject_id: T_STATE.lastReviewedAttendance.subject_id,
      records: T_STATE.lastReviewedAttendance.results,
    }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not save attendance.', 'error');
  window.NX.toast(`Saved ${data.saved} attendance record(s)!`, 'success');
  document.getElementById('att-review-box').classList.add('hidden');
  clearStagedPhotos();
  loadTeacherDashboard();
}

// --- Voice Attendance Modal ---
let voiceAttRecorder = null;
let voiceAttBlob = null;

function openVoiceAttendanceModal() {
  const sid = document.getElementById('att-subject-select').value;
  if (!sid) return window.NX.toast('Select a subject first.', 'warning');
  voiceAttBlob = null;
  voiceAttRecorder = window.NX.createWavRecorder();
  openModal('HANDS-FREE CHECK-IN', 'Voice Roll Call Attendance', `
    <p class="font-body text-body-sm text-light-on-surface-variant">Ask students to say "I am present" with a short pause between names, or upload an audio recording.</p>
    <div class="flex flex-wrap items-center gap-3">
      <button id="va-rec-btn" type="button" onclick="toggleVoiceAttRecord()" class="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">
        <span class="material-symbols-outlined">mic</span>
        <span id="va-rec-lbl">Start Recording</span>
      </button>
      <label class="cursor-pointer inline-flex items-center gap-2 px-4 py-2 rounded-md border border-light-outline-variant font-label text-label-md">
        <span class="material-symbols-outlined">upload_file</span>
        <span>Upload Audio</span>
        <input type="file" accept="audio/*" class="hidden" onchange="voiceAttBlob = this.files[0]; document.getElementById('va-status').textContent = 'Ready: ' + this.files[0].name;">
      </label>
    </div>
    <p id="va-status" class="font-mono text-mono-sm text-light-on-surface-variant">No audio recorded yet.</p>
    <button id="va-analyze-btn" type="button" onclick="analyzeVoiceAttendance('${window.NX.esc(sid)}')" class="w-full py-2.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-md">Analyze Voice Attendance</button>
  `);
}

async function toggleVoiceAttRecord() {
  if (!voiceAttRecorder.isRecording()) {
    await voiceAttRecorder.start();
    document.getElementById('va-rec-lbl').textContent = 'Stop Recording';
    document.getElementById('va-status').textContent = 'Recording classroom audio...';
  } else {
    voiceAttBlob = await voiceAttRecorder.stop();
    document.getElementById('va-rec-lbl').textContent = 'Re-record';
    document.getElementById('va-status').textContent = `Audio ready (${Math.round(voiceAttBlob.size / 1024)} KB)`;
  }
}

async function analyzeVoiceAttendance(sid) {
  if (!voiceAttBlob) return window.NX.toast('Record or upload audio first.', 'warning');
  const btn = document.getElementById('va-analyze-btn');
  btn.disabled = true;
  btn.textContent = 'Matching voiceprints...';
  const fd = new FormData();
  fd.append('subject_id', sid);
  fd.append('audio', voiceAttBlob, 'rollcall.wav');
  try {
    const res = await fetch('/api/teacher/attendance/voice', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Voice analysis failed.', 'error');
    closeModal();
    renderAttendanceReview({ subject_id: sid, results: data.results, present_count: data.present_count, total_enrolled: data.total_enrolled, faces_detected: `${data.present_count} voices` });
  } finally {
    btn.disabled = false;
    btn.textContent = 'Analyze Voice Attendance';
  }
}

// --- Subjects ---
function renderTeacherSubjects() {
  const grid = document.getElementById('teacher-subjects-grid');
  if (T_STATE.subjects.length === 0) {
    grid.innerHTML = '<div class="col-span-2 p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No subjects created yet. Click <strong>Create New Subject</strong> above.</div>';
    return;
  }
  grid.innerHTML = T_STATE.subjects.map((s) => `
    <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col justify-between gap-gutter-md shadow-sm">
      <div class="flex flex-col gap-1">
        <span class="font-mono text-mono-sm text-light-primary tabular-nums">CODE ${window.NX.esc(s.subject_code)} · SECTION ${window.NX.esc(s.section)} · ${s.total_students} STUDENTS</span>
        <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(s.name)}</h3>
        <p class="font-body text-body-sm text-light-on-surface-variant">${s.total_attendance_records} logged attendance entries</p>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-light-outline-variant">
        <button type="button" onclick="openShareSubjectModal('${window.NX.esc(s.subject_id)}', '${window.NX.esc(s.name)}', '${window.NX.esc(s.subject_code)}')" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-label text-label-md hover:bg-light-surface-container">
          <span class="material-symbols-outlined text-body-md text-light-primary">qr_code_2</span>
          <span>Share Link &amp; QR</span>
        </button>
        <button type="button" onclick="deleteSubject('${window.NX.esc(s.subject_id)}', '${window.NX.esc(s.name)}')" class="font-label text-label-sm text-light-error hover:underline">Delete</button>
      </div>
    </article>
  `).join('');
}

function openCreateSubjectModal() {
  openModal('CLASS SETUP', 'Create New Subject', `
    <form onsubmit="submitCreateSubject(event)" class="flex flex-col gap-3">
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Subject Code *</span>
        <input id="new-sub-code" required placeholder="#702EA" class="rounded-md border border-light-outline-variant px-3 py-2 font-mono text-mono-md">
      </label>
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Subject Name *</span>
        <input id="new-sub-name" required placeholder="Data Science & Artificial Intelligence" class="rounded-md border border-light-outline-variant px-3 py-2 font-body text-body-md">
      </label>
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Section *</span>
        <input id="new-sub-sec" required placeholder="A" class="rounded-md border border-light-outline-variant px-3 py-2 font-body text-body-md">
      </label>
      <button type="submit" class="py-2.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Create Subject</button>
    </form>
  `);
}

async function submitCreateSubject(e) {
  e.preventDefault();
  const fd = new FormData();
  fd.append('subject_code', document.getElementById('new-sub-code').value);
  fd.append('name', document.getElementById('new-sub-name').value);
  fd.append('section', document.getElementById('new-sub-sec').value);
  const res = await fetch('/api/teacher/subjects', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not create subject.', 'error');
  closeModal();
  window.NX.toast('Subject created!', 'success');
  loadTeacherDashboard();
}

function openShareSubjectModal(id, name, code) {
  const joinUrl = `${window.location.origin}/?join-code=${encodeURIComponent(code)}`;
  openModal('CLASS INVITATION', name, `
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">
      <div class="flex flex-col gap-3">
        <div>
          <span class="font-mono text-mono-sm uppercase text-light-secondary">JOIN CODE</span>
          <div class="text-2xl font-mono font-bold text-light-primary">${window.NX.esc(code)}</div>
        </div>
        <div>
          <span class="font-mono text-mono-sm uppercase text-light-secondary">INVITE LINK</span>
          <input type="text" readonly value="${window.NX.esc(joinUrl)}" onclick="this.select()" class="w-full mt-1 rounded-md border border-light-outline-variant bg-light-surface-container-low px-3 py-2 font-mono text-mono-sm">
        </div>
        <button type="button" onclick="navigator.clipboard.writeText('${window.NX.esc(joinUrl)}'); window.NX.toast('Invite link copied!', 'success')" class="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">
          <span class="material-symbols-outlined text-body-md">content_copy</span>
          <span>Copy Link</span>
        </button>
      </div>
      <div class="flex flex-col items-center justify-center p-4 rounded-lg border border-light-outline-variant bg-white">
        <img src="/api/teacher/subjects/${encodeURIComponent(id)}/qr" alt="QR Code" class="w-48 h-48 object-contain">
        <span class="font-body text-body-sm text-light-on-surface-variant mt-2">Scan to join class</span>
      </div>
    </div>
  `);
}

async function deleteSubject(id, name) {
  if (!confirm(`Delete "${name}"? This also deletes its enrollments and attendance logs.`)) return;
  const res = await fetch(`/api/teacher/subjects/${encodeURIComponent(id)}`, { method: 'DELETE' });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not delete subject.', 'error');
  window.NX.toast('Subject deleted.', 'success');
  loadTeacherDashboard();
}

// --- Attendance Records ---
function renderAttendanceRecords() {
  const filterId = document.getElementById('records-subject-filter').value;
  document.getElementById('records-export-link').href = filterId
    ? `/api/teacher/attendance/export.csv?subject_id=${encodeURIComponent(filterId)}`
    : '/api/teacher/attendance/export.csv';

  const tbody = document.getElementById('attendance-records-tbody');
  const filtered = T_STATE.attendance_logs.filter((row) => {
    if (!filterId) return true;
    const subj = row.subjects || {};
    return String(subj.subject_id) === String(filterId);
  });

  if (filtered.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="px-4 py-6 text-center text-light-on-surface-variant">No attendance records logged yet.</td></tr>';
    return;
  }
  tbody.innerHTML = filtered.slice(0, 200).map((row) => {
    const subj = row.subjects || {};
    const stud = row.students || {};
    const dt = row.logged_at ? new Date(row.logged_at).toLocaleString() : '';
    return `
      <tr>
        <td class="px-4 py-3 font-mono text-mono-sm">${window.NX.esc(dt)}</td>
        <td class="px-4 py-3">${window.NX.esc(subj.name || '')} <span class="text-light-on-surface-variant">(${window.NX.esc(subj.subject_code || '')})</span></td>
        <td class="px-4 py-3 font-bold">${window.NX.esc(stud.name || 'Student')}</td>
        <td class="px-4 py-3 font-mono text-mono-sm">${window.NX.esc(stud.registration_number || '')}</td>
        <td class="px-4 py-3">
          <span class="px-2 py-0.5 rounded-full font-label text-label-sm ${row.is_present ? 'bg-success-container text-on-success-container' : 'bg-light-error-container text-light-on-error-container'}">
            ${row.is_present ? 'Present' : 'Absent'}
          </span>
        </td>
      </tr>
    `;
  }).join('');
}

// --- Course Notes & Blackboard Digitizer ---
function renderTeacherNotes() {
  const container = document.getElementById('teacher-notes-list');
  if (T_STATE.notes.length === 0) {
    container.innerHTML = '<div class="p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No course notes yet. Upload a file or use the Blackboard Digitizer.</div>';
    return;
  }
  container.innerHTML = T_STATE.notes.map((n) => `
    <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col md:flex-row md:items-center justify-between gap-gutter-md shadow-sm">
      <div class="flex flex-col gap-1 flex-1 min-w-0">
        <span class="font-mono text-mono-sm uppercase text-light-secondary">${window.NX.esc(n.subject_name)} · ${window.NX.esc(n.created_at || '')} · ${n.file_size_kb || 0} KB</span>
        <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(n.title)}</h3>
        ${n.description ? `<p class="font-body text-body-sm text-light-on-surface-variant line-clamp-2">${window.NX.esc(n.description)}</p>` : ''}
      </div>
      <div class="flex flex-wrap items-center gap-2 shrink-0">
        <button type="button" onclick="openNoteAssessmentsModal('${window.NX.esc(n.id)}', '${window.NX.esc(n.title)}')" class="px-3 py-1.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-label text-label-sm hover:bg-light-surface-container">Assessments</button>
        <button type="button" onclick="openCreateLiveTestModal('${window.NX.esc(n.id)}', '${window.NX.esc(n.subject_id)}')" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm hover:bg-light-primary-container">Live Test</button>
        ${n.file_path ? `<a href="/api/teacher/notes/${encodeURIComponent(n.id)}/download" class="px-3 py-1.5 rounded-md border border-light-outline-variant font-label text-label-sm">Download</a>` : ''}
        <button type="button" onclick="deleteTeacherNote('${window.NX.esc(n.id)}')" class="px-3 py-1.5 rounded-md border border-light-outline-variant text-light-error font-label text-label-sm hover:bg-light-error-container">Delete</button>
      </div>
    </article>
  `).join('');
}

function openUploadNoteModal() {
  if (T_STATE.subjects.length === 0) return window.NX.toast('Create a subject first.', 'warning');
  const opts = T_STATE.subjects.map((s) => `<option value="${window.NX.esc(s.subject_id)}">${window.NX.esc(s.name)} (${window.NX.esc(s.subject_code)})</option>`).join('');
  openModal('COURSE MATERIAL', 'Upload Course Notes', `
    <form onsubmit="submitUploadNote(event)" class="flex flex-col gap-3">
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Subject *</span>
        <select id="un-subject" class="rounded-md border border-light-outline-variant px-3 py-2">${opts}</select>
      </label>
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Note Title *</span>
        <input id="un-title" required placeholder="Lecture 5: Op-Amp Active Filters" class="rounded-md border border-light-outline-variant px-3 py-2">
      </label>
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Summary / Markdown Notes</span>
        <textarea id="un-desc" rows="4" placeholder="Key takeaways or Markdown notes..." class="rounded-md border border-light-outline-variant px-3 py-2"></textarea>
      </label>
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Attachment (PDF, DOCX, PPTX, TXT, Image)</span>
        <input id="un-file" type="file" class="rounded-md border border-light-outline-variant p-2">
      </label>
      <button type="submit" class="py-2.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Publish Note</button>
    </form>
  `);
}

async function submitUploadNote(e) {
  e.preventDefault();
  const fd = new FormData();
  fd.append('subject_id', document.getElementById('un-subject').value);
  fd.append('title', document.getElementById('un-title').value);
  fd.append('description', document.getElementById('un-desc').value);
  const f = document.getElementById('un-file').files[0];
  if (f) fd.append('file', f);
  const res = await fetch('/api/teacher/notes', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not upload note.', 'error');
  closeModal();
  window.NX.toast('Course note published!', 'success');
  loadTeacherDashboard();
}

function openBlackboardModal() {
  if (T_STATE.subjects.length === 0) return window.NX.toast('Create a subject first.', 'warning');
  const opts = T_STATE.subjects.map((s) => `<option value="${window.NX.esc(s.subject_id)}">${window.NX.esc(s.name)}</option>`).join('');
  openModal('GEMINI VISION', 'Blackboard-to-Notes Auto-Digitizer', `
    <div class="flex flex-col gap-3">
      <p class="font-body text-body-sm text-light-on-surface-variant">Upload a classroom board photo. Gemini converts handwriting, formulas, and diagrams into clean Markdown study notes.</p>
      <input id="bb-image" type="file" accept="image/*" class="rounded-md border border-light-outline-variant p-2">
      <button id="bb-run-btn" type="button" onclick="runBlackboardDigitizer()" class="py-2.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-md">Digitize Blackboard Photo</button>
      <div id="bb-result-box" class="hidden flex-col gap-3 pt-2 border-t border-light-outline-variant">
        <label class="flex flex-col gap-1"><span class="font-label text-label-md">Subject</span>
          <select id="bb-subject" class="rounded-md border border-light-outline-variant px-3 py-2">${opts}</select>
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-md">Note Title</span>
          <input id="bb-title" value="Digitized Lecture Notes (AI Blackboard Notes)" class="rounded-md border border-light-outline-variant px-3 py-2">
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-md">Digitized Markdown</span>
          <textarea id="bb-md" rows="7" class="rounded-md border border-light-outline-variant px-3 py-2 font-mono text-mono-sm"></textarea>
        </label>
        <button type="button" onclick="saveDigitizedBoardNote()" class="py-2.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Publish to Course Notes</button>
      </div>
    </div>
  `);
}

async function runBlackboardDigitizer() {
  const f = document.getElementById('bb-image').files[0];
  if (!f) return window.NX.toast('Choose a blackboard image first.', 'warning');
  const btn = document.getElementById('bb-run-btn');
  btn.disabled = true; btn.textContent = 'Digitizing with Gemini...';
  const fd = new FormData();
  fd.append('image', f);
  try {
    const res = await fetch('/api/teacher/notes/digitize', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Digitization failed.', 'error');
    document.getElementById('bb-md').value = data.markdown;
    const box = document.getElementById('bb-result-box');
    box.classList.remove('hidden'); box.classList.add('flex');
  } finally {
    btn.disabled = false; btn.textContent = 'Digitize Blackboard Photo';
  }
}

async function saveDigitizedBoardNote() {
  const fd = new FormData();
  fd.append('subject_id', document.getElementById('bb-subject').value);
  fd.append('title', document.getElementById('bb-title').value);
  fd.append('description', document.getElementById('bb-md').value);
  const f = document.getElementById('bb-image').files[0];
  if (f) fd.append('file', f);
  const res = await fetch('/api/teacher/notes', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not save note.', 'error');
  closeModal();
  window.NX.toast('Blackboard notes published!', 'success');
  loadTeacherDashboard();
}

async function deleteTeacherNote(id) {
  if (!confirm('Delete this course note? Linked assessments and grades will be preserved.')) return;
  const res = await fetch(`/api/teacher/notes/${encodeURIComponent(id)}`, { method: 'DELETE' });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not delete note.', 'error');
  window.NX.toast('Note deleted.', 'success');
  loadTeacherDashboard();
}

// --- Assessments per Note ---
async function openNoteAssessmentsModal(noteId, noteTitle) {
  openModal('NOTE ASSESSMENTS', noteTitle, '<p class="text-body-sm">Loading assessments...</p>');
  const res = await fetch(`/api/teacher/notes/${encodeURIComponent(noteId)}/assessments`);
  const data = await res.json();
  const list = data.assessments || [];
  const today = new Date().toISOString().split('T')[0];

  const existingHtml = list.length === 0
    ? '<p class="text-body-sm text-light-on-surface-variant">No assessments for this note yet.</p>'
    : list.map((a) => `
      <div class="p-3 rounded-md border border-light-outline-variant bg-light-surface-container-low flex flex-wrap justify-between items-center gap-2">
        <div>
          <div class="font-title text-title-md">${window.NX.esc(a.title)}</div>
          <div class="font-mono text-mono-sm text-light-on-surface-variant">Due ${window.NX.esc(a.due_date)} · ${window.NX.esc(a.submission_mode)} · Max ${a.max_score}</div>
        </div>
        <button type="button" onclick="openAssessmentSubmissionsModal('${window.NX.esc(a.id)}', '${window.NX.esc(a.title)}')" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Submissions &amp; Grade</button>
      </div>
    `).join('');

  document.getElementById('nx-modal-body').innerHTML = `
    <div class="flex flex-col gap-3">
      <h4 class="font-headline text-headline-sm">Existing Assessments</h4>
      ${existingHtml}
      <hr class="border-light-outline-variant my-2">
      <h4 class="font-headline text-headline-sm">Create New Assessment</h4>
      <form onsubmit="submitNewAssessment(event, '${window.NX.esc(noteId)}')" class="flex flex-col gap-3">
        <input id="ca-title" required placeholder="Assessment title *" class="rounded-md border border-light-outline-variant px-3 py-2">
        <textarea id="ca-inst" rows="3" placeholder="Questions / instructions *" class="rounded-md border border-light-outline-variant px-3 py-2"></textarea>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Due Date</span>
            <input id="ca-due" type="date" min="${today}" value="${today}" required class="rounded-md border border-light-outline-variant px-3 py-2">
          </label>
          <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Submission Mode</span>
            <select id="ca-mode" class="rounded-md border border-light-outline-variant px-3 py-2">
              <option value="online">Upload file in app</option>
              <option value="physical">Hand in physically</option>
            </select>
          </label>
          <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Max Score</span>
            <input id="ca-max" type="number" min="1" value="100" required class="rounded-md border border-light-outline-variant px-3 py-2">
          </label>
        </div>
        <input id="ca-file" type="file" class="rounded-md border border-light-outline-variant p-2">
        <button type="submit" class="py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Publish Assessment</button>
      </form>
    </div>
  `;
}

async function submitNewAssessment(e, noteId) {
  e.preventDefault();
  const fd = new FormData();
  fd.append('title', document.getElementById('ca-title').value);
  fd.append('instructions', document.getElementById('ca-inst').value);
  fd.append('due_date', document.getElementById('ca-due').value);
  fd.append('submission_mode', document.getElementById('ca-mode').value);
  fd.append('max_score', document.getElementById('ca-max').value);
  const f = document.getElementById('ca-file').files[0];
  if (f) fd.append('file', f);
  const res = await fetch(`/api/teacher/notes/${encodeURIComponent(noteId)}/assessments`, { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Failed to publish assessment.', 'error');
  window.NX.toast('Assessment published!', 'success');
  loadTeacherDashboard();
  openNoteAssessmentsModal(noteId, 'Assessments');
}

async function openAssessmentSubmissionsModal(assessmentId, title) {
  openModal('SUBMISSIONS & GRADING', title, '<p>Loading submissions...</p>');
  const res = await fetch(`/api/teacher/assessments/${encodeURIComponent(assessmentId)}/submissions`);
  const data = await res.json();
  if (!data.ok) return window.NX.toast(data.error || 'Failed to load submissions', 'error');
  const a = data.assessment || {};
  const subs = data.submissions || [];
  const enrolled = data.enrolled_students || [];
  const today = new Date().toISOString().split('T')[0];

  let html = `<div class="flex justify-between items-center"><span class="font-mono text-mono-sm">Max Score: ${a.max_score} · Due: ${a.due_date}</span>`;
  if (!a.results_released) {
    html += `<button type="button" onclick="releaseAssessmentResults('${window.NX.esc(assessmentId)}', '${window.NX.esc(title)}')" class="px-3 py-1.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-sm">Release Results</button>`;
  } else {
    html += `<span class="px-2 py-0.5 rounded-full bg-success-container text-on-success-container font-label text-label-sm">Results Released</span>`;
  }
  html += `</div>`;

  if (a.submission_mode === 'physical' && enrolled.length > 0) {
    const opts = enrolled.map((s) => `<option value="${window.NX.esc(s.student_id)}">${window.NX.esc(s.name)}</option>`).join('');
    html += `
      <form onsubmit="recordPhysicalSub(event, '${window.NX.esc(assessmentId)}', '${window.NX.esc(title)}')" class="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex flex-wrap gap-2 items-end">
        <select id="phys-stu" class="rounded-md border border-light-outline-variant px-2 py-1.5">${opts}</select>
        <input id="phys-date" type="date" value="${today}" class="rounded-md border border-light-outline-variant px-2 py-1.5">
        <button type="submit" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Record Physical Hand-In</button>
      </form>
    `;
  }

  if (subs.length === 0) {
    html += '<p class="text-body-sm text-light-on-surface-variant">No student submissions yet.</p>';
  } else {
    html += subs.map((s) => `
      <div class="p-3 rounded-md border border-light-outline-variant flex flex-col gap-2">
        <div class="flex justify-between items-center">
          <strong>${window.NX.esc(s.student_name)}</strong>
          <span class="font-mono text-mono-sm">${window.NX.esc(s.submitted_on)}</span>
        </div>
        ${s.file_path ? `<a href="/api/teacher/assessments/download?path=${encodeURIComponent(s.file_path)}" class="text-light-primary text-body-sm underline">Download ${window.NX.esc(s.file_name || 'submission')}</a>` : ''}
        <form onsubmit="gradeSubmission(event, '${window.NX.esc(assessmentId)}', '${window.NX.esc(s.id)}', '${window.NX.esc(title)}')" class="flex flex-wrap gap-2 items-center">
          <input name="score" type="number" step="0.5" min="0" max="${a.max_score}" value="${s.score ?? ''}" placeholder="Score" required class="w-24 rounded-md border border-light-outline-variant px-2 py-1">
          <input name="feedback" type="text" value="${window.NX.esc(s.feedback || '')}" placeholder="Feedback" class="flex-1 rounded-md border border-light-outline-variant px-2 py-1">
          <button type="submit" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Save Grade</button>
        </form>
      </div>
    `).join('');
  }
  document.getElementById('nx-modal-body').innerHTML = html;
}

async function recordPhysicalSub(e, aid, title) {
  e.preventDefault();
  const fd = new FormData();
  fd.append('student_id', document.getElementById('phys-stu').value);
  fd.append('submitted_on', document.getElementById('phys-date').value);
  const res = await fetch(`/api/teacher/assessments/${encodeURIComponent(aid)}/physical`, { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Error recording physical submission', 'error');
  openAssessmentSubmissionsModal(aid, title);
}

async function gradeSubmission(e, aid, subId, title) {
  e.preventDefault();
  const fd = new FormData(e.target);
  fd.append('submission_id', subId);
  const res = await fetch(`/api/teacher/assessments/${encodeURIComponent(aid)}/grade`, { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Error saving grade', 'error');
  window.NX.toast('Grade saved!', 'success');
  openAssessmentSubmissionsModal(aid, title);
}

async function releaseAssessmentResults(aid, title) {
  const res = await fetch(`/api/teacher/assessments/${encodeURIComponent(aid)}/release`, { method: 'POST' });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Cannot release results yet', 'error');
  window.NX.toast('Results released!', 'success');
  openAssessmentSubmissionsModal(aid, title);
}

// --- Live Tests ---
function renderTeacherLiveTests() {
  const container = document.getElementById('teacher-livetests-list');
  if (T_STATE.live_tests.length === 0) {
    container.innerHTML = '<div class="p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No live tests published yet. Click <strong>New Live Test</strong> above.</div>';
    return;
  }
  container.innerHTML = T_STATE.live_tests.map((t) => `
    <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col gap-3 shadow-sm">
      <div class="flex flex-wrap justify-between items-start gap-2">
        <div>
          <span class="font-mono text-mono-sm text-light-secondary uppercase">${window.NX.esc(t.start_local || '')} · ${t.duration_minutes} MIN</span>
          <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(t.title)}</h3>
          <p class="font-body text-body-sm text-light-on-surface-variant">Topics: ${window.NX.esc((t.topics || []).join(', '))} · ${(t.questions || []).length} questions</p>
        </div>
        <div class="flex flex-wrap gap-2">
          <button type="button" onclick="openLiveTestReviewModal('${window.NX.esc(t.id)}')" class="px-3 py-1.5 rounded-full bg-light-primary text-light-on-primary font-body text-label-sm">Review &amp; Grade</button>
          <a href="/teacher/exam-grading/${encodeURIComponent(t.id)}" class="px-3 py-1.5 rounded-full bg-light-secondary-container text-light-on-secondary-container font-body text-label-sm">Grading View</a>
          <a href="/api/teacher/live-tests/${encodeURIComponent(t.id)}/export.csv" class="px-3 py-1.5 rounded-full border border-light-outline-variant font-body text-label-sm">Export CSV</a>
        </div>
      </div>
    </article>
  `).join('');
}

function openCreateLiveTestModal(presetNoteId = '', presetSubjId = '') {
  if (T_STATE.subjects.length === 0) return window.NX.toast('Create a subject first.', 'warning');
  T_STATE.draftQuestions = [];
  const subOpts = T_STATE.subjects.map((s) =>
    `<option value="${window.NX.esc(s.subject_id)}" ${String(s.subject_id) === String(presetSubjId) ? 'selected' : ''}>${window.NX.esc(s.name)} (${window.NX.esc(s.subject_code)})</option>`
  ).join('');
  const noteOpts = '<option value="">Standalone / External Upload</option>' + T_STATE.notes.map((n) =>
    `<option value="${window.NX.esc(n.id)}" ${String(n.id) === String(presetNoteId) ? 'selected' : ''}>${window.NX.esc(n.title)} (${window.NX.esc(n.subject_name)})</option>`
  ).join('');

  const now = new Date(Date.now() + 10 * 60000);
  const end = new Date(Date.now() + 2 * 3600000);
  const toLocalInput = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

  openModal('AI TEST BUILDER', 'Create & Publish Live Test', `
    <div class="flex flex-col gap-3">
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Subject *</span>
          <select id="lt-subject" class="rounded-md border border-light-outline-variant px-3 py-2">${subOpts}</select>
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Linked Course Note (optional)</span>
          <select id="lt-note" class="rounded-md border border-light-outline-variant px-3 py-2">${noteOpts}</select>
        </label>
      </div>
      <div class="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex flex-col gap-2">
        <span class="font-mono text-mono-sm uppercase text-light-secondary">OPTIONAL PRIVATE SOURCE MATERIAL</span>
        <div class="flex flex-wrap gap-2 items-center">
          <input id="lt-src-file" type="file" accept=".pdf,.docx,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp" class="text-body-sm">
          <button type="button" onclick="extractLiveTestSource()" class="px-3 py-1.5 rounded-md border border-light-outline-variant bg-white font-label text-label-sm">Extract Text</button>
        </div>
        <textarea id="lt-src-text" rows="3" placeholder="Or paste lecture notes / topic context for AI..." class="rounded-md border border-light-outline-variant px-3 py-2 text-body-sm"></textarea>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Test Title *</span>
          <input id="lt-title" required placeholder="Midterm Assessment" class="rounded-md border border-light-outline-variant px-3 py-2">
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Topics (comma separated) *</span>
          <input id="lt-topics" required placeholder="Feedback, Gain, Slew Rate" class="rounded-md border border-light-outline-variant px-3 py-2">
        </label>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Start Time</span>
          <input id="lt-start" type="datetime-local" value="${toLocalInput(now)}" class="rounded-md border border-light-outline-variant px-2 py-1.5 text-body-sm">
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Deadline</span>
          <input id="lt-end" type="datetime-local" value="${toLocalInput(end)}" class="rounded-md border border-light-outline-variant px-2 py-1.5 text-body-sm">
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-sm">Duration (min)</span>
          <input id="lt-dur" type="number" min="5" max="480" value="45" class="rounded-md border border-light-outline-variant px-2 py-1.5 text-body-sm">
        </label>
      </div>
      <div class="flex flex-wrap gap-2 items-center p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant">
        <input id="lt-qcount" type="number" min="1" max="40" value="5" class="w-20 rounded-md border border-light-outline-variant px-2 py-1.5">
        <select id="lt-diff" class="rounded-md border border-light-outline-variant px-2 py-1.5">
          <option>Easy</option><option selected>Medium</option><option>Hard</option>
        </select>
        <select id="lt-mix" class="rounded-md border border-light-outline-variant px-2 py-1.5">
          <option selected>Mixed</option><option>MCQ</option><option>Theory</option>
        </select>
        <button id="lt-gen-btn" type="button" onclick="generateLiveTestDraft()" class="px-4 py-1.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-sm">Generate AI Questions</button>
      </div>
      <div id="lt-draft-questions" class="flex flex-col gap-2"></div>
      <button type="button" onclick="publishLiveTest()" class="py-2.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Publish Live Test &amp; Trigger Alerts</button>
    </div>
  `);
}

async function extractLiveTestSource() {
  const f = document.getElementById('lt-src-file').files[0];
  if (!f) return window.NX.toast('Select a file first.', 'warning');
  const fd = new FormData();
  fd.append('file', f);
  const res = await fetch('/api/teacher/live-tests/extract-source', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Extraction failed', 'error');
  document.getElementById('lt-src-text').value = data.text;
  window.NX.toast('Source extracted!', 'success');
}

async function generateLiveTestDraft() {
  const topics = document.getElementById('lt-topics').value;
  if (!topics.trim()) return window.NX.toast('Enter at least one topic first.', 'warning');
  const btn = document.getElementById('lt-gen-btn');
  btn.disabled = true; btn.textContent = 'Generating...';
  try {
    const res = await fetch('/api/teacher/live-tests/generate-questions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        note_id: document.getElementById('lt-note').value || null,
        note_text: document.getElementById('lt-src-text').value,
        topics,
        question_count: Number(document.getElementById('lt-qcount').value || 5),
        difficulty: document.getElementById('lt-diff').value,
        question_mix: document.getElementById('lt-mix').value,
      }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not generate questions.', 'error');
    T_STATE.draftQuestions = data.questions || [];
    renderDraftQuestions();
  } finally {
    btn.disabled = false; btn.textContent = 'Generate AI Questions';
  }
}

function renderDraftQuestions() {
  const box = document.getElementById('lt-draft-questions');
  box.innerHTML = T_STATE.draftQuestions.map((q, i) => `
    <div class="p-3 rounded-md border border-light-outline-variant bg-white flex flex-col gap-1">
      <div class="flex justify-between items-center">
        <span class="font-mono text-mono-sm uppercase text-light-primary">Q${i + 1} · ${q.type.toUpperCase()} · ${q.marks || q.max_marks} marks</span>
        <button type="button" onclick="T_STATE.draftQuestions.splice(${i}, 1); renderDraftQuestions()" class="text-light-error text-label-sm">Remove</button>
      </div>
      <div class="font-body text-body-md font-bold">${window.NX.esc(q.question)}</div>
      ${q.type === 'mcq' ? `<div class="text-body-sm text-light-on-surface-variant">${q.options.map((o, oi) => `${oi === q.answer_index ? '✓ ' : ''}${window.NX.esc(o)}`).join(' · ')}</div>` : `<div class="text-body-sm text-light-on-surface-variant">Key points: ${window.NX.esc((q.key_points || []).join('; '))}</div>`}
    </div>
  `).join('');
}

async function publishLiveTest() {
  if (T_STATE.draftQuestions.length === 0) return window.NX.toast('Generate at least one question first.', 'warning');
  const res = await fetch('/api/teacher/live-tests', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      subject_id: document.getElementById('lt-subject').value,
      note_id: document.getElementById('lt-note').value || null,
      title: document.getElementById('lt-title').value,
      topics: document.getElementById('lt-topics').value,
      scheduled_start: new Date(document.getElementById('lt-start').value).toISOString(),
      scheduled_end: new Date(document.getElementById('lt-end').value).toISOString(),
      duration_minutes: Number(document.getElementById('lt-dur').value || 45),
      questions: T_STATE.draftQuestions,
      show_mcq_correct_answers: true,
    }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not publish live test.', 'error');
  closeModal();
  const tgMsg = data.telegram_alert?.sent
    ? 'Live Test published & Telegram alert sent!'
    : 'Live Test published!';
  window.NX.toast(tgMsg, 'success');
  loadTeacherDashboard();
}

async function openLiveTestReviewModal(testId) {
  openModal('LIVE TEST SUBMISSIONS', 'Review & Publish Results', '<p>Loading attempts...</p>');
  const res = await fetch(`/api/teacher/live-tests/${encodeURIComponent(testId)}/attempts`);
  const data = await res.json();
  if (!data.ok) return window.NX.toast(data.error || 'Failed to load attempts.', 'error');
  const test = data.test;
  const attempts = data.attempts || [];

  let html = `
    <div class="flex flex-wrap justify-between items-center gap-2">
      <span class="font-mono text-mono-sm">${attempts.length} attempt(s)</span>
      <div class="flex gap-2">
        <button type="button" onclick="triggerAiTheoryGrading('${window.NX.esc(testId)}')" class="px-3 py-1.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-sm">Run Gemini Theory Grading</button>
        <button type="button" onclick="approveAndPublishTest('${window.NX.esc(testId)}')" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Approve &amp; Publish Results</button>
      </div>
    </div>
  `;

  if (attempts.length === 0) {
    html += '<p class="text-body-sm text-light-on-surface-variant">No students have started this test yet.</p>';
  } else {
    window._reviewTest = test;
    window._reviewAttempts = attempts;
    html += attempts.map((a, aIdx) => `
      <div class="p-3 rounded-md border border-light-outline-variant bg-light-surface-container-low flex flex-col gap-2">
        <div class="flex justify-between items-center">
          <strong>${window.NX.esc(a.student_name)} (${window.NX.esc(a.registration_number || '')})</strong>
          <span class="font-mono text-mono-sm">${window.NX.esc(a.status)} · ${a.score !== null && a.score !== undefined ? a.score + '%' : a.grading_status}</span>
        </div>
        ${(test.questions || []).map((q, qIdx) => {
          const ev = (a.ai_evaluations || []).find((e) => e.question_index === qIdx) || {};
          const fm = (a.final_marks || [])[qIdx] || ev;
          const ans = (a.answers || [])[qIdx]?.answer;
          const maxM = q.type === 'theory' ? (q.max_marks || 5) : (q.marks || 1);
          return `
            <div class="p-2 rounded bg-white border border-light-outline-variant text-body-sm flex flex-col gap-1">
              <div class="font-bold">Q${qIdx + 1}: ${window.NX.esc(q.question)}</div>
              <div>Answer: <span class="font-mono">${window.NX.esc(q.type === 'mcq' ? (q.options?.[ans] ?? 'Blank') : (ans || 'Blank'))}</span></div>
              <div class="flex flex-wrap gap-2 items-center mt-1">
                <input id="fm-mark-${aIdx}-${qIdx}" type="number" step="0.5" max="${maxM}" value="${fm.marks_awarded ?? 0}" class="w-20 rounded border border-light-outline-variant px-2 py-1">
                <input id="fm-fb-${aIdx}-${qIdx}" type="text" value="${window.NX.esc(fm.feedback || '')}" placeholder="Feedback" class="flex-1 rounded border border-light-outline-variant px-2 py-1">
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `).join('');
  }
  document.getElementById('nx-modal-body').innerHTML = html;
}

async function triggerAiTheoryGrading(testId) {
  window.NX.toast('Running Gemini theory grader...', 'info');
  const res = await fetch(`/api/teacher/live-tests/${encodeURIComponent(testId)}/grade-ai`, { method: 'POST' });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'AI grading failed', 'error');
  window.NX.toast(`AI graded ${data.graded_questions} theory answer(s).`, 'success');
  openLiveTestReviewModal(testId);
}

async function approveAndPublishTest(testId) {
  const test = window._reviewTest;
  const attempts = (window._reviewAttempts || []).filter((a) => a.status === 'submitted');
  const final_marks_by_attempt = {};
  (window._reviewAttempts || []).forEach((a, aIdx) => {
    if (a.status !== 'submitted') return;
    final_marks_by_attempt[String(a.id)] = (test.questions || []).map((q, qIdx) => ({
      marks_awarded: Number(document.getElementById(`fm-mark-${aIdx}-${qIdx}`)?.value || 0),
      feedback: document.getElementById(`fm-fb-${aIdx}-${qIdx}`)?.value || '',
    }));
  });
  const res = await fetch(`/api/teacher/live-tests/${encodeURIComponent(testId)}/publish-results`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ final_marks_by_attempt, show_mcq_correct_answers: true }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not publish results.', 'error');
  closeModal();
  window.NX.toast('Results approved & published to students!', 'success');
  loadTeacherDashboard();
}

document.addEventListener('DOMContentLoaded', async () => {
  switchTeacherTab(window.INITIAL_TEACHER_TAB || 'attendance');
  loadTeacherDashboard();
  try {
    const res = await fetch('/api/telegram/status');
    const tg = await res.json();
    const badge = document.getElementById('teacher-tg-badge');
    if (badge) {
      badge.textContent = tg.mtproto_connected ? 'MTProto active' : tg.bot_configured ? 'Bot active' : 'Setup needed';
    }
  } catch (_) {}
});

/* Student Workspace controller for Nexusclass AI */

let S_STATE = {
  student: null,
  subjects: [],
  notes: [],
  assessments: [],
  live_tests: [],
  projected_gpa: 0,
  average_attendance: 100,
  activeTestSession: null,
};

function switchStudentTab(tabKey) {
  const tabs = ['subjects', 'assessments', 'livetests', 'aihub', 'gpa', 'buddies'];
  tabs.forEach((k) => {
    const panel = document.getElementById('tab-panel-' + k);
    const nav = document.getElementById('nav-' + k);
    if (!panel || !nav) return;
    if (k === tabKey) {
      panel.classList.remove('hidden');
      if (k !== 'subjects') panel.classList.add('flex');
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

function openStuModal(kicker, title, html) {
  document.getElementById('nx-stu-modal-kicker').textContent = kicker;
  document.getElementById('nx-stu-modal-title').textContent = title;
  document.getElementById('nx-stu-modal-body').innerHTML = html;
  const m = document.getElementById('nx-stu-modal');
  m.classList.remove('hidden'); m.classList.add('flex');
}

function closeStuModal() {
  if (S_STATE.activeTestSession) {
    if (!confirm('Leave active live test? Use Submit Test inside the runner to finish properly.')) return;
    cleanupTestProctoring();
  }
  const m = document.getElementById('nx-stu-modal');
  m.classList.add('hidden'); m.classList.remove('flex');
}

async function logoutStudent() {
  await fetch('/api/auth/logout', { method: 'POST' });
  window.location.href = '/';
}

async function loadStudentDashboard() {
  try {
    const res = await fetch('/api/student/dashboard');
    if (res.status === 401) { window.location.href = '/student/auth'; return; }
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Failed to load student dashboard');
    S_STATE = { ...S_STATE, ...data };
    renderStudentAll();
  } catch (err) {
    window.NX.toast(err.message || 'Could not load dashboard', 'error');
  }
}

function renderStudentAll() {
  document.getElementById('student-active-courses-count').textContent = `${S_STATE.subjects.length} active course${S_STATE.subjects.length === 1 ? '' : 's'}`;
  document.getElementById('student-projected-gpa').textContent = S_STATE.projected_gpa.toFixed(2);
  document.getElementById('student-avg-att-note').textContent =
    `Based on ${S_STATE.average_attendance}% average attendance across ${S_STATE.subjects.length} course(s).`;

  renderSpotlight();
  renderStudentSubjects();
  renderStudentAssessments();
  renderStudentLiveTests();
  renderStudentNotes();
  renderGpaForecaster();
  renderStudyBuddies();
}

function renderSpotlight() {
  const openOrUpcoming = S_STATE.live_tests.find((t) =>
    (t.availability === 'open' && (!t.attempt || t.attempt.status === 'in_progress')) ||
    t.availability === 'upcoming'
  );
  const titleEl = document.getElementById('spotlight-title');
  const timeEl = document.getElementById('spotlight-time');
  const descEl = document.getElementById('spotlight-desc');
  const btn = document.getElementById('spotlight-cta-btn');

  if (!openOrUpcoming) {
    timeEl.textContent = 'NO PENDING EXAMS';
    titleEl.textContent = 'All caught up on Live Tests';
    descEl.textContent = 'Check Live Tests or ExamSpace whenever your instructor publishes a new quiz.';
    btn.onclick = () => switchStudentTab('livetests');
    btn.querySelector('span:last-child').textContent = 'View Live Tests';
    return;
  }

  const startStr = new Date(openOrUpcoming.scheduled_start).toLocaleString();
  timeEl.textContent = `${startStr} · ${openOrUpcoming.duration_minutes} min`;
  titleEl.textContent = `${openOrUpcoming.title} — ${openOrUpcoming.subject_name}`;
  descEl.textContent = openOrUpcoming.availability === 'open'
    ? 'Live right now! Full-screen focus mode with 3-violation auto-submit.'
    : 'Scheduled upcoming test. Topics: ' + (openOrUpcoming.topics || []).join(', ');
  if (openOrUpcoming.availability === 'open') {
    btn.onclick = () => startProctoredLiveTest(openOrUpcoming.id);
    btn.querySelector('span:last-child').textContent = 'Start Live Test Now';
  } else {
    btn.onclick = () => switchStudentTab('livetests');
    btn.querySelector('span:last-child').textContent = 'View Schedule';
  }
}

async function enrollByCode(e) {
  e.preventDefault();
  const inp = document.getElementById('join-code-input');
  const code = inp.value.trim();
  if (!code) return;
  const res = await fetch('/api/student/enroll', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ join_code: code }),
  });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Enrollment failed', 'error');
  inp.value = '';
  window.NX.toast(data.message, 'success');
  loadStudentDashboard();
}

async function unenrollSubject(id, name) {
  if (!confirm(`Unenroll from "${name}"?`)) return;
  const res = await fetch(`/api/student/unenroll/${encodeURIComponent(id)}`, { method: 'POST' });
  const data = await res.json();
  if (data.ok) {
    window.NX.toast(`Unenrolled from ${name}`, 'info');
    loadStudentDashboard();
  }
}

function renderStudentSubjects() {
  const list = document.getElementById('student-subjects-list');
  if (S_STATE.subjects.length === 0) {
    list.innerHTML = '<div class="p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">You are not enrolled in any subjects yet. Enter a join code above to enroll.</div>';
    return;
  }
  list.innerHTML = S_STATE.subjects.map((s) => {
    const firstNote = S_STATE.notes.find((n) => String(n.subject_id) === String(s.subject_id));
    const attText = s.total_classes > 0
      ? `${s.attended_classes} / ${s.total_classes} Attended (${s.attendance_pct}%)`
      : 'No sessions yet (100%)';
    return `
      <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
        <div class="flex flex-wrap items-start justify-between gap-gutter-sm">
          <div class="flex flex-col gap-gutter-xs">
            <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(s.name)}</h3>
            <span class="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">Code ${window.NX.esc(s.subject_code)} · Section ${window.NX.esc(s.section)} · ${s.notes_count} course notes</span>
          </div>
          <span class="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full bg-success-container text-on-success-container font-label text-label-sm tabular-nums">${window.NX.esc(attText)}</span>
        </div>

        <div class="w-full h-2 rounded-full bg-light-surface-container-low overflow-hidden">
          <div class="h-full rounded-full bg-light-primary" style="width:${Math.min(100, s.attendance_pct)}%"></div>
        </div>

        <footer class="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant/50">
          <div class="flex flex-wrap items-center gap-gutter-sm">
            ${firstNote ? `
              <button type="button" onclick="openInteractiveReader('${window.NX.esc(firstNote.id)}')" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-light-primary text-light-on-primary font-body text-label-sm hover:bg-light-primary-container transition-colors">
                <span class="material-symbols-outlined text-body-md">description</span>
                <span>Read Interactive Notes</span>
              </button>
            ` : `
              <button type="button" onclick="switchStudentTab('aihub')" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-light-primary text-light-on-primary font-body text-label-sm hover:bg-light-primary-container transition-colors">
                <span class="material-symbols-outlined text-body-md">description</span>
                <span>Course Hub</span>
              </button>
            `}
            <a href="/student/subjects/${encodeURIComponent(s.subject_id)}" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full border border-light-outline-variant bg-light-surface font-body text-label-sm text-light-on-surface hover:bg-light-surface-container">
              <span>Subject Timeline</span>
            </a>
            <a href="/studio?prompt=${encodeURIComponent(`Help me understand the key concepts of ${s.name}.`)}" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full border border-light-outline-variant bg-light-surface font-body text-label-sm text-light-on-surface-variant hover:text-light-primary">
              <span class="material-symbols-outlined text-body-md text-light-secondary">psychology</span>
              <span>AI Studio</span>
            </a>
          </div>
          <button type="button" onclick="unenrollSubject('${window.NX.esc(s.subject_id)}', '${window.NX.esc(s.name)}')" class="font-body text-label-sm text-light-on-surface-variant hover:text-light-error">Unenroll</button>
        </footer>
      </article>
    `;
  }).join('');
}

// --- Interactive Course Reader ---
async function openInteractiveReader(noteId) {
  openStuModal('INTERACTIVE COURSE READER', 'Loading note...', '<p class="text-body-sm">Extracting readable study material...</p>');
  const res = await fetch(`/api/student/notes/${encodeURIComponent(noteId)}/content`);
  const data = await res.json();
  if (!data.ok) return window.NX.toast(data.error || 'Could not open note', 'error');
  const note = data.note;
  const content = data.content || note.description || 'No text content extracted.';
  document.getElementById('nx-stu-modal-title').textContent = note.title;
  document.getElementById('nx-stu-modal-kicker').textContent = `${note.subject_name} · ${note.teacher_name}`;

  document.getElementById('nx-stu-modal-body').innerHTML = `
    <div class="flex flex-wrap gap-2 pb-2 border-b border-light-outline-variant">
      <button type="button" onclick="runReaderEli5('${window.NX.esc(noteId)}')" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">
        <span class="material-symbols-outlined text-body-md">lightbulb</span><span>Explain Simply (ELI5)</span>
      </button>
      <button type="button" onclick="runReaderQuiz('${window.NX.esc(noteId)}')" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-light-secondary text-light-on-secondary font-label text-label-sm">
        <span class="material-symbols-outlined text-body-md">quiz</span><span>3-MCQ Practice Quiz</span>
      </button>
      ${note.file_path ? `<a href="/api/student/notes/${encodeURIComponent(noteId)}/download" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-light-outline-variant font-label text-label-sm">Download Original</a>` : ''}
      <button type="button" onclick="window.NX.toggleSpeak(this, window._readerText)" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-light-outline-variant font-label text-label-sm">
        <span class="material-symbols-outlined text-body-md">play_arrow</span><span data-tts-label>Play</span>
      </button>
    </div>
    <div class="p-4 rounded-lg bg-light-surface-container-low border border-light-outline-variant max-h-60 overflow-y-auto">
      ${window.NX.renderMarkdown(content)}
    </div>
    <div id="reader-ai-output" class="hidden p-4 rounded-lg bg-success-container/40 border border-light-outline-variant flex-col gap-2"></div>
    <form onsubmit="askReaderTutor(event, '${window.NX.esc(noteId)}')" class="flex gap-2 pt-2 border-t border-light-outline-variant">
      <input id="reader-qa-inp" required placeholder="Ask AI Tutor anything about this lecture note..." class="flex-1 rounded-md border border-light-outline-variant px-3 py-2 text-body-md">
      <button type="submit" class="px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Ask</button>
    </form>
  `;
  window._readerText = content;
}

async function runReaderEli5(noteId) {
  const out = document.getElementById('reader-ai-output');
  out.classList.remove('hidden'); out.classList.add('flex');
  out.innerHTML = '<span class="font-mono text-mono-sm">Gemini is simplifying this concept...</span>';
  const res = await fetch(`/api/student/notes/${encodeURIComponent(noteId)}/eli5`, { method: 'POST' });
  const data = await res.json();
  if (!data.ok) { out.innerHTML = `<span class="text-light-error">${window.NX.esc(data.error)}</span>`; return; }
  out.innerHTML = `
    <div class="flex justify-between items-center">
      <span class="font-mono text-mono-sm uppercase text-light-primary">SIMPLIFIED EXPLANATION (ELI5)</span>
      <button type="button" onclick="window.NX.toggleSpeak(this, ${JSON.stringify(data.explanation)})" class="px-2.5 py-1 rounded-full bg-light-primary text-light-on-primary text-label-sm inline-flex items-center gap-1">
        <span class="material-symbols-outlined text-body-sm">play_arrow</span><span data-tts-label>Play</span>
      </button>
    </div>
    ${window.NX.renderMarkdown(data.explanation)}
  `;
}

async function runReaderQuiz(noteId) {
  const out = document.getElementById('reader-ai-output');
  out.classList.remove('hidden'); out.classList.add('flex');
  out.innerHTML = '<span class="font-mono text-mono-sm">Generating 3 practice MCQs...</span>';
  const res = await fetch(`/api/student/notes/${encodeURIComponent(noteId)}/quiz`, { method: 'POST' });
  const data = await res.json();
  if (!data.ok || !data.questions?.length) { out.innerHTML = '<span class="text-light-error">Could not generate quiz.</span>'; return; }
  out.innerHTML = '<span class="font-mono text-mono-sm uppercase text-light-secondary">PRACTICE QUIZ</span>' +
    data.questions.map((q, qi) => `
      <div class="p-3 rounded bg-white border border-light-outline-variant flex flex-col gap-1.5">
        <div class="font-bold">${qi + 1}. ${window.NX.esc(q.question)}</div>
        <div class="flex flex-col gap-1">
          ${q.options.map((opt, oi) => `
            <button type="button" onclick="this.parentElement.querySelectorAll('button').forEach(b=>b.classList.remove('bg-success-container','bg-light-error-container')); this.classList.add(${oi === q.answer_index} ? 'bg-success-container' : 'bg-light-error-container'); document.getElementById('rq-exp-${qi}').classList.remove('hidden');" class="text-left px-3 py-1.5 rounded border border-light-outline-variant text-body-sm hover:bg-light-surface-container-low">
              ${window.NX.esc(opt)}
            </button>
          `).join('')}
        </div>
        <div id="rq-exp-${qi}" class="hidden text-body-sm text-on-success-container bg-success-container/50 p-2 rounded mt-1">
          ${window.NX.esc(q.explanation)}
        </div>
      </div>
    `).join('');
}

async function askReaderTutor(e, noteId) {
  e.preventDefault();
  const inp = document.getElementById('reader-qa-inp');
  const q = inp.value.trim();
  if (!q) return;
  const out = document.getElementById('reader-ai-output');
  out.classList.remove('hidden'); out.classList.add('flex');
  out.innerHTML = '<span class="font-mono text-mono-sm">Analyzing lecture note...</span>';
  const res = await fetch(`/api/student/notes/${encodeURIComponent(noteId)}/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question: q }),
  });
  const data = await res.json();
  if (!data.ok) { out.innerHTML = `<span class="text-light-error">${window.NX.esc(data.error)}</span>`; return; }
  out.innerHTML = `<span class="font-mono text-mono-sm uppercase text-light-primary">AI TUTOR ANSWER</span>` + window.NX.renderMarkdown(data.answer);
}

// --- Assessments ---
function renderStudentAssessments() {
  const grid = document.getElementById('student-assessments-grid');
  if (S_STATE.assessments.length === 0) {
    grid.innerHTML = '<div class="col-span-2 p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No assessments assigned yet.</div>';
    return;
  }
  grid.innerHTML = S_STATE.assessments.map((a) => {
    const sub = a.submission;
    const released = a.results_released && sub && sub.score !== null && sub.score !== undefined;
    return `
      <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col justify-between gap-3 shadow-sm">
        <div class="flex flex-col gap-1.5">
          <span class="font-mono text-mono-sm uppercase ${released ? 'text-light-primary' : 'text-light-secondary'}">
            ${released ? `GRADED · ${sub.score} / ${a.max_score}` : `DUE ${window.NX.esc(a.due_date)}`} · ${window.NX.esc(a.subject_name)}
          </span>
          <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(a.title)}</h3>
          ${a.instructions ? `<p class="font-body text-body-sm text-light-on-surface-variant">${window.NX.esc(a.instructions)}</p>` : ''}
          ${a.assignment_file_path ? `<a href="/api/student/assessments/download?path=${encodeURIComponent(a.assignment_file_path)}" class="text-light-primary text-label-sm underline">Download Assignment Sheet</a>` : ''}
        </div>
        <div class="pt-2 border-t border-light-outline-variant">
          ${sub ? `
            <div class="text-body-sm">
              <span class="px-2 py-0.5 rounded-full bg-success-container text-on-success-container font-label text-label-sm">Submitted (${window.NX.esc(sub.submitted_on)})</span>
              ${released && sub.feedback ? `<p class="mt-2 text-light-on-surface-variant">Feedback: ${window.NX.esc(sub.feedback)}</p>` : ''}
            </div>
          ` : a.submission_mode === 'online' ? `
            <form onsubmit="submitStudentAssessment(event, '${window.NX.esc(a.id)}')" class="flex flex-wrap gap-2 items-center">
              <input type="file" required class="text-body-sm flex-1">
              <button type="submit" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Upload Submission</button>
            </form>
          ` : '<span class="font-body text-body-sm text-light-on-surface-variant">Hand in physically to your teacher.</span>'}
        </div>
      </article>
    `;
  }).join('');
}

async function submitStudentAssessment(e, aid) {
  e.preventDefault();
  const f = e.target.querySelector('input[type="file"]').files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append('file', f);
  const res = await fetch(`/api/student/assessments/${encodeURIComponent(aid)}/submit`, { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Submission failed', 'error');
  window.NX.toast('Assessment submitted!', 'success');
  loadStudentDashboard();
}

// --- Live Tests & Proctored Runner ---
function renderStudentLiveTests() {
  const list = document.getElementById('student-livetests-list');
  if (S_STATE.live_tests.length === 0) {
    list.innerHTML = '<div class="p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No live tests scheduled for your enrolled courses.</div>';
    return;
  }
  list.innerHTML = S_STATE.live_tests.map((t) => {
    const startStr = new Date(t.scheduled_start).toLocaleString();
    const att = t.attempt;
    const isSubmitted = att && att.status === 'submitted';
    const canStart = t.availability === 'open' && (!att || att.status === 'in_progress');
    return `
      <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col gap-3 shadow-sm">
        <div class="flex flex-wrap justify-between items-start gap-2">
          <div>
            <span class="font-mono text-mono-sm text-light-secondary uppercase">${window.NX.esc(t.subject_name)} · ${window.NX.esc(startStr)} · ${t.duration_minutes} MIN</span>
            <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(t.title)}</h3>
            <p class="font-body text-body-sm text-light-on-surface-variant">Topics: ${window.NX.esc((t.topics || []).join(', '))} · ${t.question_count} questions</p>
          </div>
          <div>
            ${canStart ? `
              <button type="button" onclick="startProctoredLiveTest('${window.NX.esc(t.id)}')" class="px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">
                ${att && att.status === 'in_progress' ? 'Resume Test' : 'Start Proctored Test'}
              </button>
            ` : isSubmitted && att.results_published ? `
              <span class="px-3 py-1 rounded-full bg-success-container text-on-success-container font-label text-label-md">Score: ${att.score}%</span>
            ` : `
              <span class="px-3 py-1 rounded-full bg-light-surface-container-low font-mono text-mono-sm uppercase">${window.NX.esc(att ? att.status : t.availability)}</span>
            `}
          </div>
        </div>
        ${t.result_questions ? `
          <div class="pt-3 border-t border-light-outline-variant flex flex-col gap-2">
            ${t.result_questions.map((rq, i) => `
              <div class="p-3 rounded bg-light-surface-container-low text-body-sm">
                <div class="font-bold">Q${i + 1}: ${window.NX.esc(rq.question)} (${rq.marks_awarded} / ${rq.max_marks})</div>
                <div>Your answer: ${window.NX.esc(rq.type === 'mcq' ? (rq.student_option || 'Blank') : (rq.student_answer || 'Blank'))}</div>
                ${rq.correct_option ? `<div class="text-success">Correct: ${window.NX.esc(rq.correct_option)}</div>` : ''}
                ${rq.feedback ? `<div class="text-light-on-surface-variant mt-1">Feedback: ${window.NX.esc(rq.feedback)}</div>` : ''}
              </div>
            `).join('')}
          </div>
        ` : ''}
      </article>
    `;
  }).join('');
}

let proctorTimer = null;
let proctorBlurHandler = null;
let proctorFsHandler = null;

function cleanupTestProctoring() {
  if (proctorTimer) clearInterval(proctorTimer);
  if (proctorBlurHandler) window.removeEventListener('blur', proctorBlurHandler);
  if (proctorFsHandler) document.removeEventListener('fullscreenchange', proctorFsHandler);
  proctorTimer = null; proctorBlurHandler = null; proctorFsHandler = null;
  S_STATE.activeTestSession = null;
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}

async function startProctoredLiveTest(testId) {
  const res = await fetch(`/api/student/live-tests/${encodeURIComponent(testId)}/begin`, { method: 'POST' });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not start live test', 'error');

  S_STATE.activeTestSession = {
    testId,
    questions: data.questions,
    answers: data.answers,
    endsAt: new Date(data.endsAt || data.ends_at).getTime(),
    violations: 0,
  };

  try { await document.documentElement.requestFullscreen(); } catch (_) {}

  openStuModal('PROCTORED LIVE TEST · 3-STRIKE LOCK', data.title, `
    <div class="flex flex-wrap justify-between items-center p-3 rounded-md bg-light-primary text-light-on-primary">
      <span id="lt-run-timer" class="font-mono text-mono-md font-bold tabular-nums">--:--</span>
      <span id="lt-run-strikes" class="font-mono text-mono-sm">Focus violations: 0 / 3</span>
      <button type="button" onclick="submitProctoredTest('submitted')" class="px-4 py-1.5 rounded-md bg-light-surface-container-lowest text-light-primary font-label text-label-md">Submit Test</button>
    </div>
    <div id="lt-run-questions" class="flex flex-col gap-4"></div>
  `);

  const qBox = document.getElementById('lt-run-questions');
  qBox.innerHTML = data.questions.map((q, idx) => {
    const cur = data.answers[idx]?.answer;
    if (q.type === 'mcq') {
      return `
        <div class="p-4 rounded-lg border border-light-outline-variant bg-light-surface-container-low flex flex-col gap-2">
          <div class="font-bold">Q${idx + 1}. ${window.NX.esc(q.question)} <span class="font-mono text-mono-sm text-light-on-surface-variant">(${q.max_marks} marks)</span></div>
          ${q.options.map((opt, oi) => `
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="radio" name="lt-q-${idx}" value="${oi}" ${cur === oi ? 'checked' : ''} onchange="updateTestAnswer(${idx}, ${oi})">
              <span>${window.NX.esc(opt)}</span>
            </label>
          `).join('')}
        </div>
      `;
    }
    return `
      <div class="p-4 rounded-lg border border-light-outline-variant bg-light-surface-container-low flex flex-col gap-2">
        <div class="font-bold">Q${idx + 1}. ${window.NX.esc(q.question)} <span class="font-mono text-mono-sm text-light-on-surface-variant">(${q.max_marks} marks)</span></div>
        <textarea rows="4" oninput="updateTestAnswer(${idx}, this.value)" placeholder="Write your answer..." class="w-full rounded-md border border-light-outline-variant px-3 py-2">${window.NX.esc(cur || '')}</textarea>
      </div>
    `;
  }).join('');

  proctorTimer = setInterval(() => {
    if (!S_STATE.activeTestSession) return;
    const rem = Math.max(0, Math.floor((S_STATE.activeTestSession.endsAt - Date.now()) / 1000));
    const mins = String(Math.floor(rem / 60)).padStart(2, '0');
    const secs = String(rem % 60).padStart(2, '0');
    const tEl = document.getElementById('lt-run-timer');
    if (tEl) tEl.textContent = `Time left: ${mins}:${secs}`;
    if (rem <= 0) submitProctoredTest('expired');
  }, 1000);

  proctorBlurHandler = () => {
    if (!S_STATE.activeTestSession) return;
    S_STATE.activeTestSession.violations += 1;
    const sEl = document.getElementById('lt-run-strikes');
    if (sEl) sEl.textContent = `Focus violations: ${S_STATE.activeTestSession.violations} / 3`;
    if (S_STATE.activeTestSession.violations >= 3) {
      submitProctoredTest('submitted', 'Auto-submitted after 3 focus violations');
    } else {
      window.NX.toast(`Warning: Stay in the exam window (${S_STATE.activeTestSession.violations}/3)`, 'warning');
    }
  };
  window.addEventListener('blur', proctorBlurHandler);
}

let saveDebounce = null;
function updateTestAnswer(idx, val) {
  if (!S_STATE.activeTestSession) return;
  S_STATE.activeTestSession.answers[idx] = { answer: val, marked_for_review: false };
  clearTimeout(saveDebounce);
  saveDebounce = setTimeout(() => {
    if (!S_STATE.activeTestSession) return;
    fetch(`/api/student/live-tests/${encodeURIComponent(S_STATE.activeTestSession.testId)}/progress`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answers: S_STATE.activeTestSession.answers }),
    }).catch(() => {});
  }, 800);
}

async function submitProctoredTest(status = 'submitted', cancelReason = null) {
  if (!S_STATE.activeTestSession) return;
  const { testId, answers } = S_STATE.activeTestSession;
  cleanupTestProctoring();
  const res = await fetch(`/api/student/live-tests/${encodeURIComponent(testId)}/finish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ answers, status, cancel_reason: cancelReason }),
  });
  const data = await res.json();
  const m = document.getElementById('nx-stu-modal');
  m.classList.add('hidden'); m.classList.remove('flex');
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not submit test', 'error');
  window.NX.toast('Live test submitted!', 'success');
  loadStudentDashboard();
}

// --- AI Study Hub Notes & Voiceprint ---
function renderStudentNotes() {
  const list = document.getElementById('student-notes-list');
  if (S_STATE.notes.length === 0) {
    list.innerHTML = '<div class="p-6 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant">No course notes uploaded for your subjects yet.</div>';
    return;
  }
  list.innerHTML = S_STATE.notes.map((n) => `
    <article class="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-gutter-lg flex flex-col md:flex-row md:items-center justify-between gap-gutter-md shadow-sm">
      <div class="flex flex-col gap-1 flex-1 min-w-0">
        <span class="font-mono text-mono-sm uppercase text-light-secondary">${window.NX.esc(n.subject_name)} · ${window.NX.esc(n.teacher_name)}</span>
        <h3 class="font-headline text-headline-sm text-light-on-surface">${window.NX.esc(n.title)}</h3>
      </div>
      <div class="flex flex-wrap gap-2 shrink-0">
        <button type="button" onclick="openInteractiveReader('${window.NX.esc(n.id)}')" class="px-3 py-1.5 rounded-md bg-light-primary text-light-on-primary font-label text-label-sm">Interactive Reader</button>
        ${n.file_path ? `<a href="/api/student/notes/${encodeURIComponent(n.id)}/download" class="px-3 py-1.5 rounded-md border border-light-outline-variant font-label text-label-sm">Download</a>` : ''}
        <a href="/studio?prompt=${encodeURIComponent(`Explain the key concepts of '${n.title}' for ${n.subject_name}.`)}" class="px-3 py-1.5 rounded-md border border-light-outline-variant font-label text-label-sm">Ask AI Studio</a>
      </div>
    </article>
  `).join('');
}

function launchStudioWithPrompt(e) {
  e.preventDefault();
  const q = document.getElementById('aihub-quick-input').value.trim();
  window.location.href = q ? `/studio?prompt=${encodeURIComponent(q)}` : '/studio';
}

let stuVoiceRec = null;
let stuVoiceBlob = null;

async function toggleStudentVoiceRecord() {
  if (!stuVoiceRec) stuVoiceRec = window.NX.createWavRecorder();
  if (!stuVoiceRec.isRecording()) {
    await stuVoiceRec.start();
    document.getElementById('stu-voice-rec-lbl').textContent = 'Stop Recording';
    document.getElementById('stu-voice-status').textContent = 'Recording... say "My name is ..., I am present."';
  } else {
    stuVoiceBlob = await stuVoiceRec.stop();
    document.getElementById('stu-voice-rec-lbl').textContent = 'Re-record';
    document.getElementById('stu-voice-status').textContent = `Voice sample ready (${Math.round(stuVoiceBlob.size / 1024)} KB). Click Save Voiceprint.`;
    document.getElementById('stu-voice-save-btn').classList.remove('hidden');
  }
}

async function saveStudentVoiceProfile() {
  if (!stuVoiceBlob) return;
  const fd = new FormData();
  fd.append('audio', stuVoiceBlob, 'voice.wav');
  const res = await fetch('/api/student/voice', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) return window.NX.toast(data.error || 'Could not save voiceprint', 'error');
  window.NX.toast(data.message, 'success');
  document.getElementById('stu-voice-save-btn').classList.add('hidden');
}

// --- GPA Forecaster ---
function renderGpaForecaster() {
  const box = document.getElementById('gpa-forecaster-body');
  if (S_STATE.subjects.length === 0) {
    box.innerHTML = '<p class="text-body-sm text-light-on-surface-variant">Enroll in a subject first to simulate your attendance standing.</p>';
    return;
  }
  const opts = S_STATE.subjects.map((s, idx) =>
    `<option value="${idx}">${window.NX.esc(s.name)} (${window.NX.esc(s.subject_code)})</option>`
  ).join('');
  box.innerHTML = `
    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <label class="flex flex-col gap-1"><span class="font-label text-label-md">Select Subject</span>
        <select id="gpa-subj-sel" onchange="updateGpaSim()" class="rounded-md border border-light-outline-variant px-3 py-2">${opts}</select>
      </label>
      <div class="grid grid-cols-2 gap-2">
        <label class="flex flex-col gap-1"><span class="font-label text-label-md">Attend next classes</span>
          <input id="gpa-sim-attend" type="number" min="0" max="50" value="5" oninput="updateGpaSim()" class="rounded-md border border-light-outline-variant px-3 py-2">
        </label>
        <label class="flex flex-col gap-1"><span class="font-label text-label-md">Miss next classes</span>
          <input id="gpa-sim-miss" type="number" min="0" max="50" value="0" oninput="updateGpaSim()" class="rounded-md border border-light-outline-variant px-3 py-2">
        </label>
      </div>
    </div>
    <div id="gpa-sim-output" class="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2"></div>
  `;
  updateGpaSim();
}

function gradeFromPct(pct) {
  if (pct >= 95) return ['A+', 'Exceptional consistency! Top tier.'];
  if (pct >= 85) return ['A', 'Strong standing! Keep up this habit.'];
  if (pct >= 75) return ['B+', 'Good standing. Meets mandatory 75% criteria.'];
  if (pct >= 65) return ['C', 'Attendance Warning! Risk of debarment.'];
  return ['D/F', 'Critical Deficit! Below required threshold.'];
}

function updateGpaSim() {
  const idx = Number(document.getElementById('gpa-subj-sel')?.value || 0);
  const s = S_STATE.subjects[idx];
  if (!s) return;
  const addAtt = Math.max(0, Number(document.getElementById('gpa-sim-attend')?.value || 0));
  const addMiss = Math.max(0, Number(document.getElementById('gpa-sim-miss')?.value || 0));
  const newTot = s.total_classes + addAtt + addMiss;
  const newAtt = s.attended_classes + addAtt;
  const simPct = newTot > 0 ? (100 * newAtt / newTot) : 100;
  const [grade, advice] = gradeFromPct(simPct);

  document.getElementById('gpa-sim-output').innerHTML = `
    <div class="p-4 rounded-lg bg-light-surface-container-low border border-light-outline-variant">
      <div class="font-mono text-mono-sm uppercase text-light-on-surface-variant">CURRENT</div>
      <div class="font-display text-headline-lg text-light-primary tabular-nums">${s.attendance_pct}%</div>
      <div class="text-body-sm text-light-on-surface-variant">${s.attended_classes} / ${s.total_classes} classes</div>
    </div>
    <div class="p-4 rounded-lg bg-light-surface-container-low border border-light-outline-variant">
      <div class="font-mono text-mono-sm uppercase text-light-secondary">SIMULATED</div>
      <div class="font-display text-headline-lg text-light-secondary tabular-nums">${simPct.toFixed(1)}%</div>
      <div class="text-body-sm text-light-on-surface-variant">${newAtt} / ${newTot} classes</div>
    </div>
    <div class="p-4 rounded-lg bg-success-container text-on-success-container">
      <div class="font-mono text-mono-sm uppercase">PROJECTED STANDING</div>
      <div class="font-display text-headline-lg">${grade}</div>
      <div class="text-body-sm">${advice}</div>
    </div>
  `;
}

// --- Study Buddies ---
function renderStudyBuddies() {
  const box = document.getElementById('study-buddies-body');
  if (S_STATE.subjects.length === 0) {
    box.innerHTML = '<p class="text-body-sm text-light-on-surface-variant">Enroll in a subject first to find classmates.</p>';
    return;
  }
  const opts = S_STATE.subjects.map((s) =>
    `<option value="${window.NX.esc(s.subject_id)}" data-name="${window.NX.esc(s.name)}">${window.NX.esc(s.name)} (${window.NX.esc(s.subject_code)})</option>`
  ).join('');
  box.innerHTML = `
    <div class="flex flex-wrap gap-3 items-end">
      <label class="flex-1 min-w-64 flex flex-col gap-1"><span class="font-label text-label-md">Select Subject</span>
        <select id="buddy-subj-sel" onchange="loadBuddyPeers()" class="rounded-md border border-light-outline-variant px-3 py-2">${opts}</select>
      </label>
      <button id="buddy-chal-btn" type="button" onclick="generateBuddyChallenge()" class="px-4 py-2 rounded-md bg-light-primary text-light-on-primary font-label text-label-md">Generate Collaborative Challenge</button>
    </div>
    <div id="buddy-peers-list" class="flex flex-wrap gap-2"></div>
    <div id="buddy-challenge-output" class="hidden p-4 rounded-lg bg-light-surface-container-low border border-light-outline-variant"></div>
  `;
  loadBuddyPeers();
}

async function loadBuddyPeers() {
  const sel = document.getElementById('buddy-subj-sel');
  if (!sel) return;
  const sid = sel.value;
  const res = await fetch(`/api/student/study-buddies/${encodeURIComponent(sid)}`);
  const data = await res.json();
  const list = document.getElementById('buddy-peers-list');
  if (!data.ok || !data.peers?.length) {
    list.innerHTML = '<span class="text-body-sm text-light-on-surface-variant">No other classmates enrolled in this subject yet.</span>';
    return;
  }
  list.innerHTML = data.peers.map((p) =>
    `<a href="/student/challenge?subject_id=${encodeURIComponent(sid)}" class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-light-secondary-container text-light-on-secondary-container font-body text-label-sm hover:opacity-90">
      <span>${window.NX.esc(p.name)}</span>
      <span class="text-light-secondary">Challenge →</span>
    </a>`
  ).join('');
}

async function generateBuddyChallenge() {
  const sel = document.getElementById('buddy-subj-sel');
  const sid = sel.value;
  const sname = sel.options[sel.selectedIndex].dataset.name;
  const btn = document.getElementById('buddy-chal-btn');
  btn.disabled = true; btn.textContent = 'Generating...';
  try {
    const res = await fetch(`/api/student/study-buddies/${encodeURIComponent(sid)}/challenge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject_name: sname }),
    });
    const data = await res.json();
    if (!data.ok) return window.NX.toast(data.error || 'Could not generate challenge', 'error');
    const out = document.getElementById('buddy-challenge-output');
    out.classList.remove('hidden');
    out.innerHTML = window.NX.renderMarkdown(data.challenge);
  } finally {
    btn.disabled = false; btn.textContent = 'Generate Collaborative Challenge';
  }
}

document.addEventListener('DOMContentLoaded', () => {
  switchStudentTab(window.INITIAL_STUDENT_TAB || 'subjects');
  loadStudentDashboard();
});

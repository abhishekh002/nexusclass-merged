import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { PGlite } from "../.local-db-check/node_modules/@electric-sql/pglite/dist/index.js";

const db = new PGlite();
const read = (name) => readFile(new URL("../" + name, import.meta.url), "utf8");
const scalar = async (sql, args = []) => Object.values((await db.query(sql, args)).rows[0])[0];
const teacherId = "7f000000-0000-4000-8000-000000000001";
const studentId = "7f000000-0000-4000-8000-000000000002";
const question = [{ question: "What is 2 + 2?", options: ["3", "4", "5", "6"], answer_index: 1, marks: 2 }];
try {
  await db.exec(
    "create role anon; create role authenticated; create role service_role bypassrls;" +
    "create schema auth; create schema storage;" +
    "create table auth.users (id uuid primary key, email text, raw_user_meta_data jsonb);" +
    "create table storage.buckets (id text primary key, name text unique, public boolean);" +
    "create function auth.uid() returns uuid language sql stable " +
    "as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;" +
    "grant usage on schema auth to authenticated;"
  );
  await db.exec(await read("supabase/migrations/202612100001_classroom.sql"));
  await db.exec(await read("supabase/migrations/202612100002_examspace.sql"));
  console.log("Applied both SQL migrations to local PostgreSQL.");

  await db.exec("set role service_role;");
  await db.query(
    "insert into public.teachers (username, email, name, password_hash) values ($1, $2, $3, $4)",
    ["demo_teacher", "teacher-demo@example.invalid", "Demo Teacher", "local-test-fixture"]
  );
  await db.exec("reset role;");
  const seed = await read("supabase/demo_dataset.sql");
  await db.exec(seed);
  await db.exec(seed);
  for (const [table, count] of Object.entries({
    teachers: 1, students: 12, subjects: 2, subject_students: 12, attendance_logs: 60,
    course_notes: 2, course_assessments: 2, assessment_submissions: 12, course_live_tests: 2
  })) assert.equal(Number(await scalar("select count(*) from public." + table)), count, table);
  assert.equal(Number(await scalar("select count(*) from storage.buckets where not public")), 2);
  console.log("Demo dataset contains the expected records after two runs.");

  await db.query(
    "insert into auth.users (id, email, raw_user_meta_data) values ($1, 'instructor@example.test', '{}'), ($2, 'student@example.test', '{\"role\":\"teacher\"}')",
    [teacherId, studentId]
  );
  assert.equal(await scalar("select role from public.exam_profiles where user_id = $1", [studentId]), "student");
  await db.query("update public.exam_profiles set role = 'teacher' where user_id = $1", [teacherId]);
  await db.exec("set role authenticated;");
  await db.query("select set_config('request.jwt.claim.sub', $1, false)", [teacherId]);
  const createExam = "insert into public.exam_tests (teacher_id,title,duration_minutes,starts_at,deadline_at,questions) values ($1, 'Sample quiz', 15, now() - interval '2 minutes', now() + interval '1 hour', $2::jsonb) returning id";
  const examId = await scalar(createExam, [teacherId, JSON.stringify(question)]);
  await db.query("select set_config('request.jwt.claim.sub', $1, false)", [studentId]);
  assert.equal(Number(await scalar("select count(*) from public.exam_tests")), 0);
  await assert.rejects(() => scalar(createExam, [studentId, JSON.stringify(question)]), /row-level security/);
  await db.exec("reset role; set role anon;");
  await assert.rejects(() => scalar("select password_hash from public.teachers limit 1"), /permission denied/);
  await assert.rejects(() => scalar("select questions from public.exam_tests limit 1"), /permission denied/);

  const preview = await scalar("select public.exam_get_shared_test($1)", [examId]);
  assert.equal(preview.id, examId);
  assert.equal(preview.questions, undefined);
  const attempt = await scalar("select public.exam_begin_test($1, 'Test Student', 'student@example.test')", [examId]);
  assert.deepEqual(attempt.questions, [{ question: "What is 2 + 2?", options: ["3", "4", "5", "6"], marks: 2 }]);
  await assert.rejects(
    () => scalar("select public.exam_begin_test($1, 'Test Student', 'student@example.test')", [examId]),
    /already started/
  );
  const score = await scalar("select public.exam_submit_test($1, '[1]', 0)", [attempt.attempt_id]);
  assert.equal(score.status, "submitted");
  assert.equal(score.score, 2);
  const retry = await scalar("select public.exam_submit_test($1, '[1]', 0)", [attempt.attempt_id]);
  assert.deepEqual(retry, score);
  await db.exec("reset role; set role authenticated;");
  await db.query("select set_config('request.jwt.claim.sub', $1, false)", [teacherId]);
  assert.equal(Number(await scalar("select count(*) from public.exam_submissions")), 1);
  console.log("ExamSpace teacher permissions, private answer keys, timed attempt, grading, and retry passed.");
} finally {
  await db.close();
}


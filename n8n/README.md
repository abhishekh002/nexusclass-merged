# Snap-Class n8n automation

This add-on sends a Telegram alert when a teacher publishes a course live test in Snap-Class. It uses a Supabase Database Webhook and the Telegram notification pattern from the [awesome-n8n-templates Telegram collection](https://github.com/enescingoz/awesome-n8n-templates/tree/main/Telegram). The workflow is adapted for Snap-Class; it is not a copied repository template.

## What it sends

- Test title
- Scheduled start, formatted in India time
- Duration
- Topics

The workflow does not include student information or test questions in its Telegram message. Successful and failed n8n execution data are disabled in workflow settings because Supabase's row event contains the full inserted record, including question data.

## Setup

1. In n8n, import `n8n/workflows/live-test-published-telegram.json`.
2. Create a **Header Auth** credential for the `Receive Supabase event` node. Use header name `x-snapclass-webhook-secret` and choose a long random value. Save the credential on the node.
3. Create a Telegram bot with BotFather, start a conversation with the bot, and get the teacher's chat ID. Create a Telegram API credential in n8n and select it on `Send Telegram alert`.
4. Replace `REPLACE_WITH_TEACHER_TELEGRAM_CHAT_ID` in that node with the teacher's chat ID.
5. Save the workflow and copy its **Production URL** from the webhook node.
6. In Supabase Dashboard, open **Database → Webhooks** and create a webhook with:
   - Table: `public.course_live_tests`
   - Events: `INSERT` only
   - Method: `POST`
   - URL: the n8n Production URL
   - Header: `x-snapclass-webhook-secret` with the same random value from step 2
7. Activate the workflow. Publish a test in Snap-Class to confirm the Telegram alert arrives.

Use a private Telegram chat with the intended teacher. Do not put bot tokens, webhook secrets, Supabase service keys, or other credentials in this repository. The `questions` column is sensitive: limit access to the Supabase webhook and n8n instance, and keep execution data disabled.

## Payload expected

Supabase sends an INSERT event with a `record` object containing `title`, `scheduled_start`, `duration_minutes`, and `topics`. The Code node ignores non-INSERT events and formats only these fields for Telegram.

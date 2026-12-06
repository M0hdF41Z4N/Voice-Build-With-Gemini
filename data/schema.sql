-- saathi database: support tickets, reminders, mock WhatsApp outbox, audit log. Idempotent.
create table if not exists tickets(
  id text primary key,
  file_id text not null,
  subject text not null,
  status text not null,
  opened_on date not null
);

create table if not exists reminders(
  id serial primary key,
  file_id text not null,
  due_on date not null,
  text text not null,
  created_at timestamptz not null default now()
);

create table if not exists outbox(
  id serial primary key,
  file_id text not null,
  channel text not null,
  to_last4 text not null,
  body text not null,
  status text not null,
  created_at timestamptz not null default now()
);

-- append-only: reset never touches it
create table if not exists audit_log(
  id bigserial primary key,
  session_id text not null,
  at timestamptz not null default now(),
  kind text not null,
  payload jsonb not null
);

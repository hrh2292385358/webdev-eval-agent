-- Run this in the Supabase SQL editor (Dashboard -> SQL Editor -> New query).
-- Creates the two tables the app uses for persistent job + library state.
-- The xlsx files themselves live in a Storage bucket (see the deploy guide).

create table if not exists eval_jobs (
    id         text primary key,
    created    text,
    job        jsonb not null,
    updated_at timestamptz not null default now()
);

create table if not exists eval_library (
    id         text primary key,
    created    text,
    entry      jsonb not null,
    updated_at timestamptz not null default now()
);

-- Helpful for the "newest first" listings.
create index if not exists eval_jobs_created_idx    on eval_jobs (created desc);
create index if not exists eval_library_created_idx on eval_library (created desc);

-- NOTE on security:
-- The app talks to Supabase with the SERVICE ROLE key from the server side,
-- which bypasses Row Level Security. Do NOT expose that key in the browser.
-- These tables are only reached through your FastAPI backend, so leaving RLS
-- off (default) is fine for this setup. If you later add browser-side access
-- with the anon key, enable RLS and add policies.

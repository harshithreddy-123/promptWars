create extension if not exists vector;

create table if not exists public.items (
    id text primary key,
    owner_id text not null,
    kind text not null check (kind in ('lost', 'found')),
    title varchar(100) not null,
    category varchar(50) not null,
    description text not null,
    location varchar(180) not null,
    occurred_at timestamptz not null,
    text_embedding_json text,
    image_embedding_json text,
    description_vector vector(384),
    visual_vector vector(512),
    visual_attributes_json text not null default '{}',
    latitude double precision check (latitude between -90 and 90),
    longitude double precision check (longitude between -180 and 180),
    fingerprint varchar(64) not null unique,
    image_storage_path text,
    created_at timestamptz not null default now(),
    check ((latitude is null) = (longitude is null))
);

create index if not exists ix_items_kind on public.items(kind);
create index if not exists ix_items_owner_id on public.items(owner_id);
create index if not exists ix_items_description_vector_hnsw
    on public.items using hnsw (description_vector vector_cosine_ops);
create index if not exists ix_items_visual_vector_hnsw
    on public.items using hnsw (visual_vector vector_cosine_ops);

create table if not exists public.matches (
    id text primary key,
    lost_id text not null references public.items(id) on delete cascade,
    found_id text not null references public.items(id) on delete cascade,
    score double precision not null check (score between 0 and 100),
    reasons text not null,
    components_json text not null default '{}',
    conflicts_json text not null default '[]',
    confidence_level varchar(16) not null default 'low',
    ambiguous boolean not null default false,
    status varchar(32) not null default 'potential',
    unique(lost_id, found_id)
);
create index if not exists ix_match_status on public.matches(status);

create table if not exists public.item_private_clues (
    item_id text primary key references public.items(id) on delete cascade,
    owner_id text not null,
    clues_json text not null,
    created_at timestamptz not null default now()
);

create table if not exists public.verifications (
    id text primary key,
    match_id text not null unique references public.matches(id) on delete cascade,
    questions text not null,
    answers text not null default '[]',
    evaluation text not null default '{}',
    status varchar(32) not null default 'pending',
    created_at timestamptz not null default now()
);

create table if not exists public.notifications (
    id text primary key,
    recipient varchar(320) not null,
    match_id text not null references public.matches(id) on delete cascade,
    channel varchar(16) not null default 'email',
    status varchar(32) not null default 'queued',
    attempts integer not null default 0,
    error text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique(recipient, match_id, channel)
);

create table if not exists public.recovery_events (
    id text primary key,
    match_id text not null references public.matches(id) on delete cascade,
    actor varchar(320) not null,
    from_status varchar(32) not null,
    to_status varchar(32) not null,
    reason text,
    created_at timestamptz not null default now()
);

create table if not exists public.audit_events (
    id text primary key,
    actor_id text not null,
    action varchar(64) not null,
    resource_type varchar(32) not null,
    resource_id text not null,
    metadata_json text not null default '{}',
    created_at timestamptz not null default now()
);

create index if not exists ix_audit_actor on public.audit_events(actor_id);
create index if not exists ix_audit_action on public.audit_events(action);
create index if not exists ix_audit_resource on public.audit_events(resource_id);

alter table public.items enable row level security;
alter table public.matches enable row level security;
alter table public.item_private_clues enable row level security;
alter table public.verifications enable row level security;
alter table public.notifications enable row level security;
alter table public.recovery_events enable row level security;
alter table public.audit_events enable row level security;

-- Mutation policies require this claim, which only the authenticated API transaction adds.
drop policy if exists "public report details are readable" on public.items;
create policy "public report details are readable" on public.items
    for select to authenticated using (true);
drop policy if exists "users create own reports" on public.items;
create policy "users create own reports" on public.items
    for insert to authenticated with check (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    );
drop policy if exists "owners update own reports" on public.items;
create policy "owners update own reports" on public.items
    for update to authenticated using (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    ) with check (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    );

drop policy if exists "users read matches involving their reports" on public.matches;
create policy "users read matches involving their reports" on public.matches
    for select to authenticated using (
        exists(select 1 from public.items i where i.id = lost_id and i.owner_id = auth.uid()::text)
        or exists(select 1 from public.items i where i.id = found_id and i.owner_id = auth.uid()::text)
        or (auth.jwt()->'app_metadata'->>'role') = 'admin'
    );
drop policy if exists "users insert matches involving their reports" on public.matches;
create policy "users insert matches involving their reports" on public.matches
    for insert to authenticated with check (
        auth.jwt()->>'casefile_internal' = 'true' and (
            exists(select 1 from public.items i where i.id = lost_id and i.owner_id = auth.uid()::text)
            or exists(select 1 from public.items i where i.id = found_id and i.owner_id = auth.uid()::text)
        )
    );
drop policy if exists "report owners refresh match scores" on public.matches;
create policy "report owners refresh match scores" on public.matches
    for update to authenticated using (
        auth.jwt()->>'casefile_internal' = 'true' and (
            exists(select 1 from public.items i where i.id = lost_id and i.owner_id = auth.uid()::text)
            or exists(select 1 from public.items i where i.id = found_id and i.owner_id = auth.uid()::text)
        )
    ) with check (
        auth.jwt()->>'casefile_internal' = 'true' and (
            exists(select 1 from public.items i where i.id = lost_id and i.owner_id = auth.uid()::text)
            or exists(select 1 from public.items i where i.id = found_id and i.owner_id = auth.uid()::text)
        )
    );
drop policy if exists "admins update matches" on public.matches;
create policy "admins update matches" on public.matches
    for update to authenticated using ((auth.jwt()->'app_metadata'->>'role') = 'admin')
    with check ((auth.jwt()->'app_metadata'->>'role') = 'admin');

drop policy if exists "owners and admins read private clues" on public.item_private_clues;
create policy "owners and admins read private clues" on public.item_private_clues
    for select to authenticated using (
        owner_id = auth.uid()::text or (auth.jwt()->'app_metadata'->>'role') = 'admin'
    );
drop policy if exists "owners insert private clues" on public.item_private_clues;
create policy "owners insert private clues" on public.item_private_clues
    for insert to authenticated with check (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    );
drop policy if exists "owners update private clues" on public.item_private_clues;
create policy "owners update private clues" on public.item_private_clues
    for update to authenticated using (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    ) with check (
        owner_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    );

drop policy if exists "admins manage verification records" on public.verifications;
create policy "admins manage verification records" on public.verifications
    for all to authenticated using ((auth.jwt()->'app_metadata'->>'role') = 'admin')
    with check ((auth.jwt()->'app_metadata'->>'role') = 'admin');

drop policy if exists "users read own notifications" on public.notifications;
create policy "users read own notifications" on public.notifications
    for select to authenticated using (lower(recipient) = lower(auth.jwt()->>'email'));
drop policy if exists "users create own notifications" on public.notifications;
create policy "users create own notifications" on public.notifications
    for insert to authenticated with check (
        lower(recipient) = lower(auth.jwt()->>'email') and auth.jwt()->>'casefile_internal' = 'true'
    );
drop policy if exists "users update own notification delivery" on public.notifications;
create policy "users update own notification delivery" on public.notifications
    for update to authenticated using (
        lower(recipient) = lower(auth.jwt()->>'email') and auth.jwt()->>'casefile_internal' = 'true'
    ) with check (
        lower(recipient) = lower(auth.jwt()->>'email') and auth.jwt()->>'casefile_internal' = 'true'
    );
drop policy if exists "admins update notifications" on public.notifications;
create policy "admins update notifications" on public.notifications
    for update to authenticated using ((auth.jwt()->'app_metadata'->>'role') = 'admin')
    with check ((auth.jwt()->'app_metadata'->>'role') = 'admin');

drop policy if exists "owners and admins read recovery history" on public.recovery_events;
create policy "owners and admins read recovery history" on public.recovery_events
    for select to authenticated using (
        exists(
            select 1 from public.matches m join public.items i
                on i.id in (m.lost_id, m.found_id)
            where m.id = match_id and (i.owner_id = auth.uid()::text or
                (auth.jwt()->'app_metadata'->>'role') = 'admin')
        )
    );
drop policy if exists "admins write recovery history" on public.recovery_events;
create policy "admins write recovery history" on public.recovery_events
    for insert to authenticated with check ((auth.jwt()->'app_metadata'->>'role') = 'admin');

drop policy if exists "actors and admins read audit events" on public.audit_events;
create policy "actors and admins read audit events" on public.audit_events
    for select to authenticated using (
        actor_id = auth.uid()::text or (auth.jwt()->'app_metadata'->>'role') = 'admin'
    );
drop policy if exists "authenticated actors write audit events" on public.audit_events;
create policy "authenticated actors write audit events" on public.audit_events
    for insert to authenticated with check (
        actor_id = auth.uid()::text and auth.jwt()->>'casefile_internal' = 'true'
    );

insert into storage.buckets(id, name, public, file_size_limit, allowed_mime_types)
values ('item-photos', 'item-photos', false, 5242880, array['image/jpeg','image/png','image/webp'])
on conflict (id) do update set public = false, file_size_limit = 5242880,
    allowed_mime_types = array['image/jpeg','image/png','image/webp'];

drop policy if exists "owners read their private item photos" on storage.objects;
create policy "owners read their private item photos" on storage.objects
    for select to authenticated using (
        bucket_id = 'item-photos' and (storage.foldername(name))[1] = auth.uid()::text
    );
drop policy if exists "owners upload private item photos" on storage.objects;
create policy "owners upload private item photos" on storage.objects
    for insert to authenticated with check (
        bucket_id = 'item-photos' and (storage.foldername(name))[1] = auth.uid()::text
    );
drop policy if exists "owners update private item photos" on storage.objects;
create policy "owners update private item photos" on storage.objects
    for update to authenticated using (
        bucket_id = 'item-photos' and (storage.foldername(name))[1] = auth.uid()::text
    ) with check (
        bucket_id = 'item-photos' and (storage.foldername(name))[1] = auth.uid()::text
    );

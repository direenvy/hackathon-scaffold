-- Domain-neutral on purpose. An "item" is one piece of inbound work: an email, a
-- form submission, a document, a complaint. Rename it on the day once you know
-- what the 8:40 reveal actually is.
--
-- The lifecycle mirrors the pilot blueprint: something arrives (NEW), the model
-- classifies it and drafts a response (DRAFTED), a human accepts or rejects that
-- draft (APPROVED / REJECTED). Nothing leaves the system without a human step.

create table if not exists item (
    id            integer primary key autoincrement,
    received_at   text    not null,
    source        text    not null default 'manual',
    body          text    not null,

    status        text    not null default 'NEW',

    category      text,
    confidence    real,
    draft         text,
    reasoning     text,
    model         text,

    decided_at    text,
    decided_by    text,
    final_text    text
);

create index if not exists idx_item_status on item (status);
create index if not exists idx_item_received on item (received_at desc);

-- Every state change, appended. This is what you show a judge who asks "how do
-- you know what the AI did?" and what an auditor would ask for in a real pilot.
create table if not exists item_event (
    id          integer primary key autoincrement,
    item_id     integer not null references item (id),
    at          text    not null,
    kind        text    not null,
    actor       text    not null,
    detail      text
);

create index if not exists idx_event_item on item_event (item_id, id);

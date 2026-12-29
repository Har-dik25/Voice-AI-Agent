CREATE TABLE IF NOT EXISTS dispatch (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    run_id TEXT NOT NULL,
    service_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    opt_out BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS technicians (
    technician_id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visits (
    visit_id TEXT PRIMARY KEY,
    customer_id TEXT UNIQUE NOT NULL REFERENCES customers,
    appliance TEXT NOT NULL,
    original_tech TEXT REFERENCES technicians,
    original_slot TEXT,
    released_by TEXT REFERENCES visits,
    status TEXT NOT NULL CHECK (status IN ('held','offered','confirmed','cancelled','review','waiting','expired','declined')),
    reason TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS waiting_list (
    visit_id TEXT PRIMARY KEY REFERENCES visits,
    joined_at TEXT NOT NULL,
    windows TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedule (
    service_date TEXT NOT NULL,
    technician_id TEXT NOT NULL REFERENCES technicians,
    slot_id TEXT NOT NULL CHECK (slot_id IN ('08:00-10:00','10:00-12:00','12:00-14:00','14:00-16:00')),
    visit_id TEXT UNIQUE NOT NULL REFERENCES visits,
    status TEXT NOT NULL CHECK (status IN ('held','offered','confirmed')),
    PRIMARY KEY (service_date, technician_id, slot_id)
);
CREATE TABLE IF NOT EXISTS call_responses (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    visit_id TEXT NOT NULL REFERENCES visits,
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    raw TEXT,
    reply TEXT,
    decision TEXT,
    reason TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id,visit_id,seq)
);
CREATE TABLE IF NOT EXISTS reviews (
    event_id TEXT PRIMARY KEY REFERENCES call_responses,
    reviewer TEXT NOT NULL,
    disposition TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    event_id TEXT PRIMARY KEY,
    document TEXT NOT NULL,
    delivered BOOLEAN NOT NULL DEFAULT FALSE
);

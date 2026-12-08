CREATE TABLE archived_bag_checks (
    sample_ref text PRIMARY KEY,
    bay text NOT NULL,
    bag_count integer NOT NULL CHECK(bag_count BETWEEN 1 AND 100),
    seconds_at_risk integer NOT NULL CHECK(seconds_at_risk BETWEEN 30 AND 360 AND seconds_at_risk%30=0),
    completed boolean NOT NULL
);
CREATE TABLE hatch_openings (
    group_code text PRIMARY KEY REFERENCES stored_bag_groups(code),
    job_id bigint NOT NULL REFERENCES jobs(id),
    hatch_ref text NOT NULL UNIQUE,
    opened_at timestamptz NOT NULL,
    sealed_at timestamptz NOT NULL CHECK(sealed_at>opened_at),
    scanned_count integer NOT NULL CHECK(scanned_count>0),
    witnessed_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE terminal_deliveries (
    group_code text PRIMARY KEY REFERENCES hatch_openings(group_code),
    terminal_ref text NOT NULL UNIQUE,
    accepted_at timestamptz NOT NULL,
    bag_count integer NOT NULL CHECK(bag_count>0),
    accepted_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE delivered_bag_tags (
    group_code text NOT NULL REFERENCES terminal_deliveries(group_code),
    bag_tag text NOT NULL UNIQUE,
    PRIMARY KEY(group_code,bag_tag),
    FOREIGN KEY(group_code,bag_tag) REFERENCES stored_bag_tags(group_code,bag_tag)
);

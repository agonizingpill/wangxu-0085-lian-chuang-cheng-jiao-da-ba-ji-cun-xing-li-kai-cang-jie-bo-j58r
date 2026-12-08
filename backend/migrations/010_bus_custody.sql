CREATE TABLE coach_trips (
    code text PRIMARY KEY,
    plate text NOT NULL,
    line_name text NOT NULL
);
CREATE TABLE coach_stops (
    trip text NOT NULL REFERENCES coach_trips(code),
    stop_code text NOT NULL,
    sequence integer NOT NULL CHECK(sequence>0),
    arrival_at timestamptz NOT NULL,
    departure_at timestamptz NOT NULL CHECK(departure_at>arrival_at),
    stop_role text NOT NULL CHECK(stop_role IN ('intermediate','terminal')),
    PRIMARY KEY(trip,stop_code),
    UNIQUE(trip,sequence)
);
CREATE TABLE coach_bays (
    trip text NOT NULL REFERENCES coach_trips(code),
    bay text NOT NULL,
    tag_capacity integer NOT NULL CHECK(tag_capacity BETWEEN 1 AND 120),
    PRIMARY KEY(trip,bay)
);
CREATE TABLE stored_bag_groups (
    code text PRIMARY KEY,
    trip text NOT NULL REFERENCES coach_trips(code),
    bay text NOT NULL,
    middle_stop text NOT NULL,
    terminal_stop text NOT NULL,
    declared_bags integer NOT NULL CHECK(declared_bags BETWEEN 1 AND 100),
    folio_ref text NOT NULL UNIQUE,
    placed_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY(trip,bay) REFERENCES coach_bays(trip,bay),
    FOREIGN KEY(trip,middle_stop) REFERENCES coach_stops(trip,stop_code),
    FOREIGN KEY(trip,terminal_stop) REFERENCES coach_stops(trip,stop_code),
    CHECK(middle_stop<>terminal_stop)
);
CREATE TABLE stored_bag_tags (
    group_code text NOT NULL REFERENCES stored_bag_groups(code),
    bag_tag text NOT NULL UNIQUE,
    PRIMARY KEY(group_code,bag_tag)
);

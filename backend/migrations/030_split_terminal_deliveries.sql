-- 终点允许按实收标签分批签收：已到件先签，欠件随下一班同线车补到后并回原单。
-- 同一寄存单从“仅一条签收”改为“多条签收”，每件标签记录其实际承运车号。

-- 旧外键由 group_code 指向 terminal_deliveries 的主键，主键改造前先摘除。
DO $$
DECLARE
    constraint_name text;
BEGIN
    -- delivered_bag_tags 上引用 terminal_deliveries 的外键（主键即将变更）。
    FOR constraint_name IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'delivered_bag_tags'::regclass
          AND confrelid = 'terminal_deliveries'::regclass
    LOOP
        EXECUTE format('ALTER TABLE delivered_bag_tags DROP CONSTRAINT %I', constraint_name);
    END LOOP;
    -- terminal_deliveries.group_code 原有的列级外键，稍后以命名约束重建。
    FOR constraint_name IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'terminal_deliveries'::regclass
          AND confrelid = 'hatch_openings'::regclass
    LOOP
        EXECUTE format('ALTER TABLE terminal_deliveries DROP CONSTRAINT %I', constraint_name);
    END LOOP;
END $$;

-- terminal_deliveries：主键改为代理键，group_code 降级为普通外键，一条寄存单可多次签收。
ALTER TABLE terminal_deliveries DROP CONSTRAINT terminal_deliveries_pkey;
ALTER TABLE terminal_deliveries ADD COLUMN delivery_id bigint GENERATED ALWAYS AS IDENTITY;
ALTER TABLE terminal_deliveries ADD CONSTRAINT terminal_deliveries_pkey PRIMARY KEY (delivery_id);
ALTER TABLE terminal_deliveries ADD CONSTRAINT terminal_deliveries_group_fkey
    FOREIGN KEY (group_code) REFERENCES hatch_openings(group_code);
ALTER TABLE terminal_deliveries ADD COLUMN carrier_plate text;

-- 已有数据（若存在）按登记班次的原车号回填承运车。
UPDATE terminal_deliveries d
SET carrier_plate = t.plate
FROM stored_bag_groups g
JOIN coach_trips t ON t.code = g.trip
WHERE g.code = d.group_code
  AND d.carrier_plate IS NULL;
ALTER TABLE terminal_deliveries ALTER COLUMN carrier_plate SET NOT NULL;

-- delivered_bag_tags：逐件挂到具体签收批次，并记录该件实际承运车号。
ALTER TABLE delivered_bag_tags ADD COLUMN delivery_id bigint;
ALTER TABLE delivered_bag_tags ADD COLUMN carrier_plate text;

UPDATE delivered_bag_tags tag
SET delivery_id = d.delivery_id
FROM terminal_deliveries d
WHERE d.group_code = tag.group_code
  AND tag.delivery_id IS NULL;
UPDATE delivered_bag_tags tag
SET carrier_plate = d.carrier_plate
FROM terminal_deliveries d
WHERE d.delivery_id = tag.delivery_id
  AND tag.carrier_plate IS NULL;

ALTER TABLE delivered_bag_tags ALTER COLUMN delivery_id SET NOT NULL;
ALTER TABLE delivered_bag_tags ALTER COLUMN carrier_plate SET NOT NULL;
ALTER TABLE delivered_bag_tags ADD CONSTRAINT delivered_bag_tags_delivery_fkey
    FOREIGN KEY (delivery_id) REFERENCES terminal_deliveries(delivery_id);
CREATE INDEX delivered_bag_tags_delivery_idx ON delivered_bag_tags(delivery_id);

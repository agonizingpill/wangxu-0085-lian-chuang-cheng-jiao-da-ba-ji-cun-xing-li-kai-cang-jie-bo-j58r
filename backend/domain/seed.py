"""Seed two coaches, a short-stop alternative, and synthetic observed/censored checks."""


def seed(conn):
    conn.execute(
        """
        INSERT INTO coach_trips(code,plate,line_name) VALUES
          ('BLUE-L18','COACH-48','岚西城郊快线'),
          ('BLUE-L19','COACH-49','岚西短停试线'),
          ('BLUE-L20','COACH-50','岚西城郊快线') ON CONFLICT(code) DO NOTHING
        """
    )
    with conn.cursor() as cursor:
        for code, stop_time in (("BLUE-L18","10:11"),("BLUE-L19","10:06")):
            cursor.executemany(
                """
                INSERT INTO coach_stops(trip,stop_code,sequence,arrival_at,departure_at,stop_role)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(trip,stop_code) DO NOTHING
                """, [(code,"BEND-MID",2,"2026-11-30T10:05:00+08:00",f"2026-11-30T{stop_time}:00+08:00","intermediate"),
                      (code,"LAKE-END",3,"2026-11-30T10:55:00+08:00","2026-11-30T11:12:00+08:00","terminal")],
            )
            cursor.executemany(
                "INSERT INTO coach_bays(trip,bay,tag_capacity) VALUES(%s,%s,%s) ON CONFLICT(trip,bay) DO NOTHING",
                [(code,"BAY-L",8),(code,"BAY-R",12)],
            )
        # 同线下一班车：终点晚 90 分钟，承接仍挂在原寄存单上的欠件。
        cursor.executemany(
            """
            INSERT INTO coach_stops(trip,stop_code,sequence,arrival_at,departure_at,stop_role)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(trip,stop_code) DO NOTHING
            """, [("BLUE-L20","BEND-MID",2,"2026-11-30T11:35:00+08:00","2026-11-30T11:41:00+08:00","intermediate"),
                  ("BLUE-L20","LAKE-END",3,"2026-11-30T12:25:00+08:00","2026-11-30T12:42:00+08:00","terminal")],
        )
        cursor.executemany(
            "INSERT INTO coach_bays(trip,bay,tag_capacity) VALUES(%s,%s,%s) ON CONFLICT(trip,bay) DO NOTHING",
            [("BLUE-L20","BAY-L",8),("BLUE-L20","BAY-R",12)],
        )
        records = []
        for bay in ("BAY-L","BAY-R"):
            for index in range(32):
                seconds = (60,90,120,150,120,150,90,180)[index%8]
                records.append((f"ARC-{bay}-{index:02}",bay,2+index%4,seconds,index%7!=0))
        cursor.executemany(
            """
            INSERT INTO archived_bag_checks(sample_ref,bay,bag_count,seconds_at_risk,completed)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT(sample_ref) DO NOTHING
            """, records,
        )

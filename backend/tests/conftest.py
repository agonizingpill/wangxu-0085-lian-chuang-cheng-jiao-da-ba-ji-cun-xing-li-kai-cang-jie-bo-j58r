import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql://wangxu@/wangxu?host=/tmp/pgrun&port=55432",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0085")
os.environ.setdefault("JWT_SECRET", "0123456789abcdef0123456789abcdef")
os.environ.setdefault("SEED_DEMO", "true")
os.environ.setdefault("DEMO_ADMIN_PASSWORD", "admin-wangxu-demo")
os.environ.setdefault("DEMO_OPERATOR_PASSWORD", "operator-wangxu-demo")
os.environ.setdefault("DEMO_VIEWER_PASSWORD", "viewer-wangxu-demo")

import pytest

from core import readiness
from core.db import transaction


class _FakeRedis:
    def ping(self):
        return True

    def set(self, *args, **kwargs):
        return True

    def exists(self, *args):
        return 1


# 本地测试环境不启动 Redis；健康检查与心跳逻辑用内存替身。
readiness.cache = _FakeRedis()


@pytest.fixture(autouse=True)
def clean_database():
    with transaction() as conn:
        conn.execute(
            """
            DO $drop$
            DECLARE r record;
            BEGIN
                FOR r IN (SELECT tablename FROM pg_tables WHERE schemaname='public')
                LOOP
                    EXECUTE format('DROP TABLE IF EXISTS %I CASCADE', r.tablename);
                END LOOP;
            END $drop$
            """
        )
    yield

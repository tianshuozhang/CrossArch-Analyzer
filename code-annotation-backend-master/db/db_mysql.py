import sqlite3
import os
import re
import threading


# 数据库文件位置：项目根目录下 db/classify_c.db
_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "classify_c.db")

# SQLite 连接锁：sqlite3 默认 check_same_thread=True，而后端有线程任务，
# 这里用一个全局连接 + 锁保证跨线程安全
_conn = None
_lock = threading.RLock()


def _get_conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(_DB_FILE, check_same_thread=False)
        _conn.row_factory = sqlite3.Row  # 返回字典式行（兼容原 DictCursor 用法）
        _conn.execute("PRAGMA foreign_keys = ON")
    return _conn


class _DictCursor:
    """包装 sqlite3 cursor，fetchone/fetchall 返回 dict（兼容原 DictCursor 用法）"""

    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql, params=()):
        return self._cursor.execute(sql, params)

    def fetchall(self):
        return [dict(row) for row in self._cursor.fetchall()]

    def fetchone(self):
        row = self._cursor.fetchone()
        return dict(row) if row is not None else None

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def close(self):
        self._cursor.close()


def _mysql_to_sqlite(sql: str) -> str:
    """把 MySQL 风格 SQL 转成 SQLite 兼容形式"""
    # %s -> ? 占位符
    sql = sql.replace("%s", "?")
    # 反引号 -> 双引号（或直接去掉）
    sql = sql.replace("`", "")
    # ENGINE=... / CHARSET=... / COMMENT '...' / TINYINT(1) / UNIQUE KEY xxx (...)
    sql = re.sub(r"ENGINE=\w+\s+DEFAULT\s+CHARSET=\w+;?", ";", sql)
    # "id BIGINT PRIMARY KEY AUTO_INCREMENT NOT NULL UNIQUE" -> "id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL UNIQUE"（仅首列）
    sql = re.sub(
        r"`?(\w+)`?\s+BIGINT\s+PRIMARY\s+KEY\s+AUTO_INCREMENT",
        r"\1 INTEGER PRIMARY KEY AUTOINCREMENT",
        sql,
        count=1,
    )
    sql = re.sub(r"COMMENT\s+'[^']*'", "", sql)
    sql = sql.replace("TINYINT(1)", "TINYINT")
    # "UNIQUE KEY name (a, b)" -> "UNIQUE(a, b)"
    sql = re.sub(r"UNIQUE\s+KEY\s+\w+\s*\(([^)]*)\)", r"UNIQUE(\1)", sql)
    return sql


class DBc:
    def __init__(
        self,
        host="localhost",
        user="root",
        password="123456",
        database="classify_c",
        port=3306,
        charset="utf8mb4",
        init_table_sql="CREATE TABLE IF NOT EXISTS feeds (_id INTEGER PRIMARY KEY AUTOINCREMENT, url VARCHAR(255), title VARCHAR(255));",
        table_name="feeds",
    ):
        """
        初始化 SQLite 连接（替代原 MySQL 版本，参数保留以兼容现有调用）
        """
        self.con = _get_conn()
        self.cursor = _DictCursor(self.con.cursor())
        self.table_name = table_name
        if init_table_sql:
            with _lock:
                self.cursor.execute(_mysql_to_sqlite(init_table_sql))
                self.con.commit()

    def execute(self, sql, params=(), _fetch: str | None = None):
        """执行SQL语句。

        _fetch 为 None 时保持原行为（execute + commit，锁内）。
        但 sqlite3 共享 cursor 上，execute 后未 fetch 就让出锁，
        其它线程再 execute 会触发 "Recursive use of cursors not allowed"。
        读路径必须用 _fetch="one"/"all"，在同一次持锁内完成取数。

        另：insert 后拿自增 id 必须用 `self.lastrowid`（锁内捕获的副本），
        绝不能在锁外用 self.cursor.lastrowid —— 并发 insert 时后者已指向
        另一线程的插入（实测导致两个项目拿到同一个 project_id）。
        """
        sql = _mysql_to_sqlite(sql)
        try:
            with _lock:
                self.cursor.execute(sql, params)
                # 锁内捕获 lastrowid，避免并发 insert 覆盖
                self._lastrowid = self.cursor.lastrowid
                if _fetch == "one":
                    row = self.cursor.fetchone()
                    self.con.commit()
                    return dict(row) if row is not None else None
                if _fetch == "all":
                    rows = self.cursor.fetchall()
                    self.con.commit()
                    return [dict(r) for r in rows]
                self.con.commit()
        except sqlite3.Error as e:
            self.con.rollback()
            print(f"SQL执行错误: {e}, SQL: {sql}, Params: {params}")
            raise

    @property
    def lastrowid(self):
        """最近一次 execute（本线程）插入行的 rowid（锁内捕获的副本）。"""
        return getattr(self, "_lastrowid", None)

    def execute_one(self, sql, params=()):
        """execute 并 fetchone（单次持锁，线程安全的单行查询）"""
        return self.execute(sql, params, _fetch="one")

    def execute_all(self, sql, params=()):
        """execute 并 fetchall（单次持锁，线程安全的多行查询）"""
        return self.execute(sql, params, _fetch="all")

    def fetchall(self):
        """fetchall 并转成 dict 列表（兼容原 DictCursor）
        锁内取数：execute 与 fetch 之间若释放锁，共享 cursor 的结果集
        会被其它线程的下一次 execute 重置（读丢/读串），必须原子化。"""
        with _lock:
            return [dict(row) for row in self.cursor.fetchall()]

    def fetchone(self):
        """fetchone 并转成 dict（兼容原 DictCursor）
        同 fetchall：锁内取数，避免共享 cursor 状态被并发 execute 清掉。"""
        with _lock:
            row = self.cursor.fetchone()
            return dict(row) if row is not None else None

    def close(self):
        """关闭数据库连接（共享连接，实际不关闭）"""
        pass

    def insert(self, url, title):
        """插入数据"""
        self.execute(
            f"INSERT INTO {self.table_name} (url, title) VALUES (%s, %s)", (url, title)
        )
        return self.cursor.lastrowid

    def delete(self, id):
        """删除数据"""
        self.execute(f"DELETE FROM {self.table_name} WHERE _id = %s", (id,))

    def selectall(self, where="1=1"):
        """查询所有数据"""
        sql = f"SELECT * FROM {self.table_name} WHERE {where}"
        self.cursor.execute(_mysql_to_sqlite(sql))
        return [dict(row) for row in self.cursor.fetchall()]

    def selectone(self, where="1=1"):
        """查询单条数据"""
        sql = f"SELECT * FROM {self.table_name} WHERE {where}"
        self.cursor.execute(_mysql_to_sqlite(sql))
        row = self.cursor.fetchone()
        return dict(row) if row else None

    def clear(self):
        """清空表"""
        self.execute(f"DROP TABLE {self.table_name}")

    def __enter__(self):
        """支持with语句的上下文管理器"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文时自动关闭连接"""
        self.close()

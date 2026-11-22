#!/usr/bin/env python3
"""SQLite 连接工具。

`with connect(...) as conn` 在退出时真正关闭文件句柄。Windows 下模块卸载、
数据库迁移和备份都依赖这一点：只提交事务但不关闭句柄会阻止目录删除。
"""

import sqlite3


class ClosingConnection(sqlite3.Connection):
    """提交/回滚后立即释放文件句柄的连接。"""

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def connect(path, timeout=5, **kwargs):
    return sqlite3.connect(
        str(path), timeout=timeout, factory=ClosingConnection, **kwargs
    )

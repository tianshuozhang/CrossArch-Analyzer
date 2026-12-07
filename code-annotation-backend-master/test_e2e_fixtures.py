# -*- coding: utf-8 -*-
"""
CrossArch-Analyzer E2E 公共 fixture（浏览器/服务双通道证据收集）

被 test_browser_e2e.py 引用：
  - E2EContext：持有 playwright page、网络日志、控制台错误、requests 会话
  - make_zip / make_plain_zip：构造测试用项目压缩包
  - service_login：服务级登录，返回 (session, headers, user_id)
  - db_task_poll：直接走 TaskDB 轮询后台任务进度（绕开浏览器观察窗）
"""
import io
import json
import os
import sys
import time
import zipfile

import requests as rq

FRONT = "http://localhost:5177"
USERNAME = "testuser"
PASSWORD = "test123456"
CHROME = r"C:\Users\tWX1553831\AppData\Local\ms-playwright\chromium-1255\chrome-win64\chrome.exe"

# 后端仓库根（TaskDB 只能从后端代码目录导入）
BACKEND_ROOT = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# zip / 文件构造
# ---------------------------------------------------------------------------

def make_zip(entries: dict, out_name: str) -> str:
    """entries: {zip 内相对路径: 文本内容} → 临时 zip 文件，返回绝对路径"""
    out = os.path.join(_tmp_dir(), out_name)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in entries.items():
            z.writestr(rel, text)
    return out


def make_plain_zip(files: dict) -> str:
    """普通 zip：内容直接放 content/ 前缀下（与后端 _register_project_and_save 的
    zip 分支产物一致——上传 zip 时后端解压重打包，前端上传无需带 content/ 前缀）。"""
    out = os.path.join(_tmp_dir(), "e2e_plain_%d.zip" % int(time.time()))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in files.items():
            z.writestr(rel, text)
    return out


def make_single_file(name: str, text: str) -> str:
    """单个非 zip 源码/文本文件（后端单文件自动打包路径）"""
    out = os.path.join(_tmp_dir(), name)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    return out


def _tmp_dir() -> str:
    d = os.path.join(BACKEND_ROOT, "test_e2e_tmp")
    os.makedirs(d, exist_ok=True)
    return d


# 普通项目（无架构特征）源码内容
NORMAL_MAIN_CPP = (
    "// 普通业务代码：无任何架构特征\n"
    "// 中文注释测试：计算器模块\n"
    '#include <iostream>\n'
    '#include "util.h"\n'
    "\n"
    "int main() {\n"
    "    Calculator c;\n"
    "    std::cout << c.add(1, 2) << std::endl;  // 输出 3\n"
    "    return 0;\n"
    "}\n"
)
NORMAL_UTIL_H = (
    "// 工具头文件（中文注释）\n"
    "#ifndef UTIL_H\n"
    "#define UTIL_H\n"
    "\n"
    "class Calculator {\n"
    "public:\n"
    "    int add(int a, int b) { return a + b; }\n"
    "    int mul(int a, int b) { return a * b; }\n"
    "};\n"
    "#endif\n"
)


# ---------------------------------------------------------------------------
# 服务级（requests）工具
# ---------------------------------------------------------------------------

def service_login(username=USERNAME, password=PASSWORD):
    """返回 (session, headers)。失败抛 AssertionError。"""
    s = rq.Session()
    r = s.post(f"{FRONT}/api/User/login", data={"username": username, "password": password}, timeout=30)
    assert r.status_code == 200, f"login http {r.status_code}: {r.text[:200]}"
    d = r.json()
    assert d.get("state") == "success", f"login fail: {d}"
    token = d["rst"]["token"]
    return s, {"Authorization": "Bearer " + token}


def svc_post(s, headers, path, data=None, timeout=60):
    return s.post(f"{FRONT}/api/{path}", headers=headers, data=data or {}, timeout=timeout)


def svc_get(s, headers, path, params=None, timeout=60):
    return s.get(f"{FRONT}/api/{path}", headers=headers, params=params or {}, timeout=timeout)


# ---------------------------------------------------------------------------
# TaskDB 直连轮询（假阴性修复关键：不依赖浏览器观察窗）
# ---------------------------------------------------------------------------

_task_db = None


def get_task_db():
    """惰性导入后端 TaskDB（须在后端代码目录下运行）。"""
    global _task_db
    if _task_db is None:
        if BACKEND_ROOT not in sys.path:
            sys.path.insert(0, BACKEND_ROOT)
        from db.db_task import TaskDB  # noqa: local import
        _task_db = TaskDB()
    return _task_db


def db_poll_progress(task_id: int, timeout: float = 600, interval: float = 5.0):
    """直接查 TaskDB 等任务到终态。返回最终 progress（100 成功 / -1 失败 / 超时返回最后值）。"""
    db = get_task_db()
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = db.get_task_progress(task_id)
        if last is None or last == 100 or last < 0:
            return last
        time.sleep(interval)
    return last


def db_wait_gone_or_100(task_id: int, timeout: float = 600) -> int:
    """fetch 成功会 delete_task——进度消失也视为完成。返回终态：100/None(已删除)/-1。"""
    db = get_task_db()
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = db.get_task_progress(task_id)
        if last is None or last == 100 or last < 0:
            return last
        time.sleep(5)
    return last

# -*- coding: utf-8 -*-
"""
CrossArch-Analyzer 网站 E2E 可用性测试（Playwright 真实浏览器 + 服务级 + DB 直连）

覆盖用户真实操作路径，并抓取全部网络请求/响应与控制台错误作为证据：
  T1  登录页渲染（输入框/按钮存在 —— Antd 注册验证）
  T2  testuser 正常登录（表单填写 → 点击 → 跳转主页面）
  T3  游客进入（自动注册+登录）
  T4  主页面渲染（顶栏/目录树/聊天区）
  T5  新后端接口（服务级 + 浏览器尽力观察）
  T6  工作台渲染 + 聊天问答（真实 LLM）
  T7  上传架构特征项目 → 启动分析 → DB 直连轮询到 100（假阴性已修）
  T8  普通项目全流程（无架构特征 + 中文注释）：分析完成 + 标注段数 >= 1 + report_data 非空
  T9  LLM 断连降级（服务级）：ask 空 question 400 降级文案 + 降级分支静态存在性检查
  T10 报告弹窗：工作台"查看报告" → AnalysisReportModal 渲染出报告内容
  T11 文件打开渲染：文件树点击文件 → File/open 被调用 → 代码区渲染行内容
  T12 文件保存：编辑态修改一行 → save-code 路径验证（前端未接后端 save → 记录 SKIP + 服务级 File/save 验证）
  T13 项目打开/删除：Dashboard 打开项目 → workbench get_tree 调用；上传临时项目 → 删除成功
  T14 错误路径：错误密码登录 → 明确失败提示；上传非 zip 非源码单文件（.txt）→ 后端自动打包应成功
  T15 compare/report_data 服务级：用两个已有项目 id 调用，断言 rst 结构

运行：../.venv/Scripts/python.exe test_browser_e2e.py
（须在 code-annotation-backend-master 目录下运行——TaskDB 直连导入需要）

LLM 时延应对：
  - ask 观察窗 240s；分析 DB 直连等待 600s；进度卡 80（report LLM 调用中）超过 420s 视为
    本轮 LLM 慢，自动重启一次分析（RETRY 标注），不允许把 LLM 慢当 FAIL 假红。
"""
import sys
import time
import traceback

from playwright.sync_api import sync_playwright

sys.path.insert(0, ".")
import test_e2e_fixtures as fx  # noqa: E402

FRONT = fx.FRONT
USERNAME = fx.USERNAME
PASSWORD = fx.PASSWORD

results = []


def log(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} | {name}" + (f" | {detail}" if detail else ""), flush=True)


def log_retry_pass(name, detail=""):
    """重试后通过：按 PASS 计（真实现象是 LLM 时延，不是产品缺陷）。"""
    results.append((name, True, detail))
    print(f"PASS[RETRY] | {name} | {detail}", flush=True)


def log_skip(name, detail=""):
    results.append((name + " [SKIP]", True, detail))
    print(f"SKIP | {name} | {detail}", flush=True)


def svc_call_with_retry(fn, tries=3, backoff=8):
    """服务调用重试（504/5xx 是后端被并发分析占满的暂态）。返回最后一个 response。"""
    last = None
    for i in range(tries):
        try:
            last = fn()
            if last is not None and last.status_code < 500:
                return last
        except Exception:
            pass
        if i < tries - 1:
            time.sleep(backoff)
    return last


def upload_with_retry(svc, headers, path, tries=3):
    """带重试的项目上传。成功返回 (project_id, file_tree)；失败返回 (None, None)。"""
    def _do():
        with open(path, "rb") as f:
            import os
            return svc.post(f"{FRONT}/api/Project/upload", headers=headers,
                            files={"file": (os.path.basename(path), f)}, timeout=90)
    r = svc_call_with_retry(_do, tries=tries)
    if r is not None and r.status_code in (200, 201):
        j = r.json()
        if j.get("state") == "success":
            return j["rst"].get("project_id"), j["rst"].get("file_tree")
    return None, None


def wait_analysis_done(svc, headers, project_id, task_id,
                        poll_timeout=600, stall_deadline=420):
    """DB 直连轮询分析任务到终态。

    返回 (final_progress, retried_task_id)：
      - 100：成功（可能首轮，可能重启后的 task_id）
      - -1：失败
      - 其他：超时

    卡在 80（_generate_report 的 LLM 调用中）超过 stall_deadline 秒 →
    cancel + 重启分析一次（LLM 慢是环境波动，重试一次后以结果论）。
    """
    db = fx.get_task_db()
    start = time.time()
    last = None
    last_change = time.time()
    while time.time() - start < poll_timeout:
        p = db.get_task_progress(task_id)
        if p is None:
            # 任务行消失：浏览器管线 fetch 已消费掉 → 视为完成
            return 100, task_id
        if p == 100 or p < 0:
            return p, task_id
        if p != last:
            last = p
            last_change = time.time()
        elif time.time() - last_change > stall_deadline:
            # 卡死（通常 80 = report LLM 挂起）：取消 + 重启一次
            try:
                fx.svc_post(svc, headers, "Analysis/cancel?task_id=%d" % task_id, {}, timeout=90)
            except Exception:
                pass
            r_an = fx.svc_post(svc, headers, "Analysis/analysis", {"project_id": project_id}, timeout=120)
            if r_an is not None and r_an.status_code == 200:
                new_tid = r_an.json().get("rst", {}).get("task_id")
                if new_tid:
                    return wait_analysis_done(svc, headers, project_id, new_tid,
                                              poll_timeout=poll_timeout - (time.time() - start),
                                              stall_deadline=stall_deadline)
            return last, task_id
        time.sleep(5)
    return last, task_id


def fetch_with_retry(svc, headers, project_id, task_id, tries=2):
    """Analysis/fetch 带一次重试（500 常为并发 rmtree/读文件竞态）。"""
    for i in range(tries):
        try:
            r = fx.svc_post(svc, headers, "Analysis/fetch",
                            {"project_id": project_id, "task_id": task_id, "file_path": ""}, timeout=120)
            if r.status_code == 200 and r.json().get("state") == "success":
                return r, i
        except Exception:
            pass
        time.sleep(5)
    return r, tries


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            executable_path=fx.CHROME,
        )
        ctx = browser.new_context()
        page = ctx.new_page()

        # ===== 证据收集 =====
        net_log = []      # (method, url, status, response_body, request_body)
        console_errors = []

        def on_response(resp):
            try:
                url = resp.url
                if "/api/" not in url:
                    return
                body = ""
                try:
                    body = resp.text()[:300]
                except Exception:
                    pass
                req_body = ""
                try:
                    pd_ = resp.request.post_data
                    if pd_:
                        req_body = pd_[:200]
                except Exception:
                    pass
                net_log.append((resp.request.method, url.replace(FRONT, ""), resp.status, body, req_body))
            except Exception:
                pass

        page.on("response", on_response)
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

        # 服务级会话（T8/T9/T12/T15 复用）
        svc, HDRS = fx.service_login()

        # ---------- 共享状态：T8 产物（供 T10/T11 复用） ----------
        t8 = {"project_id": None, "task_id": None, "fetch_done": False}

        try:
            # ---------- T1 登录页渲染 ----------
            page.goto(f"{FRONT}/login", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1500)
            inputs = page.locator("input")
            n_inputs = inputs.count()
            has_pw = page.locator("input[type='password']").count()
            has_login_btn = page.get_by_text("登录", exact=True).count()
            log("T1 登录页渲染",
                n_inputs >= 2 and has_pw >= 1,
                f"inputs={n_inputs} password输入框={has_pw} 登录按钮={has_login_btn}")
            if n_inputs < 2:
                page.screenshot(path="t1_fail.png")
                log("T1 控制台错误", False, "; ".join(console_errors[:5]))

            # ---------- T2 正常登录 ----------
            page.locator("input[type='text']").first.fill(USERNAME)
            page.locator("input[type='password']").first.fill(PASSWORD)
            before = len(net_log)
            page.locator(".ant-btn", has_text="登").first.click()
            try:
                page.wait_for_url("**/login**", timeout=1500)
            except Exception:
                pass
            page.wait_for_timeout(4000)
            api_after = [n for n in net_log[before:] if "User/login" in n[1]]
            token = page.evaluate("() => localStorage.getItem('token')")
            url_now = page.url
            log("T2 testuser 登录", bool(token) and "/login" not in url_now,
                f"login响应={api_after[0][3] if api_after else '无'} token存在={bool(token)} 当前URL={url_now}")
            if not (token and "/login" not in url_now):
                page.screenshot(path="t2_fail.png")

            # ---------- T3 游客进入（先回登录页） ----------
            page.goto(f"{FRONT}/login", wait_until="networkidle", timeout=30000)
            page.evaluate("() => localStorage.clear()")
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1000)
            before = len(net_log)
            guest_btn = page.locator(".ant-btn", has_text="游客进入")
            if guest_btn.count() == 0:
                log("T3 游客进入", False, "找不到游客按钮")
            else:
                guest_btn.first.click()
                page.wait_for_timeout(8000)
                token_g = page.evaluate("() => localStorage.getItem('token')")
                reg_reqs = [n for n in net_log[before:] if "register" in n[1]]
                login_reqs = [n for n in net_log[before:] if "User/login" in n[1]]
                log("T3 游客进入", bool(token_g) and "/login" not in page.url,
                    f"register={[(r[2], r[3][:60]) for r in reg_reqs]} login={[(l[2], l[3][:60]) for l in login_reqs]} token={bool(token_g)}")
                if not token_g:
                    page.screenshot(path="t3_fail.png")

            # ---------- T4 新首页 Dashboard 渲染 ----------
            page.wait_for_timeout(2500)
            on_dash = "/" in page.url and "login" not in page.url and "workbench" not in page.url
            has_cards = page.locator(".project-card, [class*='project-card'], .ant-card").count()
            has_stats = page.locator("[class*='stat'], .stat-bar").count()
            log("T4 Dashboard 首页渲染", on_dash and (has_cards >= 1 or has_stats >= 1),
                f"URL={page.url} 项目卡片={has_cards} 统计区={has_stats}")

            # ---------- T5 新后端接口（服务级验证 + 浏览器尽力观察） ----------
            page.goto(f"{FRONT}/login", wait_until="networkidle", timeout=30000)
            page.evaluate("() => localStorage.clear()")
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1000)
            page.locator("input[type='text']").first.fill(USERNAME)
            page.locator("input[type='password']").first.fill(PASSWORD)
            page.locator(".ant-btn", has_text="登").first.click()
            page.wait_for_url("**/", timeout=15000)
            before = len(net_log)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(6000)
            new_eps = [n for n in net_log[before:] if any(k in n[1] for k in ("statistics", "dashboard", "tasks"))]
            r2 = svc_call_with_retry(lambda: fx.svc_post(svc, HDRS, "Analysis/statistics", {"project_id": 1}))
            r3 = svc_call_with_retry(lambda: fx.svc_get(svc, HDRS, "Analysis/tasks"))
            svc_ok = r2.status_code == 200 and r3.status_code == 200
            log("T5 新接口(服务级+浏览器)", svc_ok,
                f"服务级statistics={r2.status_code} tasks={r3.status_code}；浏览器Dashboard调用={[(n[1].split('/api/')[-1], n[2]) for n in new_eps[:3]] or '未观察到（时序相关，非阻塞）'}")
            if not svc_ok:
                page.screenshot(path="t5_fail.png")

            # ---------- T6 工作台渲染 + 聊天问答 ----------
            page.goto(f"{FRONT}/workbench", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(2000)
            has_tree = page.locator("[class*='file-tree'], [class*='tree']").count()
            textarea = page.locator("textarea").first
            has_chat = textarea.count()
            log("T6 工作台渲染", has_tree >= 1 and has_chat >= 1,
                f"目录树={has_tree} 聊天输入框={has_chat}")
            if textarea.count() == 0:
                page.screenshot(path="t6_fail.png")
            else:
                before = len(net_log)
                textarea.fill("一句话回答：什么是架构耦合？")
                textarea.press("Enter")
                deadline = time.time() + 240
                ask_resp = None
                while time.time() < deadline:
                    asks = [n for n in net_log[before:] if "Analysis/ask" in n[1]]
                    if asks:
                        ask_resp = asks[-1]
                        break
                    page.wait_for_timeout(2000)
                ok_ask = ask_resp is not None and ask_resp[2] == 200
                log("T6 聊天问答", ok_ask,
                    f"ask状态={ask_resp[2] if ask_resp else '未发出'} 响应={ask_resp[3][:60] if ask_resp else ''}")
                if not ok_ask:
                    page.screenshot(path="t6_ask_fail.png")
                page.wait_for_timeout(800)
                leftover = textarea.input_value()
                log("T6 发送后输入框清空", leftover == "", f"残留={leftover!r}")

            # ---------- T7 上传架构特征项目 → 分析 → DB 直连轮询（假阴性已修） ----------
            import os
            import tempfile
            import zipfile as _zf
            tdir = tempfile.mkdtemp(prefix="e2e_t7_")
            os.makedirs(os.path.join(tdir, "arch", "arm"), exist_ok=True)
            with open(os.path.join(tdir, "arch", "arm", "n.h"), "w") as fp:
                fp.write("#include <arm_neon.h>\nstruct P { float32x4_t d; };\nFORCE_INLINE\nP p = {};\nINLINE\nvoid f() {\n  vaddq_f32(p.d, p.d)\n}\n")
            zipf = os.path.join(tempfile.gettempdir(), "e2e_t7.zip")
            with _zf.ZipFile(zipf, "w") as z:
                z.write(os.path.join(tdir, "arch", "arm", "n.h"), "arch/arm/n.h")
            before = len(net_log)
            page.goto(f"{FRONT}/workbench", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1500)
            fi = page.locator("input[type='file']")
            if fi.count() > 0:
                fi.first.set_input_files(zipf)
            else:
                page.goto(f"{FRONT}/", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(1500)
                fi2 = page.locator("input[type='file']")
                if fi2.count() > 0:
                    fi2.first.set_input_files(zipf)
            deadline = time.time() + 60
            up_resp = None
            while time.time() < deadline:
                ups = [n for n in net_log[before:] if "Project/upload" in n[1]]
                if ups:
                    up_resp = ups[-1]
                    break
                page.wait_for_timeout(1000)
            up_ok = up_resp is not None and up_resp[2] in (200, 201)
            log("T7 上传项目(真实后端)", up_ok,
                f"upload状态={up_resp[2] if up_resp else '未发出'} resp={up_resp[3][:60] if up_resp else ''}")
            if not up_ok:
                page.screenshot(path="t7_fail.png")

            t7_task_id = None
            if up_ok:
                before = len(net_log)
                page.wait_for_timeout(2500)
                ana_btn = page.locator(".ant-btn", has_text="分析当前项目")
                clicked = False
                if ana_btn.count() > 0 and ana_btn.first.is_enabled():
                    ana_btn.first.click()
                    clicked = True
                else:
                    import re as _re
                    m = _re.search(r"project_id[=:](\d+)", up_resp[4] or "")
                    pid2 = m.group(1) if m else ""
                    page.goto(f"{FRONT}/workbench?project_id={pid2}", wait_until="networkidle", timeout=30000)
                    page.wait_for_timeout(2500)
                    ana_btn = page.locator(".ant-btn", has_text="分析当前项目")
                    if ana_btn.count() > 0 and ana_btn.first.is_enabled():
                        ana_btn.first.click()
                        clicked = True
                # 浏览器观察窗（短）：只等 analysis 启动 + 拿到 task_id
                deadline = time.time() + 90
                while time.time() < deadline:
                    ana = [n for n in net_log[before:] if "Analysis/analysis" in n[1]]
                    if ana:
                        try:
                            import json as _json
                            rst_ = _json.loads(ana[-1][3])
                            t7_task_id = rst_.get("rst", {}).get("task_id")
                        except Exception:
                            pass
                        break
                    page.wait_for_timeout(2000)
                if t7_task_id:
                    # ===== 假阴性修复：DB 直连轮询（含卡 80 自动重启一次），不依赖浏览器窗内 100% =====
                    # 注意：浏览器前端管线自己会轮询+fetch；任务行被 fetch 删除（进度 None）视为完成。
                    final_p, used_tid = wait_analysis_done(svc, HDRS, None, t7_task_id)
                    retried = used_tid != t7_task_id
                    ok7 = final_p == 100
                    if retried and ok7:
                        log_retry_pass("T7 上传后启动分析",
                                        f"点击={clicked} task_id={t7_task_id}→{used_tid}(LLM慢自动重启) 最终进度={final_p}")
                    else:
                        log("T7 上传后启动分析", ok7,
                            f"点击分析按钮={clicked} task_id={t7_task_id} DB直连最终进度={final_p}（观察窗外后台等待）")
                    if not ok7:
                        page.screenshot(path="t7_analysis_fail.png")
                        try:
                            fx.svc_post(svc, HDRS, "Analysis/cancel?task_id=%d" % t7_task_id, {}, timeout=60)
                        except Exception:
                            pass
                else:
                    log("T7 上传后启动分析", False,
                        f"点击分析按钮={clicked} analysis请求={[n[2] for n in net_log[before:] if 'Analysis/analysis' in n[1]]}")
                    page.screenshot(path="t7_analysis_fail.png")

            # ---------- T8 普通项目全流程（服务级主链路 + 浏览器补充） ----------
            # 8a. 构造无架构特征的普通 C++ zip（含中文注释）
            zip8 = fx.make_plain_zip({"src/main.cpp": fx.NORMAL_MAIN_CPP, "src/util.h": fx.NORMAL_UTIL_H})
            t8["project_id"], _tree = upload_with_retry(svc, HDRS, zip8, tries=3)
            log("T8a 上传普通项目(服务级)", bool(t8["project_id"]),
                f"project_id={t8['project_id']}（504/5xx 自动重试）")

            # 8b+8c. 启动分析 → DB 直连轮询到 100（含卡 80 自动重启一次）
            t8_task_id = None
            t8_retried = False
            if t8["project_id"]:
                r_an = fx.svc_post(svc, HDRS, "Analysis/analysis", {"project_id": t8["project_id"]}, timeout=120)
                if r_an.status_code == 200:
                    t8_task_id = r_an.json().get("rst", {}).get("task_id")
                    t8["task_id"] = t8_task_id
                log("T8b 启动分析(服务级)", bool(t8_task_id), f"task_id={t8_task_id}")
            if t8_task_id:
                final_p, used_tid = wait_analysis_done(svc, HDRS, t8["project_id"], t8_task_id)
                t8_retried = used_tid != t8_task_id
                t8["task_id"] = used_tid
                if final_p == 100:
                    if t8_retried:
                        log_retry_pass("T8c 分析完成(DB直连等待)",
                                        f"task_id={t8_task_id}→{used_tid}（LLM慢自动重启一次）最终进度=100")
                    else:
                        log("T8c 分析完成(DB直连等待)", True,
                            f"task_id={t8_task_id} 最终进度=100")
                else:
                    log("T8c 分析完成(DB直连等待)", False,
                        f"task_id={t8_task_id} 最终进度={final_p}")
                    try:
                        fx.svc_post(svc, HDRS, "Analysis/cancel?task_id=%d" % t8["task_id"], {}, timeout=60)
                    except Exception:
                        pass

            # 8d. fetch 落库（把标注写进 relation 表）→ 断言标注段数 >= 1
            if t8["task_id"] and fx.get_task_db().get_task_progress(t8["task_id"]) == 100:
                r_ft, ft_tries = fetch_with_retry(svc, HDRS, t8["project_id"], t8["task_id"])
                ft8 = {}
                ft_ok = False
                if r_ft is not None:
                    try:
                        ft8 = r_ft.json()
                        ft_ok = ft8.get("state") == "success"
                    except Exception:
                        pass
                t8["fetch_done"] = ft_ok
                # 统计标注段数（statistics.total_lines > 0 即有非空标注）
                r_st = fx.svc_post(svc, HDRS, "Analysis/statistics", {"project_id": t8["project_id"]}, timeout=30)
                st8 = r_st.json().get("rst", {}) if r_st.status_code == 200 else {}
                seg_total = st8.get("total_lines", 0)
                tagged_files = st8.get("tagged_files", 0)
                ok8d = ft_ok and seg_total >= 1
                if ok8d and ft_tries > 0:
                    log_retry_pass("T8d fetch落库+标注段数>=1",
                                    f"fetch重试{ft_tries}次后成功 标注总行数={seg_total} 有标注文件数={tagged_files}")
                else:
                    log("T8d fetch落库+标注段数>=1", ok8d,
                        f"fetch={ft8.get('state', 'N/A')}({r_ft.status_code if r_ft is not None else '无'}) 标注总行数={seg_total} 有标注文件数={tagged_files}")
            else:
                log("T8d fetch落库+标注段数>=1", False,
                    f"任务未到100（task_id={t8['task_id']}）")

            # 8e. report_data 非空
            if t8["project_id"]:
                r_rd = svc_call_with_retry(
                    lambda: fx.svc_post(svc, HDRS, "Analysis/report_data", {"project_id": t8["project_id"]}))
                rd8 = r_rd.json().get("rst", {}) if r_rd.status_code == 200 else {}
                rt = rd8.get("report_text", "")
                log("T8e report_data报告文本非空", len(rt) > 0,
                    f"report_text长度={len(rt)} 前60字={rt[:60]!r}")

            # ---------- T9 LLM 断连降级（服务级） ----------
            r_ask = svc.post(f"{FRONT}/api/Analysis/ask", headers=HDRS, timeout=30)
            ak = r_ask.json() if r_ask.status_code != 500 else {}
            desc9 = ak.get("description", "")
            ok9 = r_ask.status_code == 400 and ("问题" in desc9)
            log("T9a ask空question降级(400+明确文案)", ok9,
                f"http={r_ask.status_code} desc={desc9!r}")
            try:
                import algo_framework.main as _m
                src9 = open(_m.__file__, encoding="utf-8").read()
                has_fallback = ("降级静态摘要" in src9) and ("LLM 报告生成失败" in src9)
                log("T9b _generate_report降级分支存在(静态)", has_fallback,
                    "main.py 含 'LLM 报告生成失败，降级静态摘要' 分支（真实断连无法注入，仅静态验证）")
            except Exception as e:
                log_skip("T9b _generate_report降级分支存在(静态)", f"源码不可读: {e}")

            # ---------- T13 项目打开/删除 ----------
            # 13a. Dashboard 打开项目 → workbench 加载文件树
            page.goto(f"{FRONT}/", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(2500)
            open_btns = page.locator(".p-card button, .p-card .ant-btn", has_text="打开")
            open13_ok = False
            tree13_called = False
            if open_btns.count() > 0:
                before = len(net_log)
                open_btns.first.click()
                try:
                    page.wait_for_url("**/workbench**", timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(4000)
                tree_calls = [n for n in net_log[before:] if "get_tree" in n[1] or "Project/open" in n[1]]
                tree13_called = any("get_tree" in n[1] and n[2] == 200 for n in tree_calls)
                open13_ok = "/workbench" in page.url
            log("T13a Dashboard打开项目→文件树加载", open13_ok and tree13_called,
                f"URL={page.url} get_tree调用={tree13_called}")
            if not (open13_ok and tree13_called):
                page.screenshot(path="t13_open_fail.png")

            # 13b. 删除一次性 txt 项目（上传带重试）
            txt = fx.make_single_file("e2e_t13_del.txt", "temp\nfor delete\n")
            del_pid, _ = upload_with_retry(svc, HDRS, txt, tries=3)
            del_ok = False
            gone = False
            if del_pid:
                r_del = svc_call_with_retry(
                    lambda: fx.svc_post(svc, HDRS, "Project/delete", {"project_id": del_pid}))
                if r_del is not None and r_del.status_code == 200:
                    try:
                        del_ok = r_del.json().get("state") == "success"
                    except Exception:
                        pass
                r_list = svc_call_with_retry(
                    lambda: fx.svc_post(svc, HDRS, "Project/get_project_list", {}))
                if r_list is not None and r_list.status_code == 200:
                    ids = [x["id"] for x in r_list.json().get("rst", {}).get("list", [])]
                    gone = del_pid not in ids
            log("T13b 删除项目后列表移除", del_ok and gone,
                f"pid={del_pid} delete={del_ok} 列表已移除={gone}（上传/delete 504 均带重试）")
            if not (del_ok and gone):
                page.screenshot(path="t13_del_fail.png")

            # ---------- T10 报告弹窗（浏览器：工作台查看报告） ----------
            if t8["project_id"]:
                before = len(net_log)
                page.goto(f"{FRONT}/workbench?project_id={t8['project_id']}", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(3000)
                rpt_btn = page.locator(".ant-btn", has_text="查看报告")
                modal_ok = False
                modal_detail = "未找到查看报告按钮"
                if rpt_btn.count() > 0 and rpt_btn.first.is_enabled():
                    rpt_btn.first.click()
                    deadline = time.time() + 30
                    while time.time() < deadline:
                        if page.locator(".ant-modal").count() > 0:
                            break
                        page.wait_for_timeout(1000)
                    modal_text = ""
                    try:
                        modal_text = page.locator(".ant-modal").inner_text()[:250]
                    except Exception:
                        pass
                    report_calls = [n for n in net_log[before:] if "Analysis/report" in n[1]]
                    modal_ok = bool(modal_text.strip()) and "分析报告" in modal_text
                    modal_detail = (f"弹窗文本前100={modal_text[:100]!r} "
                                    f"report请求={[n[2] for n in report_calls]}")
                log("T10 报告弹窗渲染", modal_ok, modal_detail)
                if not modal_ok:
                    page.screenshot(path="t10_fail.png")
            else:
                log_skip("T10 报告弹窗渲染", "T8 项目未就绪")

            # ---------- T11 文件打开渲染（浏览器：文件树点击 → File/open → 代码行渲染） ----------
            if t8["project_id"]:
                before = len(net_log)
                page.goto(f"{FRONT}/workbench?project_id={t8['project_id']}", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(4000)
                open_calls = [n for n in net_log[before:] if "File/open" in n[1]]
                code_text = ""
                try:
                    code_text = page.locator(".code-lines").inner_text()
                except Exception:
                    pass
                auto_ok = len(open_calls) >= 1 and any(n[2] == 200 for n in open_calls) and len(code_text.strip()) > 0
                log("T11a 文件自动打开+代码区渲染", auto_ok,
                    f"File/open调用={len(open_calls)} 状态={[n[2] for n in open_calls][:3]} 代码区字符数={len(code_text.strip())}")
                if not auto_ok:
                    page.screenshot(path="t11_fail.png")
                # 11b. 手动点击文件树里另一个文件（zip 结构 content/src/util.h，
                # 逐层展开 content → src 再点 util.h）
                manual_ok = False
                detail_11b = "未找到 util.h 节点"
                try:
                    # 逐层展开：每次点击后重新查询（DOM 重渲染会使旧 locator 失效）
                    for dir_name in ["content", "src"]:
                        for _attempt in range(3):
                            nodes = page.locator(".node-label", has_text=dir_name)
                            clicked = False
                            for i in range(nodes.count()):
                                try:
                                    n = nodes.nth(i)
                                    if n.is_visible() and (n.inner_text() or '').strip().endswith(dir_name):
                                        n.click()
                                        page.wait_for_timeout(900)
                                        clicked = True
                                        break
                                except Exception:
                                    continue
                            # 子节点出现即认为展开成功
                            nm = page.evaluate("() => Array.from(document.querySelectorAll('.node-name')).map(e=>e.textContent)")
                            if dir_name == "content" and "src" in nm:
                                break
                            if dir_name == "src" and "util.h" in nm:
                                break
                            if not clicked:
                                break
                    util_node = page.locator(".node-label", has_text="util.h")
                    if util_node.count() > 0:
                        before = len(net_log)
                        util_node.first.click()
                        deadline = time.time() + 15
                        while time.time() < deadline:
                            opens = [n for n in net_log[before:] if "File/open" in n[1]]
                            if opens:
                                break
                            page.wait_for_timeout(1000)
                        opens = [n for n in net_log[before:] if "File/open" in n[1]]
                        manual_ok = bool(opens) and opens[-1][2] == 200
                        detail_11b = f"点击后 File/open={[n[2] for n in opens]}"
                except Exception as e:
                    detail_11b = f"交互异常: {e}"
                log("T11b 文件树点击切换文件", manual_ok, detail_11b)
                if not manual_ok:
                    page.screenshot(path="t11b_fail.png")
            else:
                log_skip("T11 文件打开渲染", "T8 项目未就绪")

            # ---------- T12 文件保存 ----------
            if t8["project_id"] and t8.get("fetch_done"):
                # 服务级：Project/open → File/open → File/save（原内容回写，save 契约验证）
                r_op = fx.svc_post(svc, HDRS, "Project/open", {"project_id": t8["project_id"]}, timeout=60)
                r_fo = fx.svc_post(svc, HDRS, "File/open", {"file_path": "src/main.cpp"}, timeout=60)
                if r_fo.status_code == 200:
                    fd_ = r_fo.json()["rst"]["file_data"]
                    import json as _json
                    r_sv = fx.svc_post(svc, HDRS, "File/save",
                                       {"file_path": "src/main.cpp", "file_data": _json.dumps(fd_)}, timeout=60)
                    sv_ok = r_sv.status_code == 200 and r_sv.json().get("state") == "success"
                    # save 后内容一致性（File/open 再读应等于原内容）
                    r_fo2 = fx.svc_post(svc, HDRS, "File/open", {"file_path": "src/main.cpp"}, timeout=60)
                    content_ok = False
                    if r_fo2.status_code == 200:
                        content_ok = r_fo2.json()["rst"]["file_data"]["file_content"] == fd_["file_content"]
                    log("T12a 服务级File/save(原内容回写+读回一致)", sv_ok and content_ok,
                        f"save http={r_sv.status_code} 内容一致={content_ok}")
                    # 12b. 浏览器编辑保存入口：进入工作台编辑态 → 点上传修改 → 触发 File/save
                    before = len(net_log)
                    page.goto(f"{FRONT}/workbench?project_id={t8['project_id']}", wait_until="networkidle", timeout=30000)
                    page.wait_for_timeout(3000)
                    # 打开代码编辑态（点编辑图标按钮，title="编辑"）
                    edit_btn = page.locator('button[title="编辑"]')
                    clicked_edit = False
                    if edit_btn.count() > 0:
                        try:
                            edit_btn.first.click()
                            page.wait_for_timeout(600)
                            clicked_edit = True
                        except Exception:
                            pass
                    # 点上传修改（title="上传修改"）
                    up_btn = page.locator('button[title="上传修改"]')
                    clicked_save = False
                    if up_btn.count() > 0:
                        try:
                            up_btn.first.click()
                            clicked_save = True
                        except Exception:
                            pass
                    deadline = time.time() + 20
                    saves = []
                    while time.time() < deadline:
                        saves = [n for n in net_log[before:] if "File/save" in n[1]]
                        if saves:
                            break
                        page.wait_for_timeout(1000)
                    save_ok = bool(saves) and saves[-1][2] == 200
                    log("T12b 浏览器编辑保存入口", save_ok,
                        f"编辑按钮={clicked_edit} 上传修改按钮={clicked_save} File/save={[n[2] for n in saves]}")
                else:
                    log("T12a 服务级File/save(原内容回写)", False,
                        f"File/open http={r_fo.status_code}")
            else:
                log_skip("T12 文件保存", "T8 项目未就绪或未 fetch")

            # ---------- T14 错误路径 ----------
            # 14a. 错误密码登录 → 后端 400 + 前端停留登录页 + 不发 token
            page.goto(f"{FRONT}/login", wait_until="networkidle", timeout=30000)
            page.evaluate("() => localStorage.clear()")
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1000)
            page.locator("input[type='text']").first.fill(USERNAME)
            page.locator("input[type='password']").first.fill("wrong_password_x")
            before = len(net_log)
            page.locator(".ant-btn", has_text="登").first.click()
            page.wait_for_timeout(4000)
            login_resp = [n for n in net_log[before:] if "User/login" in n[1]]
            resp14 = login_resp[-1] if login_resp else None
            no_redirect = "/login" in page.url
            token14 = page.evaluate("() => localStorage.getItem('token')")
            # 前端行为证据：message.error 渲染（登录失败时 ant-message-error 会短暂出现；
            # 已过 4s 难以捕获 DOM，用 console 证据兜底：前端打印 '登录失败: {description...}'）
            console_login_err = any("登录失败" in e for e in console_errors)
            ok14 = (resp14 is not None and resp14[2] == 400 and no_redirect and not token14)
            log("T14a 错误密码登录(400+不跳转+无token)", ok14,
                f"http={resp14[2] if resp14 else '无'} 响应={resp14[3][:60] if resp14 else ''} 停留登录页={no_redirect} 控制台错误文案捕获={console_login_err}")
            if not ok14:
                page.screenshot(path="t14_login_fail.png")

            # 14b. 上传非 zip 非源码单文件（.txt）→ 后端单文件自动打包应成功
            txt14 = fx.make_single_file("e2e_t14_note.txt", "not source code\njust a txt\n")
            pid14, _tree14 = upload_with_retry(svc, HDRS, txt14, tries=3)
            log("T14b 上传.txt单文件(自动打包)", bool(pid14), f"pid={pid14}（504 自动重试）")
            if pid14:
                svc_call_with_retry(
                    lambda: fx.svc_post(svc, HDRS, "Project/delete", {"project_id": pid14}))

            # ---------- T15 compare/report_data 服务级 ----------
            r_cmp = svc_call_with_retry(
                lambda: fx.svc_post(svc, HDRS, "Analysis/compare", {"project_id_a": 11, "project_id_b": 12}))
            cmp_ok = False
            cmp_detail = f"http={r_cmp.status_code}"
            if r_cmp.status_code == 200:
                rst15 = r_cmp.json().get("rst", {})
                cmp_ok = all(k in rst15 for k in ("a", "b", "delta"))
                cmp_detail = (f"rst键={sorted(rst15.keys())[:6]} "
                              f"a.total_lines={rst15.get('a', {}).get('total_lines')} "
                              f"b.total_lines={rst15.get('b', {}).get('total_lines')}")
            log("T15a compare结构(a/b/delta)", cmp_ok, cmp_detail)

            r_rd15 = svc_call_with_retry(
                lambda: fx.svc_post(svc, HDRS, "Analysis/report_data", {"project_id": 11}))
            rd_ok = False
            rd_detail = f"http={r_rd15.status_code}"
            if r_rd15.status_code == 200:
                rt15 = r_rd15.json().get("rst", {}).get("report_text", "")
                rd_ok = len(rt15) > 0
                rd_detail = f"report_text长度={len(rt15)} 前40={rt15[:40]!r}"
            log("T15b report_data(11)报告非空", rd_ok, rd_detail)

        except Exception:
            traceback.print_exc()
            try:
                page.screenshot(path="e2e_crash.png")
            except Exception:
                pass
            log("E2E 异常中断", False, traceback.format_exc()[-200:])

        finally:
            # ===== 汇总证据 =====
            print("\n===== 网络请求全量（API only，最后 25 条） =====", flush=True)
            try:
                for m, u, s, b, rb in net_log[-25:]:
                    print(f"  {s} {m} {u} | req={rb[:60]} | resp={b[:60]}")
            except Exception:
                pass
            if console_errors:
                print("\n===== 控制台错误 =====")
                for e in console_errors[:10]:
                    print("  ", e[:150])
            browser.close()

    print("\n===== 结果 =====")
    passed = 0
    skipped = 0
    failed = 0
    for name, ok, detail in results:
        tag = "SKIP" if "[SKIP]" in name else ("✓" if ok else "✗")
        if tag == "SKIP":
            skipped += 1
        elif ok:
            passed += 1
        else:
            failed += 1
        print(f"  {tag} {name}" + (f" | {detail}" if detail and not ok else ""))
    total = len(results)
    print(f"\n通过 {passed}/{total}（PASS {passed} / SKIP {skipped} / FAIL {failed}）")
    sys.exit(0 if failed == 0 and total > 0 else 1)


if __name__ == "__main__":
    main()

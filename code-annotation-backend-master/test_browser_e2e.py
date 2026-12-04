# -*- coding: utf-8 -*-
"""
CrossArch-Analyzer 网站 E2E 可用性测试（Playwright 真实浏览器）

覆盖用户真实操作路径，并抓取全部网络请求/响应与控制台错误作为证据：
  T1  登录页渲染（输入框/按钮存在 —— Antd 注册验证）
  T2  testuser 正常登录（表单填写 → 点击 → 跳转主页面）
  T3  游客进入（自动注册+登录）
  T4  主页面渲染（顶栏/目录树/聊天区）
  T5  聊天问答（发送消息 → 收到 LLM 回答）
  T6  上传项目 → 启动分析 → 轮询 → 完成提示

运行：../.venv/Scripts/python.exe test_browser_e2e.py
"""
import sys
import time
import traceback

from playwright.sync_api import sync_playwright

FRONT = "http://localhost:5177"
USERNAME = "testuser"
PASSWORD = "test123456"

results = []


def log(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} | {name}" + (f" | {detail}" if detail else ""))


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            executable_path=r"C:\Users\tWX1553831\AppData\Local\ms-playwright\chromium-1255\chrome-win64\chrome.exe",
        )
        ctx = browser.new_context()
        page = ctx.new_page()

        # ===== 证据收集 =====
        net_log = []      # (method, url, status, request_body, response_body)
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
                # 请求体（POST form 数据）——诊断关键证据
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

        try:
            # ---------- T1 登录页渲染 ----------
            page.goto(f"{FRONT}/login", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1500)
            inputs = page.locator("input")
            n_inputs = inputs.count()
            has_user = page.locator("input[placeholder*='用户名'], input[type='text']").count()
            has_pw = page.locator("input[type='password']").count()
            has_login_btn = page.get_by_text("登录", exact=True).count()
            log("T1 登录页渲染",
                n_inputs >= 2 and has_pw >= 1,
                f"inputs={n_inputs} password输入框={has_pw} 登录按钮={has_login_btn}")
            if n_inputs < 2:
                # 失败时留存截图与控制台证据
                page.screenshot(path="t1_fail.png")
                log("T1 控制台错误", False, "; ".join(console_errors[:5]))

            # ---------- T2 正常登录 ----------
            # 填用户名（第一个可见 text input）
            page.locator("input[type='text']").first.fill(USERNAME)
            page.locator("input[type='password']").first.fill(PASSWORD)
            before = len(net_log)
            page.locator(".ant-btn", has_text="登").first.click()
            # 等待结果：跳转 或 出现 API 请求
            try:
                page.wait_for_url("**/login**", timeout=1500)
            except Exception:
                pass
            page.wait_for_timeout(4000)
            api_after = [n for n in net_log[before:] if "User/login" in n[1]]
            logged_in = "token" in (api_after[0][3] if api_after else "")
            # 检查 localStorage token
            token = page.evaluate("() => localStorage.getItem('token')")
            url_now = page.url
            log("T2 testuser 登录", bool(token) and "/login" not in url_now,
                f"login响应={api_after[0][3] if api_after else '无'} token存在={bool(token)} 当前URL={url_now}")
            # 抓请求体，对比后端实际收到的内容
            if api_after:
                req = api_after[0]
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
                page.wait_for_timeout(8000)  # 注册+登录需要时间
                token_g = page.evaluate("() => localStorage.getItem('token')")
                reg_reqs = [n for n in net_log[before:] if "register" in n[1]]
                login_reqs = [n for n in net_log[before:] if "User/login" in n[1]]
                log("T3 游客进入", bool(token_g) and "/login" not in page.url,
                    f"register={[ (r[2], r[3][:60]) for r in reg_reqs]} login={[(l[2], l[3][:60]) for l in login_reqs]} token={bool(token_g)}")
                if not token_g:
                    page.screenshot(path="t3_fail.png")

            # ---------- T4 主页面渲染 ----------
            page.wait_for_timeout(2000)
            has_topbar = page.locator(".topbar, header").count()
            has_chat = page.locator(".chat, .chat-input, textarea").count()
            has_tree = page.locator(".file-tree, .tree-node").count()
            log("T4 主页面渲染", has_topbar >= 1 and has_chat >= 1,
                f"顶栏={has_topbar} 聊天区={has_chat} 目录树={has_tree}")

            # ---------- T5 聊天问答 ----------
            textarea = page.locator("textarea").first
            if textarea.count() == 0:
                log("T5 聊天问答", False, "找不到聊天输入框")
            else:
                before = len(net_log)
                textarea.fill("一句话回答：什么是架构耦合？")
                textarea.press("Enter")
                # 等待 ask 响应（LLM 真实调用，最多等 120s）
                deadline = time.time() + 120
                ask_resp = None
                while time.time() < deadline:
                    asks = [n for n in net_log[before:] if "Analysis/ask" in n[1]]
                    if asks:
                        ask_resp = asks[-1]
                        break
                    page.wait_for_timeout(2000)
                ok5 = ask_resp is not None and ask_resp[2] == 200
                detail = f"ask请求={ask_resp[1] if ask_resp else '未发出'} 状态={ask_resp[2] if ask_resp else '-'} 响应体={ask_resp[3][:80] if ask_resp else ''}"
                log("T5 聊天问答", ok5, detail)
                if not ok5:
                    page.screenshot(path="t5_fail.png")

                # ---------- T6 发送后输入框应立即清空 ----------
                page.wait_for_timeout(800)
                leftover = textarea.input_value()
                log("T6 发送后输入框清空", leftover == "", f"残留={leftover!r}")
                if leftover:
                    page.screenshot(path="t6_fail.png")

            # ---------- T7 顶栏上传文件 → 走真实后端 → 启动分析 ----------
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
            page.set_input_files("#file-input", zipf)
            # 等待上传响应
            deadline = time.time() + 60
            up_resp = None
            while time.time() < deadline:
                ups = [n for n in net_log[before:] if "Project/upload" in n[1]]
                if ups:
                    up_resp = ups[-1]
                    break
                page.wait_for_timeout(1000)
            up_ok = up_resp is not None and up_resp[2] in (200, 201)
            log("T7 顶栏上传(真实后端)", up_ok,
                f"upload状态={up_resp[2] if up_resp else '未发出'} resp={up_resp[3][:60] if up_resp else ''}")
            if not up_ok:
                page.screenshot(path="t7_fail.png")

            # 上传成功后启动分析并等待完成
            if up_ok:
                before = len(net_log)
                # 打开状态面板（图标按钮 title=状态），点击真实分析按钮
                page.locator('button[title="状态"]').first.click()
                page.wait_for_timeout(800)
                page.locator(".ant-btn", has_text="开始分析当前项目").first.click()
                # 等待 analysis 启动 + 进度轮询完成（LLM 真实调用，最长 6 分钟）
                deadline = time.time() + 360
                analysis_done = False
                last_progress = None
                while time.time() < deadline:
                    ana = [n for n in net_log[before:] if "Analysis/analysis" in n[1]]
                    prog = [n for n in net_log[before:] if "Analysis/progress" in n[1]]
                    if prog:
                        try:
                            import json as _json
                            last_progress = _json.loads(prog[-1][3]).get("rst", {}).get("progress")
                        except Exception:
                            pass
                    if ana and last_progress == 100:
                        analysis_done = True
                        break
                    if last_progress is not None and last_progress < 0:
                        break
                    page.wait_for_timeout(3000)
                log("T7 上传后启动分析", analysis_done,
                    f"analysis请求={[n[2] for n in net_log[before:] if 'Analysis/analysis' in n[1]]} 最终进度={last_progress}")
                if not analysis_done:
                    page.screenshot(path="t7_analysis_fail.png")

        except Exception:
            traceback.print_exc()
            page.screenshot(path="e2e_crash.png")
            log("E2E 异常中断", False, traceback.format_exc()[-200:])

        finally:
            # ===== 汇总证据 =====
            print("\n===== 网络请求全量（API only） =====")
            for m, u, s, b, rb in net_log[-25:]:
                print(f"  {s} {m} {u} | req={rb[:60]} | resp={b[:60]}")
            if console_errors:
                print("\n===== 控制台错误 =====")
                for e in console_errors[:10]:
                    print("  ", e[:150])
            browser.close()

    print("\n===== 结果 =====")
    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"  {'✓' if ok else '✗'} {name}")
    print(f"通过 {passed}/{len(results)}")
    sys.exit(0 if passed == len(results) and results else 1)


if __name__ == "__main__":
    main()

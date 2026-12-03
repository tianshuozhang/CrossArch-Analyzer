from db.db_task import TaskDB

from utils.path import *

import time, json, threading

task_db = TaskDB()

from algo_framework.main import analyze, ask

from llm_tools.task import update_progress

# 正在运行的分析工作线程注册表：task_id -> Thread
# 用于 /Analysis/cancel 时 join 工作线程，避免 rmtree 与工作线程的竞态
_running_analysis_threads: dict[int, threading.Thread] = {}
_threads_lock = threading.Lock()


def _all_llm(analysis_project_root: str, task_id: int, result_path: str):
    print(analysis_project_root)
    try:
        analysis_result = analyze(
            project_root=analysis_project_root,
            task_id=task_id,
        )
        with open(result_path, "w") as f:
            analysis_result["file_tag_data"] = [
                {
                    "file_path": item["file_path"],
                    "tag_data": sorted(
                        [
                            {
                                "start": tag_item["start"],
                                "end": tag_item["end"],
                                "arch_names": list(tag_item["arch_names"]),
                            }
                            for tag_item in item["tag_data"]
                        ],
                        key=lambda x: int(x["start"]),
                    ),
                }
                for item in analysis_result["file_tag_data"]
            ]
            json.dump(analysis_result, f)

        update_progress(task_id, 100)
    except SystemExit:
        # 工作线程被取消（check_and_update 里 sys.exit）：只需正常退出线程
        print(f"任务 {task_id} 已被取消，工作线程退出")
    except Exception as e:
        # 其余异常：记录进度为失败（-1），避免前端永远轮询
        print(f"分析任务 {task_id} 执行失败: {e}")
        try:
            update_progress(task_id, -1)
        except Exception:
            pass
    finally:
        with _threads_lock:
            _running_analysis_threads.pop(task_id, None)


def _test_long_sleep(task_id: int, output_path: str):
    time.sleep(5)
    result = {"message": "success"}
    task_db.update_progress(task_id, 100)
    with open(output_path, "w") as f:
        json.dump(result, f, indent=4)


def execute_analysis(
    task_id: int,
    user_id: int,
):
    project_root = path_dir_analysis_content(user_id, task_id)
    output_path = path_file_analysis_task_result(user_id, task_id)
    thread = threading.Thread(
        target=_all_llm,
        args=(project_root, task_id, output_path),
        daemon=True,
    )
    with _threads_lock:
        _running_analysis_threads[task_id] = thread
    thread.start()


def execute_ask(question: str, user_id: int):
    # 注入当前打开项目的上下文（项目根目录即 open/content 目录）
    project_root = path_dir_open_content(user_id)
    answer = ask(question, project_root=project_root, user_id=user_id)
    return answer

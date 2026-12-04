from db.db_task import TaskDB

task_db = TaskDB()


def update_progress(task_id: int, new_progress: int):
    """更新任务进度"""
    task_db.update_progress(task_id, new_progress)


def check_task_killed(task_id: int) -> bool:
    """检查任务是否被要求取消
    如果返回true，那么需要完成llm的清理工作，
    清理工作完成后调用下面的`clear_task_killed`表示清理完成，然后立刻退出执行"""
    return task_db.get_task_killed(task_id)


def clear_task_killed(task_id: int | None = None):
    """表示llm的清理工作完成（只清当前任务的 killed 标志。

    原实现 UPDATE 不带 WHERE 会清掉所有任务的 killed 标志，
    多用户/多任务并发取消时互相干扰（A 的取消被 B 的完成标志清掉）。
    task_id 缺省时保持旧行为（清全部），仅供兼容。）
    """
    if task_id is not None:
        task_db.clear_task_killed(task_id=task_id)
    else:
        task_db.clear_task_killed()


import sys


def check_and_update(task_id: int, new_progress: int):
    """llm如果没有什么清理工作要做的话，使用这个简单函数"""
    if check_task_killed(task_id):
        clear_task_killed(task_id=task_id)
        sys.exit(0)
    update_progress(task_id, new_progress)

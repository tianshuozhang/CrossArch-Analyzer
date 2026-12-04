from db.db_relation import RelationDB
from db.db_file import FileDB

relation_db = RelationDB()
file_db = FileDB()

# relation 行里非架构列（架构列是动态增删的，其余列排除）
_ARCH_EXCLUDE_KEYS = {"start", "end", "file_id", "project_id"}


def aggregate_project_statistics(project_id: int) -> dict:
    """聚合一个项目的行级标注统计（供 statistics/compare/report_data/dashboard 复用）

    返回：
    {
        "arch_lines": {arch名: 标注行数（同架构跨段去重）},
        "total_lines": 被标注的总行数（跨架构去重）,
        "tagged_files": 有标注的文件数,
        "per_file": [{path, total(该文件被标注行数), tagged(该文件标注段数)}],
    }
    """
    # === 1. 取出项目下全部 relation 原始行（含 file_id 与各架构列） ===
    rows = relation_db.get_relation_rows_by_project_id(project_id)

    # === 2. 取出项目下全部文件，建 file_id -> path 映射 ===
    files = file_db.get_files_by_project_id(project_id)
    path_by_id = {f["id"]: f["path"] for f in files}

    # === 3. 从行里动态识别架构列（列是动态增删的，不能写死） ===
    arch_names: list[str] = []
    for row in rows:
        for key in row:
            if key not in _ARCH_EXCLUDE_KEYS and key not in arch_names:
                arch_names.append(key)

    # === 4. 逐行累计：按架构/按文件分别用行集合去重（段间重叠不重复计数） ===
    arch_line_sets: dict[str, set[int]] = {name: set() for name in arch_names}
    file_line_sets: dict[int, set[int]] = {}
    file_segment_count: dict[int, int] = {}
    for row in rows:
        file_id = int(row["file_id"])
        lines = set(range(int(row["start"]), int(row["end"]) + 1))
        file_line_sets[file_id] = file_line_sets.get(file_id, set()) | lines
        file_segment_count[file_id] = file_segment_count.get(file_id, 0) + 1
        for name in arch_names:
            if row.get(name) == 1:
                arch_line_sets[name] |= lines

    # === 5. 组装结果 ===
    per_file = []
    for file_id, line_set in file_line_sets.items():
        per_file.append(
            {
                "path": path_by_id.get(file_id, str(file_id)),
                "total": len(line_set),
                "tagged": file_segment_count.get(file_id, 0),
            }
        )
    per_file.sort(key=lambda item: item["path"])

    return {
        "arch_lines": {name: len(arch_line_sets[name]) for name in arch_names},
        "total_lines": len(set().union(*file_line_sets.values())) if file_line_sets else 0,
        "tagged_files": len(file_line_sets),
        "per_file": per_file,
    }

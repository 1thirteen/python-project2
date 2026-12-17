# python-project2

《挑战课题—Python 编程》课题 II：**数据库编程 —— 基于 Python 的管理信息系统设计**。

选题《学生管理系统》：Python 标准库 `sqlite3` + Tkinter，零第三方依赖，一个命令即可建库运行。
支持管理员 / 学生双角色登录、万行级数据的分页浏览、批量录入、Excel / CSV 导入导出、浅色 / 深色主题。

提交说明：**代码以压缩包 `python-project2.zip` 提交，设计报告《课题2-学生管理系统-设计报告.docx》单独提交**。压缩包解压后为 `python-project2/` 目录，以下命令都在该目录执行；界面截图 `gui-*.png` 放在压缩包根目录。

![登录](gui-登录.png)

## 能做什么

- **登录与角色**：启动先登录，管理员进入管理端（六个页签），学生进入学生端（两个只读页签）
- **浏览 / 搜索 / 排序**：按学号、姓名、电话模糊搜索，按班级筛选，点表头排序
- **分页**：每页 20 / 50 / 100 / 200 条可选，1 万学生下单页查询 1–3 ms
- **增删改**：学生、班级、课程、成绩四类数据都能在界面上增删改
- **成绩录入**：按「学号 + 课程号 + 学期」单条录入，留空表示「未录入」
- **批量录入**：选「班级 + 课程 + 学期」，一张表里一次填完整班成绩
- **Excel / CSV 导入**：`.xlsx`、`.xlsm`、`.csv` 都能导入学生名册与成绩，逐行报错不中断
- **Excel / CSV 导出**：学生名册、成绩明细、个人成绩单都能导出为 CSV 或 Excel（.xlsx）
- **成绩单**：可打印 HTML（浏览器里 Ctrl+P）
- **账号管理**：管理员可新增账号、绑定学生、重置密码、删除账号、按学号批量生成学生账号
- **学生端**：查看本人成绩与个人信息，可修改电话 / 邮箱、修改密码
- **统计报表**：班级人数与平均分、每门课的均分/最高/最低/及格率、加权平均分排行
- **深色模式**：菜单「视图 → 深色主题」，偏好记在 `data/ui.json`
- **两种界面**：Tkinter 图形界面（默认）与命令行界面，共用同一套业务层

### 默认演示账号

| 用户名 | 密码 | 角色 | 说明 |
| ------ | ---- | ---- | ---- |
| `admin` | `admin123` | 管理员 | 管理端全部功能 + 账号管理 |
| `20240101` | `123456` | 学生 | 张伟，只能看本人信息与成绩 |
| `20240201` | `123456` | 学生 | 刘洋，同上 |

口令用 PBKDF2-HMAC-SHA256（12 万次迭代 + 随机盐）存储，库里没有明文；改密码走「账号 → 修改密码」。

## 角色与权限

| 能力 | 管理员 | 学生 |
| ---- | ------ | ---- |
| 学生 / 班级 / 课程 / 成绩的增删改 | 是 | 否 |
| 查看全部学生与成绩 | 是 | 仅本人 |
| 成绩单导出 / 打印 | 是 | 是 |
| 统计报表 | 是 | 仅本人成绩汇总 |
| 账号管理（新增 / 重置 / 批量生成） | 是 | 否 |
| 修改本人联系方式 | 是 | 是 |
| 修改密码 | 是 | 是 |

权限在业务层校验（`service/auth.py` 的 `ensure_admin` / `ensure_self_or_admin`），不是只靠隐藏按钮；
学生端没有成绩录入、导入导出学生等写入口，直接调用写函数会被拒绝。

## 快速开始

```powershell
# 1) 建库并灌入示例数据（3 个班 / 10 名学生 / 5 门课 / 41 条成绩 / 3 个账号）
python main.py init --reset

# 2) 图形界面（启动后先登录）
python main.py

# 3) 命令行界面
python main.py cli students list
python main.py cli students list --keyword 王 --sort name
python main.py cli students list --page 2 --size 4
python main.py cli scores list --student-id 3
python main.py cli stats courses
```

`python main.py cli -h` 查看全部子命令。退出码：`0` 成功，`1` 业务错误（如学号重复），`2` 参数或配置错误。
命令行不需要登录，直接以管理员身份执行。

常用命令行操作：

```powershell
python main.py cli students add --sno 20260301 --name 林小满 --gender 女 --class-id 3
python main.py cli students edit 11 --phone 13800000010
python main.py cli students show 3                     # 成绩单
python main.py cli students delete 11                  # 成绩级联删除

python main.py cli students import --file 学生名册.xlsx  # 支持 .xlsx / .xlsm / .csv
python main.py cli scores import --file 成绩.xlsx
python main.py cli students transcript 3 --out 成绩单.xlsx   # .csv / .xlsx / .html

python main.py cli scores set --student-id 3 --course-id 1 --term 2024-2025-1 --score 65
python main.py cli scores list --missing               # 只看未录入
python main.py cli export --what students --out 学生名册.xlsx
python main.py cli export --what scores --out 成绩明细.csv

python main.py cli users list                          # 账号列表
python main.py cli users batch --password abc123       # 按学号批量生成学生账号
python main.py cli users batch --password abc123 --class-id 2
```

## 数据导入导出

- **学生表头**：`学号, 姓名, 性别, 班级, 电话, 邮箱, 出生日期`（中文或英文字段名均可，至少要有学号和姓名）
- **成绩表头**：`学号, 课程号, 学期, 成绩`（成绩留空表示未录入）
- **Excel**：`.xlsx` / `.xlsm`，只读第一张工作表；日期序列号自动转 `YYYY-MM-DD`
- **CSV**：自动识别 UTF-8 / GBK / UTF-16，也兼容制表符分隔
- 逐行报错：失败行给出「第几行 + 原因」，其它行照常入库
- 旧式 `.xls` 不支持，会提示另存为 `.xlsx` 或 `.csv`
- 图形界面「导入导出 → 保存导入模板」可生成 CSV 模板；导出 Excel 时数字保持数字类型

## 截图（压缩包根目录）

| 管理员「用户」页签 | 学生端「我的成绩」 |
| --- | --- |
| ![用户](gui-用户.png) | ![学生端成绩](gui-学生端-成绩.png) |

| 学生端「个人信息」 | 深色主题 |
| --- | --- |
| ![学生端信息](gui-学生端-信息.png) | ![深色](gui-深色.png) |

| 成绩列表 | 统计报表 |
| --- | --- |
| ![成绩](gui-成绩.png) | ![统计](gui-统计.png) |

## 目录结构

```
python-project2/
├─ README.md               项目说明（本文件）
├─ main.py                 统一入口：init / GUI / CLI
├─ config.json             数据库路径、分页大小、窗口尺寸、主题
├─ gui-*.png               10 张界面截图（README 引用）
├─ db/
│  ├─ schema.sql           5 张表 + 3 个视图 + 触发器 + 索引
│  └─ seed.sql             示例数据与演示账号（含 NULL、不及格、跨学期等边界样本）
├─ common/                 配置、异常、日志、分页计算、终端表格
├─ store/                  数据访问层：只写 SQL，不校验、不弹窗
│  ├─ connection.py        连接、事务、建库（每个连接都开外键）
│  ├─ users.py             账号表 SQL
│  ├─ students.py / classes.py / courses.py / scores.py
├─ service/                业务层：校验、异常翻译、统计口径、权限
│  ├─ auth.py              口令哈希、登录、角色权限、账号管理
│  ├─ sheet.py             CSV / Excel 读写（标准库实现）
│  ├─ imports.py           表格导入（逐行报错）
│  ├─ exports.py           名册/成绩/成绩单导出（CSV / Excel / HTML）
│  └─ reports.py           班级、课程、排行统计
├─ ui/
│  ├─ theme.py             浅色 / 深色两套 ttk 样式
│  ├─ login.py             登录窗口与角色分发
│  ├─ tk_app.py            管理端六页签、分页器、表单弹窗、批量录入
│  ├─ student_app.py       学生端只读界面（成绩 / 个人信息）
│  └─ cli_app.py           argparse 子命令 + 等宽表格输出
├─ tools/benchmark.py      万行级基准：造数据、测分页、看执行计划
└─ tests/                  157 个单元测试（标准库 unittest）
```

## 数据模型

```
classes 1 ──< students 1 ──< scores >── 1 courses
   (班级)        (学生)         (成绩)        (课程)

users: username / role / student_id → students（唯一、可空）
```

- `scores` 用复合主键 `(student_id, course_id, term)`：同一学生同一门课重修时靠学期区分，重复录入会被数据库拦下
- 成绩允许 NULL：区分「还没考」与「考了 0 分」，聚合时自动跳过
- 删班级 → 学生 `class_id` 置 NULL（未分班）；删学生 / 删课程 → 成绩级联删除；删学生 → 其账号级联删除
- 改成绩由触发器自动刷新 `updated_at`
- SQLite 外键默认关闭，`store/connection.py` 在每个连接上显式 `PRAGMA foreign_keys = ON`
- 旧数据库启动时自动补建 `users` 表；没有管理员时自动补默认管理员 `admin / admin123`

完整字段、约束与示例数据见 `db/schema.sql` 与 `db/seed.sql`；设计报告与数据库说明单独提交，不在本压缩包内。

## 性能：万行级实测

```powershell
python tools/benchmark.py --students 10000
```

本机（SQLite 3.53 / Python 3.12）实测：

| 场景 | 中位耗时 |
| ---- | -------- |
| 学生第 1 页 / 第 10 页 | 1.5 ms / 1.3 ms |
| 学生按班级筛选 | 1.7 ms |
| 成绩第 1 页 | 11 ms |
| 成绩按学期筛选 | 19 ms |
| 课程聚合统计 | 12 ms |
| 加权排行（全表） | 46 ms |

分页查询全部走索引：`idx_students_class_name`、`idx_scores_term`、`idx_scores_course`，
`EXPLAIN QUERY PLAN` 可在基准脚本输出里核对。`LIKE '%关键字%'` 无法走索引，属于预期内的全表扫描。

## 测试

```powershell
python -m unittest discover -s tests -t .
```

157 个用例：建表与约束、外键级联、触发器、三个视图的统计口径、分页边界、CSV / Excel 导入逐行报错、
成绩单导出、批量录入、登录与越权拦截、账号管理、批量生成账号、联系方式修改、命令行输出、
图形界面冒烟（无图形环境自动跳过）。

## 约定

- **不引入第三方依赖**，全部使用标准库；换机器即可运行。
- `data/`、`logs/`、`.tmp-tests/` 为运行时生成，不随压缩包提供；`data/student.db` 由 `init` 生成。
- 运行日志写到 `logs/app.log`（1 MB × 3 轮转），出错时同时打一份到控制台。
- 提交信息用 `<类型>: <中文说明>`，类型取 `feat`、`fix`、`docs`、`test`、`chore`。
- 提交前 `python -m unittest discover -s tests -t .` 必须通过。

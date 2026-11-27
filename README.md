# 青禾社区合奏教室返听服务

领练员用固定教案核对两席通路、安排独听并按号查单。学员向混音端直接调推子。值班员按实际返听的发生顺序封存和复领收课明细。通路是本机逻辑线路，音量以整数点表示。

## 运行

使用 Python 3.11 标准库。在仓库根目录运行完整回归。

```sh
python3 -B check_project.py
```

运行一天的排练演示。

```sh
python3 -B -m tests.test_day
```

也可在两个终端分别启动混音端和控台。数据库文件由服务创建，再次启动应使用原文件。

```sh
python3 -B -m mixer.service --db mixer.sqlite3 --port 8761
python3 -B -m desk.service --db desk.sqlite3 --port 8762 --mixer http://127.0.0.1:8761
```

## 本机 HTTP

写接口接收 UTF-8 JSON 对象，读接口将表中参数作为 URL 查询项。每个字段必须准确提供一次。课堂、版号、席位、声部和操作号等名称为 1–80 个字符的非空字符串，禁止首尾空白和控制字符。开始任次是混音端签发的字符串，调用方应原样提交。成功返回 HTTP 200 和 JSON 对象。

| 服务 | 请求 | 字段 |
| --- | --- | --- |
| 混音 | POST `/load` | `classroom`, `version`, `seats` |
| 混音 | POST `/check` | `classroom`, `seat` |
| 混音 | GET `/check` | `classroom`, `seat` |
| 混音 | POST `/fader` | `classroom`, `part`, `value` |
| 混音 | GET `/listen` | `classroom` |
| 控台 | POST `/solo` | `classroom`, `operation`, `allow` |
| 控台 | POST `/release` | `classroom`, `operation`, `start_round` |
| 控台 | GET `/lookup` | `classroom`, `operation` |
| 控台 | POST `/file` | `classroom`, `record` |
| 控台 | GET `/read` | `classroom`, `record` |

例如，运行 `curl -sS -H 'Content-Type: application/json' --data-binary @samples/lesson.json http://127.0.0.1:8761/load` 装载样例。`seats` 是两个 `{seat, part, lane}` 对象，每席使用不同席位、声部及 `near` 或 `far` 通路。装载回包是已固定的教案，席位顺序不影响重投。同课堂固定另一版或改写同版会冲突。初次装载的两席设定都是 0。POST 校听实际按该席路由试放 30 点并保存结果。GET 校听读取该席上次结果。回包含 `classroom`、`seat`、`part`、`lane`、两条线路的 `played`。

`fader` 接受 0–100 的 JSON 整数。回包含 `classroom`、`part`、`value`、`output`。`listen` 返回 `classroom` 和当前 `output`。有生效独听时，实际返听只放出所有生效单共同允许的声部，交集为空时两席均为 0。本地推子仍可提交，解除遮盖时立即采用最新设定。

`allow` 是非空声部列表，按集合比较。控制操作号在一个课堂内跨开始和退出共用。失答时回包为 `status: pending`，附课堂、原操作、种类和原参数。`lookup` 在能读得原首执时结单，也可原号原参重投。查单本身不发起尚未送达的控制操作。`status: applied` 的回包有 `receipt`，内含 `classroom`、`operation`、`kind`、`parameters`、`start_round`、`output`、`round_changed`、`cutoff`、`event`。`event` 为空表示该次没有可听变化，`cutoff` 记录当时的实播截点。退出以指定开始任次为范围。新退出号针对已结束的已知任次可办成无变化结果。

收课回包含 `classroom`、`record`、`cutoff` 和按课堂实办序排列的 `events`。事件保留来源、控制操作或调音声部、适用任次及前后音量。待查原单阻止签发新收课号。签发后原号复领使用保存的整份前缀。后续实播仍可发生。

错误回包含 `error`。输入格式或非法音量返回 400。未知课堂、席位、声部、任次、操作号或收课号返回 404。同号异参、课堂教案冲突及待查收课返回 409。收课时混音历史暂不可取返回 503。已明确拒绝的控制操作撤销待核占位，异参冲突保留已存在的原单。

`/apply-solo`、`/apply-release`、`/first-receipt` 和 `/played` 是混音端与控台的本机交接接口。每对服务使用各自原有数据库。两个服务绑定环回地址，面向同一可信本机环境。

# CareerForge Skill v0.2.1

用自己的软件项目练面试。先把第一次的想法和操作说清楚，再用证据纠正误区，最后换个情境看自己能否独立判断。默认用英文问一题，中文反馈。也能用本人的经历练 STAR，或从提供了出处的面经里选练习重点。

## 直接开始

没有准备材料也能试。对启用了技能的助手说“`$careerforge 用 jobSeeker 帮我练项目`”。它会围绕 [v0.46 的真实代码](https://github.com/4shacklesss/jobSeeker/tree/064758f9d5ed407a84142ed8877da932cb3c973f) 先问一个问题。情境是模拟的，样例里的实现不算作你的个人贡献。

想练重试，可以直接说“`$careerforge 用订单重试练一次，先让我预测订单表行数`”。v0.2.1 新增两组 SQLite 对照，只改变订单编号是否有唯一约束，直接查询订单行数。原有 21 个实验和历史记录继续沿用原先的测量口径。

把下面一句发到启用了技能的对话里，附上一小段自己愿意分享的项目经历或代码即可。

> $careerforge 我做过一个同步职位的后台。我能讲清主流程，出错时只懂一部分。请从我负责的重试逻辑开始做 Project Deep Dive。一次问一个问题，先等我自己试。

如果已经有岗位目标，在 [jobSeeker](https://github.com/4shacklesss/jobSeeker) 的岗位详情导出 `.jobseeker.json`，预览后只把这份文件交给教练，另说清本人做过的部分。也可以直接提供一段岗位原文。材料里的观察日期、可选方向和要求有不同含义，详见[岗位材料约定](docs/INTERVIEW_EXPORT.md)。

| 你想怎么练 | 可以直接说 |
| --- | --- |
| 完全不了解 | “我没学过事务，先用最小例子讲清楚。” |
| 想先自己分析 | “我想再试一次，先别提示。” |
| 卡住了 | “只改一个条件给反例，别给结论。” |
| 找原因 | “先记下我刚才的原话和做法，我想亲手验证。” |
| 测试能否迁移 | “换到没练过的情境，不要给我看刚才的答案。” |
| 行为面试 | “用我这次线上故障练 STAR，重点追问是我自己做了什么。” |

## 选择使用方式

- **本机技能**。将 [skills/careerforge](skills/careerforge/SKILL.md) 整个目录放入个人技能目录，如 `$CODEX_HOME/skills/careerforge` 或 `~/.codex/skills/careerforge`。已有同名版本时先核对，不直接覆盖。打开新对话后试用 `$careerforge`。
- **技能包**。在支持技能上传的工作区，检查并按该工作区的导入入口选择生成的 `careerforge-v0.2.1.zip`。能否使用本地文件和脚本取决于实际环境。上传技能不等于授予远程会话本机练习本的访问权。
- **普通聊天**。把生成的 `careerforge-v0.2.1.md` 放进对话或粘贴其中的指引，说明“按这个流程练项目”。文末有用于答后核对的带行号源码，独立作答前先别往下看。只有实际能访问脚本时才能执行实验或使用本地练习本。普通聊天可做静态核对、推演和生成续练卡，由本人带回下一轮。

两份产物可在项目根目录使用 Python 3.11 及以上版本生成，默认写入 `.local/releases/`。脚本只依赖 Python 标准库，不需要 API Key。对话由使用者选择的宿主模型完成。

```sh
python -B tools/package_skill.py
python -B tools/package_skill.py --check
```

## 用自己的代码

最简单的方式是贴一段脱敏代码，并说明自己负责哪部分。若希望本机读取指定行，可以给出绝对根目录、相对文件名和起止行。例如“用 `D:\ExampleProject` 下 `src/service.py` 的第 10 到 24 行追问我失败路径”。也能先自行查看选段。

```sh
python -I -B skills/careerforge/scripts/excerpt.py --root "D:\ExampleProject" --file src/service.py --start 10 --end 24
```

工具只打开选中的单个本地 UTF-8 源码文件，检查整份文件的常见敏感标记，返回带真实行号的选段。文件上限 128 KiB，最多 48 行、3,600 字。不会执行源码。过滤无法识别全部隐私，请勿选择含凭据或不能分享的代码。需要时直接贴脱敏片段。

## 想亲手验证时

以下例子用内存中的 SQLite 模拟一次重试。先只看题面，独立预测订单表行数。将最后一条命令里的 `N` 换成自己的整数预测后再运行。

```sh
python -B skills/careerforge/scripts/lab.py list
python -B skills/careerforge/scripts/lab.py ask order-1
python -B skills/careerforge/scripts/lab.py run order-1 --predict N
```

`order-1` 和 `order-2` 的 `trace.select_count` 是实测订单行数。`retry-1` 和 `retry-2` 测通知入队数，`retry-3` 测任务入队数。缺少关键条件或预测对象不符时，不给原答评分。只想看演示时可把 `--predict N` 换成 `--demo`。

23 个固定实验还涵盖事务、缓存、前端响应顺序与分类误差。5 个 `feed` 实验使用 jobSeeker v0.46 的固定 `check` 函数和内存数据库。它们只能验证该判断函数的行为。实验不会执行用户提供的项目、访问招聘网站或投递申请。没有真实材料支持时，面试题标为模拟。

## 如何记录真实进步

只有明确要求时才启用本机练习本。示例命令仅查看计数，不建立文件。

```sh
python -B skills/careerforge/scripts/journal.py summary
```

- 练习本把原答、当时的假设和操作、帮助、后续修正分别记录。错因须经本人核对。原答更正后仍能查看，重新尝试不会改写首答结果。
- `next` 只建议本练习本里没有出现过的情境。第一次独立预测、借助提示的回答、重做与修订分开统计。实验预测是否命中有明确分母，无法用它证明已经理解机制，也无法证明练习提高了真实面试通过率。
- 默认文件为 `~/.careerforge/interviews.sqlite3`，导出的 `*.journal.json` 和数据库均为明文。请放在私人目录。禁止写入技能目录和 Git 工作区。技能包不含私人记录、简历或模型权重。用户选择提供给聊天服务的内容受对应服务的数据处理设置约束。
- 详见[可选工具和练习记录](skills/careerforge/references/tools.md)。旧版浏览器练习不会自动迁移。继续旧题可以提供自己整理的脱敏续练卡。

## 离线检查

```sh
python -B -m unittest discover -s tests -v
```

测试覆盖岗位材料校验、单文件边界、固定实验、答题分支、历史实验留证、导入导出、并发写入和打包后在新目录运行。升级与集成检查见[验收说明](docs/VALIDATION.md)。测试不连接外部模型。请用[对话验收场景](docs/EVALUATION.md)另行观察追问质量和能否独立迁移。

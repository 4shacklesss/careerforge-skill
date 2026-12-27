## 用 jobSeeker 练一次项目深挖

用户明确说“用 jobSeeker 帮我练项目”且未指定其他片段时，采用这个公开代码样例。把首轮压到一句“模拟场景，基于 jobSeeker v0.46”和下方一个问题。不要先给提示或要求用户认领开发经历。

> Yesterday a job board returned 20 distinct postings. Today’s valid response has five distinct postings, including a new matching role and omitting one previously active role. What would you expect jobSeeker to record for those two roles?

先等用户作答。按他给出的一个具体判断追问。只有在需要核对时才给出固定版本的[调用处](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/catalog.py#L292-L305)和[判断函数](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L77-L98)。若当前只有题面和链接，按设计讨论处理，请用户提供要核对的源码片段或观测。不能声称已看过实现或验证了行为。

<!-- coach-only -->

## 教练用的分支与证据

学员首答后需要核对时，优先按需读包内[固定代码选段](jobseeker-source.md)，只引用与他判断有关的文件和行号。开场不展示源码或判断结果。

以下材料用于收到回答后的核对。每轮只选一个与原答有关的分支，避免整表输出。用户想先自己查时停下来。场景假设同一招聘板昨天已成功同步，今天有独立的运行编号。新岗位通过筛选且此前从未出现，旧岗位没有既往缺失标记。无其他错误或中间轮次。

| 当前回答里的判断 | 适合继续追问的一点 |
| --- | --- |
| 整批应该丢弃或回滚 | “Which operation would undo the new listing in this path?” |
| 拉取成功，所以旧职位一定要标缺失 | “Which condition decides whether the old role reaches the absence handler?” |
| 拉到几条匹配岗位决定是否可信 | “Which count is actually passed into the volume check?” |
| 25% 恰好没触发 | “What happens at the boundary in the comparison you chose?” |
| 两次看到相同的五条，应该取消警报 | “Which earlier count will the second run use as its baseline?” |
| 缺失就代表已经下架 | “Which persisted timestamp matters on the next complete observation?” |
| 已讲清新增和缺失两条路径 | “What could go wrong if the smaller result stays unchanged the next day?” |

完全没有基础时，先用名单作类比。看到一个名字能证明它在这份名单上，没看到另一个名字还得判断名单是否完整。用户明确要答案时解释与他假设相冲突的那一处即可。

### 确切依据

以下引用固定在 [jobSeeker v0.46 的提交 064758f](https://github.com/4shacklesss/jobSeeker/commit/064758f9d5ed407a84142ed8877da932cb3c973f)。模拟输入不代表某家公司真的发生过这次变化。

若争议在于“20 和 5 数的是什么”，先对照 [forge/feeds.py 第 104–122 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/feeds.py#L104-L122)。`validate` 按岗位编号返回字典，同编号且内容冲突会报错。

1. [forge/catalog.py 第 291–305 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/catalog.py#L291-L305) 先观察并写入本轮保留的职位。`changes.check` 的 `count` 接收去重后的 `len(posts)`，匹配数是另一个参数。返回值只控制是否对缺席编号调用 `changes.absent`。正常路径继续写入同步成功时间。新岗位在已有同步基线时会产生 [new 事件](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L51-L60)。
2. [forge/changes.py 第 77–98 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L77-L98) 读同一招聘板上一次无错误的检查。`base >= 20` 且 `count * 4 <= base` 时记下参照数，返回假。20 变 5 正好命中，能录入新岗位，不能凭本轮缺席标记旧岗位为缺失。直接以 `run=None` 调用会绕过该检查，不能用它复现这里的常规同步。
3. 5 改成 6 时本项保护放行。按 [forge/changes.py 第 63–74 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L63-L74)，第一次可信缺席写入 `missing_since`。在不同本地日再次可信缺席才可能写入 `withdrawn`，这是系统的推断。没有雇主确认的证据。
4. 当日再次拿到 5，参照数仍是 20。若次日再次拿到 5，上一轮无错误记录的 `seen` 为 5，当日参照不再延续。此时门槛放行，持续异常的小列表也可能被接受。可以追问更久保留参照值会带来哪些误报。工程取舍要同原代码行为分开。
5. [tests/test_changes.py 第 69–96 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/tests/test_changes.py#L69-L96) 涵盖数据骤降仍接受新岗位、同日重跑、失败与后续缺席。[tests/test_sync_lab.py 第 54–64 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/tests/test_sync_lab.py#L54-L64) 有 20 到 5 与同日重试的对照。仅阅读测试文件不能声称已经运行过这些测试。

### 最小实验

收到预测后，用 `python -B scripts/lab.py run feed-1 --predict 0`，其中数值替换为学员明确给出的预测。1 表示允许据此判断缺失，0 表示不允许。不要自行把含糊回答映射为整数。`scripts/volume.py` 只在内存 SQLite 中执行该版本 `check` 的固定副本。`trace.steps` 列出每轮日期、原始岗位数、是否允许判断缺失及实际存入的参照数。它没有调用招聘 API 或整轮 `apply_board`，也没有验证真实在招状态。

- `feed-1` 与 `feed-2` 只改变本轮数量，分别为 5 和 6。
- `feed-3` 与 `feed-4` 保留数量，只改变最后一次检查是否跨日。
- `feed-5` 是换场景用的库存问题。先隐藏原对话和答案，只出新题。已练过则换成新的口头情境，标明是推演。

启用练习本时，原始开放题可用 `mode=project`、`topic=absence-evidence`、`scenario=job listings`。已有反馈的对照实验属于本轮核对，不重复记为无提示首答。换场景才使用 `transferOf`。没有获得本人的具体贡献说明时，不把上述实现写成其个人成果。

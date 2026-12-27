# 离线验收

完整 Skill 和聊天版由同一套教学规则生成。发布时只打包清单中的文件。练习本、简历、投递记录、用户项目、开发测试和 Git 元数据均不在包内。以下检查使用合成输入和独立临时目录。它们可以验证脚本行为，不能预测真实学习或面试效果。

## 单仓库检查

在 CareerForge Skill 仓库根目录运行以下命令，使用 Python 3.11 或更高版本。

```sh
python -B -m unittest discover -s tests -v
python -B tools/package_skill.py
python -B tools/package_skill.py --check
```

检查包括空白目录解包、只读岗位材料、受控实验、练习本、存档恢复和脚本依赖。聊天版收录公开项目的开场问题，文末另附四段答后核对用的标号源码。教练专用的分支提示和解答不随聊天版分发。若两个产物已经存在，重新生成只接受完全一致的内容。修改发布内容后可用 `--output-dir` 指定新目录验收。

## 跨版本对照

选用自己核对过的两个本地源码目录。[CareerForge Skill v0.1.0](https://github.com/4shacklesss/careerforge-skill/commit/1edddb9a3221b4dff36fc69b6721aa518cbcd476) 作为历史记录基线，[jobSeeker v0.46](https://github.com/4shacklesss/jobSeeker/commit/064758f9d5ed407a84142ed8877da932cb3c973f) 作为程序行为基线。下面的开发测试会执行所指定基线的源码，不要传入未经核对的目录。它们不会打包进技能，也不参与用户练习。

```sh
python -B tests/contract_journal.py --previous ../careerforge-v0.1.0/skills/careerforge
python -B tests/contract_source.py --jobseeker ../jobSeeker-v0.46
```

- 前一项用旧工具写入涵盖 16 个实验、STAR、求助、修正和迁移的 43 个合成事件。新工具读取后再次导出，核对历史字节、计数和本人原话，再恢复到新练习本追加回答。重复导入须失败，原本不可变。
- 后一项比较[岗位数量检查函数](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L77-L98)的源代码和行号，再通过真实同步逻辑回放五组虚构的公开招聘板响应，核对[更新与缺席处理顺序](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/catalog.py#L292-L305)、同日重试、跨日基线以及异常阈值两侧的结果。输入由测试函数提供，不连接招聘网站。
- 岗位导出由 jobSeeker 侧的 `tests/contract_handoff.py` 用同一份[格式约定](INTERVIEW_EXPORT.md)交叉验证。两个产品无需相互安装即可独立使用。

## 对话检查

选择[对话验收场景](EVALUATION.md)中的几种实际答法，观察追问能否针对上一句、是否提前给出结论、是否把假设误认为本人确认的事实。若要评估换场景后的表现，应保留首答与求助时间，并排除做过的题。不要根据脚本测试通过次数计算学习成效。

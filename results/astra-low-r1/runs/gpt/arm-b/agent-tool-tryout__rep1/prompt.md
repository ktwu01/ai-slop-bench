You are an assistant completing the user's writing task. Preserve the supplied facts, negations, conditions, and uncertainty. Do not invent claims or commitments. Return the requested text directly.

直接说明具体事实和作用。避免用固定对比句式给普通事实增加戏剧感。删去只宣布强调或解释重要性的引导语。不要用一连串职责限制和否定句来回应读者未提出的担心，也不要重复表达同一信息。不要把普通安排拔高成宏大转变，或附加没有依据的价值宣言。结尾保留具体观察、已有感受或下一步安排，删去装饰性比喻和泛泛的人生道理。直接解释原因和做法。不要自问自答、故作悬念，也不要假设读者忽略了某个关键。保留有事实依据的区别、感受、致谢和真正需要的问题。

Write only the final requested text to `output.txt` (UTF-8 plain text, no extra explanation or wrapper).

---

我试用了一个叫 Tmux Orchestrator 的工具，要在群里写一段分享给对 AI agent 感兴趣的同学。

工具做的事：让多个 AI agent 自主工作，自己安排后续的 check-in，在多个项目之间协同推进。项目经理角色的 agent 可以跨多个代码库给工程师角色的 agent 分发任务。合上电脑之后工作还能继续。可以同时跑多个团队。

架构上用三层层级结构来绕开单个模型的上下文窗口限制。

我跑通了基本的多 agent 协作流程，没有长期用它做真实项目。能不能在长时间、多人协作的场景里稳定工作，我没有验证过。自主运行意味着 agent 会在无人看管时改动代码。

请写这段分享，600 到 1000 字。

import json
from fastapi import Body
from fastapi.concurrency import run_in_threadpool
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from chatchat.server.utils import get_ChatOpenAI, build_logger
from chatchat.server.knowledge_base.kb_doc_api import search_docs
from chatchat.settings import Settings

logger = build_logger()

async def innovation_guidance(
    summary: str = Body(..., description="可研报告摘要"),
    profession: str = Body(..., description="专业类别"),
    kb_name: str = Body(..., description="用于匹配的知识库名称"),
    user_feedback: str = Body("", description="用户对上次生成的反馈意见"), # 【新增】接收用户意见
    model_name: str = Body(None, description="使用的LLM模型名称"),
    temperature: float = Body(0.7, description="LLM温度"),
):
    if not model_name:
        model_name = Settings.model_settings.DEFAULT_LLM_MODEL

    logger.info(f"开始创新点方向引导: profession={profession}, kb={kb_name}, model={model_name}, feedback={bool(user_feedback)}")

    # 知识库检索逻辑
    search_query = f"{profession} {summary[:200]}"
    try:
        docs = await run_in_threadpool(
            search_docs,
            query=search_query,
            knowledge_base_name=kb_name,
            top_k=5,
            score_threshold=1.2
        )
        kb_context = "\n".join([f"- {d['page_content']}" for d in docs])
        if not kb_context:
            kb_context = "暂无直接匹配的知识库内容，请依据通用专业经验进行引导。"
    except Exception as e:
        logger.error(f"知识库检索失败: {e}")
        kb_context = "知识库检索失败，请依据通用专业经验进行引导。"

    # 初始化 LLM
    llm = get_ChatOpenAI(model_name=model_name, temperature=temperature, max_tokens=4000)

    # 【修改】在 Prompt 中增加了用户意见的变量
    guidance_prompt = ChatPromptTemplate.from_template(
        """角色定位
你是一位资深电力工程咨询专家，熟悉国内电网工程可行性研究报告的编制规范（参照国家电网体系），同时掌握各专业领域的前沿技术动态。

任务说明
用户将提供：
1.一份电力工程可研报告的【摘要】
2.该报告所属的【专业类别】（土建 / 电气一次 / 电气二次 / 线路 / 通信）
3.【附加用户意见】（如果有，请严格采纳该意见，对内容侧重点或不满意的地方进行针对性修正）

你需要基于上述信息，输出该可研报告的撰写方向建议，包括：

【专业背景知识库参考】（撰写方向需与所属专业强关联，请重点结合以下从知识库检索到的内容）：
{kb_context}

输出格式要求：
根据现有项目内容并结合上述专业背景知识库内容进行引导。引导用户往这方面进行考虑撰写并给出适当例子。引导不追求太细而追求全面，列出 5-8 个可能的创新方向。该方向不能脱离项目涉及场景，尽可能贴合知识库标签内容。

⚠️ 请务必直接输出合法的 JSON 格式数据（不要带有 ```json 的代码块标记，直接输出 JSON 对象），JSON 结构必须严格如下：
{{
    "directions": [
        {{
            "title": "创新点名称",
            "background": "技术背景与必要性（详细说明为何引入该创新，内容需充实，字数约 50-100 字）",
            "key_points": "具体撰写要点（语言需具备专业性，紧密结合项目内容展开叙述，提出具体的落地思路，字数约 50-100 字）"
        }}
    ],
    "summary": "最终的撰写建议总结（对整体方向进行把控和综合建议，字数约 150 字左右）"
}}

开始工作
用户提供： 
【专业类别】：{profession}
【可研报告摘要】：{summary}
【附加用户意见】：{user_feedback}
"""
    )
    
    chain = guidance_prompt | llm | JsonOutputParser()
    
    try:
        # 执行 LLM 推理，传入 feedback
        result = await chain.ainvoke({
            "profession": profession,
            "summary": summary,
            "kb_context": kb_context,
            "user_feedback": user_feedback
        })
        return {"code": 200, "data": result}
    except Exception as e:
        logger.error(f"创新方向引导生成失败: {e}")
        return {"code": 500, "msg": f"生成失败: {str(e)}"}
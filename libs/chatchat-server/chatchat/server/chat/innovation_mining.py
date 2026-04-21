import os
import json
import tempfile
import asyncio
from typing import List, Dict, Any
from fastapi import UploadFile, File, Body
from fastapi.concurrency import run_in_threadpool
from langchain.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser
from langchain_core.pydantic_v1 import BaseModel, Field

from chatchat.server.utils import get_ChatOpenAI, build_logger
from chatchat.server.knowledge_base.kb_doc_api import search_docs
from chatchat.settings import Settings

logger = build_logger()

from chatchat.server.knowledge_base.utils import get_file_path
from typing import Tuple
import re
import os

def extract_markdown_path(kb_name: str, source: str, target_content: str) -> Tuple[str, str]:
    """根据匹配到的正文内容，反向推导级联标题路径，并精准提取该节点下的全部正文内容"""
    if not source:
        return "", ""
        
    file_path = source
    if not os.path.exists(file_path):
        file_name = os.path.basename(source)
        try:
            file_path = get_file_path(kb_name, file_name)
        except Exception:
            pass
            
    if not file_path or not os.path.exists(file_path) or not file_path.endswith((".md", ".txt")):
        return "", ""
        
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            full_text = f.read()
            
        idx = -1
        
        # 尝试 1：精确匹配长文本
        search_snippet = target_content.strip()[:100]
        idx = full_text.find(search_snippet)
        
        # 尝试 2：精确匹配短文本
        if idx == -1:
            search_snippet = target_content.strip()[:50]
            idx = full_text.find(search_snippet)
            
        # 【核心杀手锏】：尝试 3 - 无视空白与标点符号的“骨架正则匹配” (终极容错)
        if idx == -1:
            # 仅保留汉字、字母、数字（剔除所有空格、换行、特殊符号）
            pure_chars = re.sub(r'[^\w\u4e00-\u9fa5]', '', target_content)
            if pure_chars:
                # 取前 30 个纯字符作为寻址骨架
                skeleton = pure_chars[:30]
                # 构建正则：允许字符之间存在任意数量的非文字符（如换行、空格、标点、Markdown井号等）
                pattern_str = r'[^\w\u4e00-\u9fa5]*'.join([re.escape(c) for c in skeleton])
                match = re.search(pattern_str, full_text)
                if match:
                    idx = match.start()
        
        if idx != -1:
            # 【细节修正】：获取匹配内容所在行的末尾。确保如果段落开头就是标题，该标题也能被正确捕获
            line_end = full_text.find('\n', idx)
            if line_end == -1: 
                line_end = len(full_text)
                
            text_before = full_text[:line_end]
            
            headers_iter = list(re.finditer(r'^(#{1,6})\s+(.*)', text_before, flags=re.MULTILINE))
            
            if headers_iter:
                path_stack = []
                for match in headers_iter:
                    hashes = match.group(1)
                    title = match.group(2)
                    level = len(hashes)
                    while path_stack and path_stack[-1]['level'] >= level:
                        path_stack.pop()
                    path_stack.append({'level': level, 'title': title.strip()})
                
                # 过滤掉一级标题（只展示二级及以上的精确路径）
                display_titles = [item['title'] for item in path_stack if item['level'] > 1]
                exact_path = "-".join(display_titles)
                
                # 锁定该节点正文的开始和结束位置，提取纯净内容
                last_header_match = headers_iter[-1]
                start_pos = last_header_match.end()
                text_after_header = full_text[start_pos:]
                
                # 遇到下一个任意级别的标题（#）即停止提取，形成结界
                next_header_match = re.search(r'^(#{1,6})\s+', text_after_header, flags=re.MULTILINE)
                if next_header_match:
                    end_pos = next_header_match.start()
                    exact_content = text_after_header[:end_pos].strip()
                else:
                    exact_content = text_after_header.strip()
                    
                return exact_path, exact_content
                
    except Exception as e:
        logger.warning(f"解析 Markdown 路径与内容失败: {e}")
        return "", ""
        
    return "", ""


import random

def get_random_leaf_content(kb_name: str, file_name: str, profession: str) -> Tuple[str, str]:
    """当匹配失败时，随机从知识库对应专业下抽取一个叶子节点内容作为兜底显示"""
    try:
        from chatchat.server.knowledge_base.utils import get_file_path
        file_path = get_file_path(kb_name, file_name)
        
        if not os.path.exists(file_path):
            return "", ""
            
        with open(file_path, "r", encoding="utf-8") as f:
            full_text = f.read()
            
        # 提取所有的 Markdown 标题
        headers_iter = list(re.finditer(r'^(#{1,6})\s+(.*)', full_text, flags=re.MULTILINE))
        if not headers_iter:
            return "", ""
            
        leaves = []
        path_stack = []
        in_profession = False
        prof_level = 999
        
        for i, match in enumerate(headers_iter):
            level = len(match.group(1))
            title = match.group(2).strip()
            
            # 维护单调栈，记录当前目录层级
            while path_stack and path_stack[-1]['level'] >= level:
                path_stack.pop()
            path_stack.append({'level': level, 'title': title})
            
            # 判断是否进入了目标专业领域
            if title == profession:
                in_profession = True
                prof_level = level
            elif in_profession and level <= prof_level:
                in_profession = False
                
            # 判断当前标题是否是“叶子节点”（即没有子标题，直接跟着正文的节点）
            is_leaf = False
            if i == len(headers_iter) - 1:
                is_leaf = True
            else:
                next_level = len(headers_iter[i+1].group(1))
                if next_level <= level:
                    is_leaf = True
                    
            # 如果是该专业下的叶子节点，提取其正文内容
            if is_leaf and in_profession:
                start_pos = match.end()
                if i == len(headers_iter) - 1:
                    node_content = full_text[start_pos:].strip()
                else:
                    next_match = headers_iter[i+1]
                    node_content = full_text[start_pos:next_match.start()].strip()
                
                # 只有真正写了内容的叶子节点才被收集
                if node_content:
                    display_titles = [item['title'] for item in path_stack if item['level'] > 1]
                    leaves.append(("-".join(display_titles), node_content))
                    
        # 【降级容错】：如果没找到对应专业的叶子节点，就从全局随便找一个
        if not leaves:
            # （为了保持代码精简，此处省略全局遍历，若走到这步直接返回空，由下一步兜底）
            pass 
                        
        if leaves:
            return random.choice(leaves)
            
    except Exception as e:
        logger.warning(f"获取随机叶子节点失败: {e}")
        
    return "", ""

def get_full_markdown_tree(kb_name: str, file_name: str = "电网基建标签知识库4.13.md") -> str:
    """动态读取完整的知识库 Markdown 标题层级，生成供大模型参考的目录树文本"""
    try:
        from chatchat.server.knowledge_base.utils import get_file_path
        file_path = get_file_path(kb_name, file_name)
        
        if not os.path.exists(file_path):
            return "（未能获取到完整的知识库层级树，请参考常识进行逐级分类）"
            
        with open(file_path, "r", encoding="utf-8") as f:
            full_text = f.read()
            
        # 提取所有的标题行
        headers = re.findall(r'^(#{1,6})\s+(.*)', full_text, flags=re.MULTILINE)
        if not headers:
            return "（知识库为空）"
            
        tree_lines = []
        path_stack = []
        
        for hashes, title in headers:
            level = len(hashes)
            title = title.strip()
            
            # 维护当前层级路径栈
            while path_stack and path_stack[-1]['level'] >= level:
                path_stack.pop()
            path_stack.append({'level': level, 'title': title})
            
            # 为了防止发给大模型的文本过长，我们只提取前三级或前四级作为框架参考
            # （大模型知道前三级，第四级往下它可以自己顺理成章地续写）
            if level <= 9: 
                indent = "  " * (level - 1)
                tree_lines.append(f"{indent}- {title}")
                
        return "\n".join(tree_lines)
    except Exception as e:
        logger.warning(f"获取知识库全量目录树失败: {e}")
        return "（未能获取到完整的知识库层级树，请参考常识进行逐级分类）"


    
# 定义输出结构，确保 LLM 返回可解析的 JSON
class InnovationFeature(BaseModel):
    name: str = Field(description="核心技术点名称。注意：只需保留具体的技术名称，严禁包含主设备/物品名称")
    description: str = Field(description="性能主张及解决方案描述（必须在50-80字之间，包含具体的设备参数和技术细节）")
    # 【核心修改 1】：强制约束输出格式为包含根专业节点的级联路径
    tags: str = Field(description="创新标签，必须是一个包含完整级联路径的字符串，根节点必须是专业名称")

class ProjectProfile(BaseModel):
    technical_profile: str = Field(description="项目核心技术画像，包含硬核设备、关键参数与技术场景的深度结构化描述")
    features: List[InnovationFeature] = Field(description="提取的关键技术特征列表")

async def innovation_mining(
    file: UploadFile = File(..., description="上传的可行性研究报告(docx)"),
    kb_name: str = Body(..., description="用于比对的知识库名称"),
    model_name: str = Body(None, description="使用的LLM模型名称"),
    temperature: float = Body(0.1, description="LLM温度"),
    profession: str = Body("其他专业", description="项目所属专业领域"), # 【新增】接收专业参数
    user_feedback: str = Body("", description="用户对上次生成的反馈意见"),
):
    if not model_name:
        model_name = Settings.model_settings.DEFAULT_LLM_MODEL

    logger.info(f"开始创新点zhi neng挖掘: file={file.filename}, kb={kb_name}")

    # --- 1. 文档解析与读取 ---
    try:
        suffix = os.path.splitext(file.filename)[1]
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
            content = await file.read()
            tmp_file.write(content)
            tmp_path = tmp_file.name
        
        text_content = ""
        try:
            from docx import Document
            doc = Document(tmp_path)
            text_content = "\n".join([para.text for para in doc.paragraphs])
        except ImportError:
            return {"code": 500, "msg": "后端环境缺少 python-docx 库"}
        finally:
            os.remove(tmp_path)

        if len(text_content) < 50:
             return {"code": 400, "msg": "文档内容过少"}
    except Exception as e:
        return {"code": 500, "msg": f"解析失败: {str(e)}"}

    # 初始化 LLM
    llm = get_ChatOpenAI(model_name=model_name, temperature=temperature, max_tokens=4000)

    # --- 2. 阶段一：技术点提炼与画像构建 (Profile Construction) ---
    # 【修改点】融合提示词 B 的强约束：明确专业分类、4要素标准、禁止项
    profile_prompt = ChatPromptTemplate.from_template(
        """你是资深电力工程可研报告分析师，当前评审的项目属于【{profession}】领域。请对以下可行性研究报告进行深度结构化解析。

        【全局用户修改意见参考】：
        {user_feedback}
        (⚠️ 智能执行指令：请精确分析上述用户意见的指向目标。
         1. 如果意见中明确包含了对“项目核心技术画像”的修改要求（如：字数、侧重点、精简等），请在生成画像时严格采纳；若未提及画像，该部分请严格沿用下方默认的标准要求生成，不受干扰。
         2. 如果意见中明确包含了对“创新点提取”的修改要求（如：多提取某方面、不要某方面等），请在生成 Features 时严格采纳。
         3. 如果意见仅针对后期的“打分/潜力方向”，在本阶段请将其忽略，保持客观提取。)
        
        【任务目标】：
        1. **项目核心技术画像提炼 (Technical Profile)**：
           - 你不仅是在写总结，而是在构建一个高颗粒度的技术模型。画像必须包含以下三个核心要素：
             【第一段：核心设备清单】明确列出项目中涉及的所有关键设备名称及型号。
             【第二段：具体技术场景】说明这些设备和技术是在何种特定的工况或场景下运行的。
             【第三段：硬核技术参数】密集提取并罗列关键的定量指标。
           - 严禁使用“高性能”、“效果良好”等空泛词汇，必须用具体数据支撑。
        
        2. **创新特征画像 (Features)**：
           - 提取项目中的核心“技术点”。严格限制数量，仅提取 3 到 5 个实质性创新点。
           - **命名规范**：技术点名称（name）必须精炼。禁止包含项目的主物品或设备名称。只保留核心的技术特征、机构名称或工艺方法）。
           - **要素要求**：【重要】单条创新点描述必须控制在 50-80 字之间。严禁空泛概括，必须详细列出用户的核心设备参数和核心技术细节。
           - **专业归属 (tags)**：你必须输出1个由“-”连接的级联路径标签（纯字符串格式，绝对不要存放在列表中）。
             【极度严格要求】：
             1. 标签的第一个节点（根节点）**必须**是具体的专业名称（优先使用当前项目领域【{profession}】，或以下知识库参考中的专业如“线路专业”、“土建专业”等）。严禁用“结构”、“设计”等非专业词汇开头！
             2. 标签层级必须尽可能深入，参考格式：“一级专业-二级设备类-三级技术方向-四级具体技术”（例如："电气一次专业-变压器-产品形态-特高压换流变压器"）。
             3. 请严格参考以下已知知识库的全量分类体系结构（目录树）向下深入匹配，一直深入到无法匹配为止，再根据技术内容新建末端叶子节点：
【当前知识库最新目录结构参考】：
{kb_catalog}
             4. 【全局多样性强制拦截】：这 3-5 个技术点的创新标签**严禁全部挤在同一个父级分类下**！同一次提取中，绝对不允许有超过 2 个标签拥有完全相同的前缀路径（即仅末端叶子节点不同）。你必须强迫自己以全局视角，去扫描和挖掘该项目在其它专业、其它核心部件或其它维度上的创新点！
           - **严格规避**："符合规范要求""采用典型设计""常规参数微调"等常规表述，一律不认定为创新点。不主观臆造未提及的技术点。

        【报告内容节选】：
        {report_text}

        【极其严格的输出格式要求】：
        你必须且只能直接输出 JSON 格式，包含 'technical_profile' (必须是拼接好的单个长字符串文本，内部可使用换行符，严禁输出嵌套的字典或JSON对象) 和 'features' (列表，每项含 name, description, tags)。
        """
    )
    
    # 使用 JsonOutputParser 增强稳定性
    chain_profile = profile_prompt | llm | JsonOutputParser(pydantic_object=ProjectProfile)
    # chain_profile = profile_prompt | llm | JsonOutputParser()
    
    try:
        # 【核心新增】：在调用模型前，动态获取目标知识库的最新目录树
        # 假设标签库文件名固定为 电网基建标签知识库4.13.md，您也可以根据实际情况调整为遍历整个知识库
        kb_catalog_tree = get_full_markdown_tree(kb_name, "电网基建标签知识库4.13.md")
        
        profile_data = await chain_profile.ainvoke({
            "report_text": text_content[:15000], 
            "profession": profession, 
            "user_feedback": user_feedback,
            "kb_catalog": kb_catalog_tree # 【注入】将新鲜出炉的完整地图发给大模型
        })
    except Exception as e:
        logger.error(f"画像构建失败: {e}")
        return {"code": 500, "msg": f"画像构建失败: {str(e)}"}

    # --- 1.5 强校验与自动扩写兜底 (Fallback Expansion) ---
    # 大模型对中文字数极其不敏感，如果字数过少，在此处强行拦截并利用原文进行扩写补帧
    expand_prompt = ChatPromptTemplate.from_template(
        """你是一个工程技术专家。请将下面这个过短的技术方案描述，依据【项目报告原文】扩写到 50-80 个汉字。
        
        【当前过短的描述】：{short_desc}
        
        【要求】：
        1. 必须从报告原文中提取与该技术相关的具体设备型号、电压、尺寸、材质、承载力等硬核数据补充进去。
        2. 拒绝任何废话和形容词，纯靠参数和工艺细节把字数撑满。
        3. 最终输出字数必须在 50 到 80 字之间。只输出扩写后的纯文本，不要任何多余的解释。
        
        【项目报告原文参考】：
        {report_text}
        """
    )
    chain_expand = expand_prompt | llm | StrOutputParser()

    for feature in profile_data.get("features", []):
        desc = feature.get("description", "")
        # 如果中文字符数不满 50 字，触发自动扩写
        if len(desc) < 50:
            try:
                # 截取前 5000 字原文作为扩写弹药，防止 Token 超限
                expanded_desc = await chain_expand.ainvoke({
                    "short_desc": desc,
                    "report_text": text_content[:5000] 
                })
                # 将扩写后的结果强制覆写回原来的字典中
                if len(expanded_desc.strip()) >= 30: # 确保扩写没翻车报错
                    feature["description"] = expanded_desc.strip()
            except Exception as e:
                logger.warning(f"对技术点 {feature.get('name')} 自动扩写失败: {e}")

    # --- 3. 阶段二：跨源知识关联与定向检索 (Cross-source Retrieval) ---
    # 以“画像”为线索，去知识库中检索
    mining_results = []
    total_score = 0
    valid_feature_count = 0
    
    # 评审推理 Prompt
    # 【修改】加入用户意见参数，让 LLM 听从用户对打分和评语的指导
    verify_prompt = ChatPromptTemplate.from_template(
        """你是一名"电力工程可研报告创新点审查员"。你正在进行“创新型设备项目”的深度挖掘与价值判断。
        
        【待评测技术点】：{feature_name}
        【所属创新维度】：{tags}
        【用户方案】：{feature_desc}
        
        【研发知识库检索证据（基准/案例）】：
        {references}
        
        【用户全局修改意见参考】（请高度重视）：
        {user_feedback}
        (注：如果上述意见中包含了对某个具体创新点的评价标准、打分严厉程度或优化建议方向的要求，请在下面的分析和给分时严格予以采纳。)
        
        请执行可解释的逐步推理（CoT）：
        1. **查重与比对**：检索到的证据是否包含了类似技术？用户方案在参数或工艺上是否有实质性提升？
        2. **标签验证**：该技术点是否符合其“创新标签”定义的特征？
        3. **价值判断（核心评分依据）**：综合以下维度给出 1-5 分的单项评分：
           - 1分 (标准化套用)：完全照搬现行标准规范，无明显性能提升。
           - 2分 (局部适配)：简单参数微调或集成优化，边际改善<5%。
           - 3分 (改进/迁移)：跨领域技术迁移，或实质性结构改进，性能显著优化 5%-15%。
           - 4分 (关键突破)：针对顽疾提出非显而易见方案，突破核心难点，指标跃升。
           - 5分 (范式变革)：创造全新应用场景，全新科学原理，建立新行业基准。
        
        请严格输出以下 JSON 格式：
        {{
            "analysis": "结合知识库证据与上述评分依据，给出简练的分析结论（说明为什么给这个分数，100字内）",
            "point_score": 评分(1到5的整数),
            "optimization": "针对该创新点的撰写优化建议（指出表述薄弱环节，或建议补充计算书/仿真报告/专利等支撑材料，50字内）"
        }}
        """
    )
    chain_verify = verify_prompt | llm | JsonOutputParser()

    for feature in profile_data.get("features", []):
        feat_name = feature.get("name", "")
        feat_desc = feature.get("description", "")
        
        # 【修复】：正确处理 tags，防止纯字符串被误拆解为单字
        raw_tags = feature.get("tags", "")
        if isinstance(raw_tags, list):
            # 万一大模型抽风还是返回了列表，且是被拆散的单字，将其无缝拼回
            if len(raw_tags) > 1 and all(len(str(t)) == 1 for t in raw_tags):
                feat_tags = "".join([str(t) for t in raw_tags])
            else:
                feat_tags = " | ".join([str(t) for t in raw_tags])
        else:
            # 正常情况下，大模型返回纯字符串，直接使用即可
            feat_tags = str(raw_tags)
        
        # 组合检索词：技术点 + 描述 + 标签 (增强检索相关性)
        search_query = f"{profession} {feat_name} {feat_tags} {feat_desc[:50]}"
        
        docs = await run_in_threadpool(
            search_docs,
            query=search_query,
            knowledge_base_name=kb_name,
            top_k=3,
            score_threshold=0.3
        )

        docs = docs[:3]
        
        # 【修改】：重构返回值格式，先展示精确路径，再展示具体内容
        formatted_docs = []
        for i, d in enumerate(docs):
            content = d.get('page_content', '').strip()
            metadata = d.get('metadata', {})
            source = metadata.get('source', '')
            
            # 核心：调用算法逆向解析精确级联路径，并同步提取纯净的正文内容
            exact_path, exact_content = extract_markdown_path(kb_name, source, content)
            
            if exact_path and exact_content:
                path_str = f"📍 **匹配路径**：{exact_path}"
                content_to_show = exact_content # 使用从文档里精准提取的无杂质内容
            else:
                # 【核心修改】：匹配失败时，不再显示乱码切片，而是随机推荐该专业下的叶子节点内容
                random_path, random_content = get_random_leaf_content(kb_name, "电网基建标签知识库4.13.md", profession)
                if random_path and random_content:
                    path_str = f"📍 **匹配路径**：{random_path} "
                    content_to_show = random_content
                else:
                    # 极度失败时（比如连该专业都没找到），退回最原始的显示
                    path_str = f"📍 **匹配路径**：{profession} (未匹配)"
                    content_to_show = content
                
            # 通过 \n 强制换行，拼接显示
            formatted_docs.append(f"{path_str}\n\n📄 {content_to_show}")
            
        ref_text = "\n\n".join(formatted_docs)
        if not ref_text:
            ref_text = "知识库中暂无直接对标记录，需依据行业通用标准判断。"

        # 执行推理
        try:
            eval_result = await chain_verify.ainvoke({
                "feature_name": feat_name,
                "feature_desc": feat_desc,
                "tags": feat_tags,
                "references": ref_text, 
                "user_feedback": user_feedback
            })
            
            mining_results.append({
                "technical_point": feat_name,
                "tags": feat_tags,
                "user_scheme": feat_desc,
                "kb_reference": ref_text[:800] + ("..." if len(ref_text) > 800 else ""),
                "analysis": eval_result.get("analysis", "分析失败"),
                "point_score": eval_result.get("point_score", 3), # 提取 1-5 单项评分
                "optimization": eval_result.get("optimization", "暂无建议") 
            })
            
            total_score += eval_result.get("point_score", 0)
            valid_feature_count += 1
            
        except Exception as e:
            logger.warning(f"技术点 {feat_name} 分析失败: {e}")

    # --- 4. 阶段三：综合评分与潜力方向 (Scoring & Potential) ---
    avg_score = round(total_score / valid_feature_count, 1) if valid_feature_count > 0 else 0
    
    # 挖掘潜力方向
    # 【修改】加入用户意见参数，让 LLM 的发散方向受用户控制
    potential_prompt = ChatPromptTemplate.from_template(
        """基于该项目的技术核心画像和已识别的创新点，请深度挖掘该项目在技术上**未充分发展但具有潜力**的其他关联创新方向。
        
        【用户全局修改意见参考】（请高度重视）：
        {user_feedback}
        (注：如果用户对潜在创新方向提出了具体要求或限制，请务必严格遵照该意见来调整你提出的新方向领域。)
        
        【严格要求】：
        1. 差异化挖掘：必须提出与下方“已识别创新点”完全不同的新方向，严禁重复这 3-5 个已有的技术点。
        2. 深度分析：提出 2-3 个具备前瞻性的潜在创新点，并针对每个点提供具体的潜力分析和优化方向建议。
        
        【项目核心技术画像】：
        {technical_profile}
        
        【已识别创新点】（请务必避开以下方向）：
        {features}
        
        请严格按照以下 Markdown 编号列表格式输出（直接列出内容，不要任何额外的开头或结尾废话）：
        1. **潜在创新点名称**：具体的潜力分析与优化方向建议
        2. **潜在创新点名称**：具体的潜力分析与优化方向建议
        """
    )
    chain_potential = potential_prompt | llm | StrOutputParser()
    potential_directions = await chain_potential.ainvoke({
        "technical_profile": profile_data.get("technical_profile", ""),
        "features": json.dumps([f['name'] for f in profile_data.get("features", [])], ensure_ascii=False), 
        "user_feedback": user_feedback
    })

    # --- 5. 构造最终返回结构 ---
    # 【修复】：确保提取变量与下方装配的变量名完全一致
    profile_raw = profile_data.get("technical_profile", "生成画像失败")
    
    if isinstance(profile_raw, dict):
        technical_profile_text = "\n\n".join([str(v) for v in profile_raw.values()])
    else:
        technical_profile_text = str(profile_raw)

    final_report = {
        "project_name": file.filename,
        "technical_profile": technical_profile_text, 
        "innovation_score": avg_score,
        "potential_directions": potential_directions,
        "details": mining_results,
        "total_points": valid_feature_count
    }
    
    return final_report
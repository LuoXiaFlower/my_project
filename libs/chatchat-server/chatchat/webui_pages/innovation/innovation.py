import streamlit as st
import requests
import json
import pandas as pd
import io
import time
from chatchat.webui_pages.utils import ApiRequest
from chatchat.server.utils import api_address, get_config_models, get_config_platforms, get_default_llm

def innovation_mining_page(api: ApiRequest, is_lite: bool = False):
    st.title("基于检索增强技术的创新型设备项目创新点智能挖掘")

    # ---------------------------------------------------------
    # 初始化 Session State (保护状态，增加历史反馈列表)
    # ---------------------------------------------------------
    if "mining_report" not in st.session_state:
        st.session_state.mining_report = None
    if "report_file_name" not in st.session_state:
        st.session_state.report_file_name = "未命名项目"
    if "mining_feedback_history" not in st.session_state:
        st.session_state.mining_feedback_history = [] # 【新增】记录历史挖掘意见

    # ---------------------------------------------------------
    # 侧边栏配置
    # ---------------------------------------------------------
    with st.sidebar:
        st.header("⚙️ 挖掘配置")
        
        kb_list = [x["kb_name"] for x in api.list_knowledge_bases()]
        selected_kb = st.selectbox(
            "关联研发知识库：",
            kb_list,
            index=0 if kb_list else None,
            help="包含通用设备标准、历史技术资产及创新标签索引的知识库"
        )
        
        st.divider()
        st.subheader("🧠 模型引擎")
        
        platforms = ["所有"] + list(get_config_platforms())
        selected_platform = st.selectbox("模型平台", platforms, index=0, key="platform_select")
        
        llm_models = list(get_config_models(model_type="llm", platform_name=None if selected_platform == "所有" else selected_platform))
        default_model = get_default_llm()
        default_index = llm_models.index(default_model) if default_model in llm_models else 0
        
        model_name = st.selectbox(
            "推理模型 (LLM)：",
            llm_models,
            index=default_index,
            help="推荐使用 DeepSeek-V3, Qwen-Max 等具备强逻辑推理能力的模型"
        )
        
        temperature = st.slider("创新发散度 (Temperature)", 0.0, 1.0, 0.7)

    # ---------------------------------------------------------
    # 主体业务区域：文件上传与挖掘触发
    # ---------------------------------------------------------
    professions = [
        "电气一次专业", "电气二次专业", "土建专业", 
        "线路专业", "通信专业", "配网专业", 
    ]
    selected_profession = st.selectbox("请选择项目所属专业领域：", professions)
    
    uploaded_file = st.file_uploader("请上传创新型设备可行性研究报告", type=['docx'])

    if uploaded_file is not None:
        st.success(f"已就绪：{uploaded_file.name}")
        
        # 首次挖掘按钮
        if st.button("开始创新点智能挖掘", type="primary", use_container_width=True):
            if not selected_kb or not model_name:
                st.error("请完善左侧配置信息！")
                st.stop()
                
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            try:
                api_base = api_address()
                url = f"{api_base}/chat/innovation_mining"
                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                data = {
                    "kb_name": selected_kb, 
                    "model_name": model_name, 
                    "temperature": temperature,
                    "profession": selected_profession,
                    "user_feedback": "" # 第一次挖掘时意见为空
                }
                
                status_text.markdown("**正在执行创新点挖掘工作...**")
                progress_bar.progress(30)
                
                with st.spinner("请稍等..."):
                    response = requests.post(url, files=files, data=data, timeout=600)
                
                progress_bar.progress(100)
                status_text.empty()
                
                if response.status_code == 200:
                    report = response.json()
                    if "code" in report and report["code"] != 200:
                        st.error(report.get('msg', '未知错误'))
                        st.stop()
                    else:
                        st.session_state.mining_report = report
                        st.session_state.report_file_name = uploaded_file.name
                        # 核心：全新挖掘时清空历史意见
                        st.session_state.mining_feedback_history = []
                else:
                    st.error(f"请求失败: {response.status_code} - {response.text}")
                    
            except Exception as e:
                st.error(f"系统错误: {str(e)}")
            finally:
                progress_bar.empty()

    # ---------------------------------------------------------
    # 结果展示区与历史意见多轮修改功能
    # ---------------------------------------------------------
    if st.session_state.mining_report is not None:
        report = st.session_state.mining_report
        
        st.divider()
        st.subheader("📊 项目核心技术画像")
        with st.container(border=True):
            st.markdown(report.get("technical_profile", report.get("project_summary", "生成画像失败")))

        st.subheader("📊 创新综合评估")
        col_score, col_count = st.columns([1, 1])
        
        with col_score:
            score = report.get("innovation_score", 0)
            st.metric("项目平均创新得分", f"{score} 分 / 5分")
        
        with col_count:
            st.metric("识别创新点", f"{report.get('total_points', 0)} 个")

        st.subheader("🔍 创新点挖掘详情")
        details = report.get("details", [])
        
        for idx, point in enumerate(details):
            point_score = point.get('point_score', 3)
            stars = "⭐" * int(point_score)
            
            with st.expander(f"📌 {point['technical_point']}  [{point.get('tags', '')}]", expanded=True):
                # --- 【修改点：将用户方案改为可编辑模式】 ---
                st.markdown("#### 📝 用户方案")
                
                # 使用 text_area 供用户修改，key 必须唯一（使用索引 idx）
                edited_scheme = st.text_area(
                    "编辑用户方案：",
                    value=point["user_scheme"],
                    height=70,
                    key=f"edit_scheme_{idx}",
                    label_visibility="collapsed" # 隐藏标签使界面更整洁
                )
                
                # 实时同步回 session_state
                # 这样用户点击“下载查新报告”时，获取到的就是修改后的文本
                if edited_scheme != point["user_scheme"]:
                    st.session_state.mining_report["details"][idx]["user_scheme"] = edited_scheme
                # ------------------------------------------
                
                st.markdown("#### 📚 知识库基准")
                kb_text = point.get('kb_reference', '').replace('#', '')
                st.warning(kb_text)
                
                st.markdown("---")
                st.markdown(f"#### 🤖 智能评审结论（评分：{point_score}分 {stars}）")
                st.markdown(point['analysis'])
                
                st.markdown("#### 🔧 优化建议")
                st.success(point.get('optimization', '暂无建议'))
                
                feedback = st.text_area("✍️ 请输入专家评审意见：", key=f"feedback_{idx}")
                point['user_feedback'] = feedback
                
                # --- 【新增：是否加入标签知识库选项】 ---
                add_to_kb = st.radio(
                    "➕ 是否建议将此创新点纳入标签知识库？",
                    ("否", "是"),
                    key=f"add_to_kb_{idx}",
                    horizontal=True # 横向排列，更省空间
                )
                # 实时同步用户的选项到数据结构中
                point['add_to_kb'] = add_to_kb

        # --- 【新增：专家评审总结输入模块】 ---
        # st.divider()
        st.subheader("🏁 专家评审总结")
        
        # 确保数据结构中包含该字段
        if "expert_summary" not in st.session_state.mining_report:
            st.session_state.mining_report["expert_summary"] = ""

        expert_summary = st.text_area(
            "专家评审意见总结：",
            value=st.session_state.mining_report.get("expert_summary", ""),
            height=150,
            # placeholder="请在此处输入专家组对该项目的最终评审意见总结。内容将作为 Excel 最后一列导出...",
            key="expert_summary_input",
            label_visibility="collapsed"
        )

        # 实时同步到 Session State
        if expert_summary != st.session_state.mining_report.get("expert_summary", ""):
            st.session_state.mining_report["expert_summary"] = expert_summary

        # ---------------------------------------------------------
        # Excel 下载逻辑（单 Sheet 结构，最后一列为总结）
        # ---------------------------------------------------------
        df_data = []
        for i, p in enumerate(details):
            row = {
                "技术点": p.get("technical_point", ""),
                "创新标签": p.get("tags", ""),
                "用户方案": p.get("user_scheme", ""),
                "知识库基准": p.get("kb_reference", "").replace('#', ''),
                "评分(1-5)": p.get("point_score", ""),
                "智能评审结论": p.get("analysis", ""),
                "优化建议": p.get("optimization", ""),
                "专家意见": p.get("user_feedback", ""),
                "是否建议纳入知识库": p.get("add_to_kb", "否")
            }
            
            # 【核心修改】：在最后一列插入“专家评审总结”
            # 逻辑：第一行数据（i=0）填入内容，其余行填入空字符串
            row["专家评审总结"] = st.session_state.mining_report.get("expert_summary", "") if i == 0 else ""
            
            df_data.append(row)

        df = pd.DataFrame(df_data)
        output = io.BytesIO()
        # 使用单个 Sheet 导出
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='创新点报告')
            
        excel_data = output.getvalue()

        st.download_button(
            label="📥 下载全部创新点挖掘报告 (Excel)",
            data=excel_data,
            file_name=f"{st.session_state.report_file_name}_创新挖掘报告.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

        st.write("")
        st.info(f"💡 **潜在创新方向**：\n\n{report.get('potential_directions', '无')}")

        # ---------------------------------------------------------
        # 【新增】底部：全局多轮修改意见并重新生成
        # ---------------------------------------------------------
        st.divider()
        st.subheader("🔄 调试并重新智能挖掘")
        with st.expander("点击展开/折叠输入面板", expanded=True):
            
            # 前端可视化展示历史意见
            if st.session_state.mining_feedback_history:
                st.markdown("##### 📜 历史全局修改意见")
                for i, fb in enumerate(st.session_state.mining_feedback_history):
                    st.info(f"**第 {i+1} 次意见**：{fb}")
                st.write("")
            
            new_global_feedback = st.text_area(
                f"请输入您的第 {len(st.session_state.mining_feedback_history) + 1} 次挖掘修改要求：", 
                help="例如：请不要提取关于基础结构的创新点，多关注智能化方面；或画像参数太密集请精简。"
            )
            
            if st.button("结合全部意见重新挖掘", use_container_width=True):
                if uploaded_file is None:
                    st.error("无法找到源文件，请重新上传文档！")
                elif not new_global_feedback.strip():
                    st.warning("意见不能为空！")
                else:
                    with st.spinner("正在重新挖掘，请稍候..."):
                        try:
                            # 构建完整历史记录
                            current_history = st.session_state.mining_feedback_history + [new_global_feedback.strip()]
                            combined_feedback = ""
                            for i, fb in enumerate(current_history):
                                combined_feedback += f"第{i+1}次修改意见：{fb}\n"
                            
                            api_base = api_address()
                            url = f"{api_base}/chat/innovation_mining"
                            files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                            data = {
                                "kb_name": selected_kb, 
                                "model_name": model_name, 
                                "temperature": temperature,
                                "profession": selected_profession,
                                "user_feedback": combined_feedback # 传入拼接好的全部意见
                            }
                            
                            response = requests.post(url, files=files, data=data, timeout=600)
                            
                            # 【极其严谨的响应处理机制】
                            if response.status_code == 200:
                                try:
                                    res_data = response.json()
                                    # 【核心修复】：判断如果包含 code 且不等于 200 才是报错；否则（没有 code 字段）就是成功返回了报告数据！
                                    if "code" in res_data and res_data.get("code") != 200:
                                        # 后端业务报错（如大模型输出格式乱套了）
                                        error_msg = res_data.get('msg', '未知解析错误')
                                        st.error(f"重新生成失败（后端返回）：{error_msg}")
                                    else:
                                        # 成功：更新 session_state 并刷新页面
                                        st.session_state.mining_report = res_data
                                        st.session_state.mining_feedback_history = current_history
                                        st.rerun()
                                except Exception as json_err:
                                    # 返回的根本不是 JSON
                                    st.error(f"前端解析后端响应失败: {json_err}。服务器返回内容: {response.text[:200]}")
                            else:
                                # 网络或服务器崩溃级别的错误（如 500, 502）
                                st.error(f"接口请求失败，状态码：{response.status_code}。报错详情：{response.text[:200]}")
                                
                        except Exception as e:
                            # 捕获前端代码自身的崩溃
                            st.error(f"前端系统异常：{str(e)}")
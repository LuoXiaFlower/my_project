import streamlit as st
import requests
from chatchat.webui_pages.utils import ApiRequest
from chatchat.server.utils import api_address, get_config_models, get_config_platforms, get_default_llm

def innovation_guidance_page(api: ApiRequest, is_lite: bool = False):
    st.title("可行性研究报告摘要创新点方向引导")
    
    # ---------------------------------------------------------
    # 初始化 Session State 保护生成结果不因页面刷新而丢失
    # ---------------------------------------------------------
    if "guidance_report" not in st.session_state:
        st.session_state.guidance_report = None
        
    # 【新增】初始化“历史修改意见”列表
    if "feedback_history" not in st.session_state:
        st.session_state.feedback_history = []

    # --- 侧边栏：模型与知识库配置 ---
    with st.sidebar:
        st.header("⚙️ 引擎配置")
        
        kb_list = [x["kb_name"] for x in api.list_knowledge_bases()]
        selected_kb = st.selectbox(
            "关联研发知识库：",
            kb_list,
            index=0 if kb_list else None,
            help="选择用于匹配专业背景知识的知识库"
        )
        
        st.divider()
        st.subheader("🧠 模型引擎")
        
        platforms = ["所有"] + list(get_config_platforms())
        selected_platform = st.selectbox("模型平台", platforms, index=0, key="guidance_platform_select")
        
        llm_models = list(get_config_models(model_type="llm", platform_name=None if selected_platform == "所有" else selected_platform))
        default_model = get_default_llm()
        default_index = llm_models.index(default_model) if default_model in llm_models else 0
        
        model_name = st.selectbox(
            "推理模型 (LLM)：",
            llm_models,
            index=default_index,
            help="推荐使用千问等逻辑能力较强的模型"
        )
        
        temperature = st.slider("创新发散度 (Temperature)", 0.0, 1.0, 0.7, key="guidance_temp")

    # --- 主区域：表单输入 ---
    professions = [ 
        "电气一次专业", 
        "电气二次专业", 
        "土建专业",
        "线路专业", 
        "通信专业"
    ]
    selected_profession = st.selectbox("请选择项目所属专业类别：", professions)
    
    summary_input = st.text_area(
        "请输入工程可研报告的摘要（包含工程规模、建设背景、主要技术方案等）：", 
        height=200,
        placeholder="例如：本项目为新建110kV变电站工程，主要面临重冰区和软弱地基等复杂环境挑战..."
    )

    # 首次生成的按钮
    if st.button("生成撰写方向引导", type="primary", use_container_width=True):
        if not summary_input.strip():
            st.warning("摘要内容不能为空，请输入可研报告摘要！")
            st.stop()
        if not selected_kb:
            st.error("请先在左侧选择关联的研发知识库！")
            st.stop()
        if not model_name:
            st.error("请先在左侧选择推理模型！")
            st.stop()
            
        with st.spinner("正在匹配专业知识库并生成引导建议，请稍候..."):
            try:
                api_base = api_address()
                url = f"{api_base}/chat/innovation_guidance"
                
                payload = {
                    "summary": summary_input,
                    "profession": selected_profession,
                    "kb_name": selected_kb,
                    "user_feedback": "", # 第一次生成时为空
                    "model_name": model_name,
                    "temperature": temperature
                }
                
                response = requests.post(url, json=payload, timeout=300)
                if response.status_code == 200:
                    res_json = response.json()
                    if res_json.get("code") == 200:
                        # 成功生成后，将结果存入 session_state
                        st.session_state.guidance_report = res_json.get("data", {})
                        # 【核心修改】如果是全新生成，务必清空之前的历史意见
                        st.session_state.feedback_history = []
                    else:
                        st.error(f"生成失败：{res_json.get('msg', '未知错误')}")
                else:
                    st.error(f"接口请求失败，状态码：{response.status_code}")
            except Exception as e:
                st.error(f"系统错误：{str(e)}")

    # ---------------------------------------------------------
    # 结果渲染区与多轮修改功能（依托 Session State）
    # ---------------------------------------------------------
    if st.session_state.guidance_report:
        report_data = st.session_state.guidance_report
        
        st.success("✅ 引导建议已生成！")
        st.divider()
        st.subheader("🎯 创新点撰写方向引导报告")
        
        # 兼容处理
        if isinstance(report_data, str):
            st.markdown(report_data)
        else:
            directions = report_data.get("directions", [])
            summary_text = report_data.get("summary", "")
            
            for idx, item in enumerate(directions):
                with st.container(border=True):
                    st.markdown(f"#### 💡 方向 {idx+1}：{item.get('title', '未命名创新点')}")
                    st.info(f"**技术背景与必要性**：\n\n{item.get('background', '')}")
                    st.success(f"**具体撰写要点**：\n\n{item.get('key_points', '')}")
            
            st.divider()
            st.subheader("📝 撰写建议总结")
            st.warning(summary_text)

        # ---------------------------------------------------------
        # 底部：历史意见展示与多轮迭代重新生成
        # ---------------------------------------------------------
        st.divider()

        st.subheader("✍️ 提供修改意见并重新生成")
        # 【修改 1】去掉了之前的两列布局和清空按钮
        with st.expander("点击展开/折叠输入面板", expanded=True):
            
            # 【修改 2】前端可视化：展示所有历史修改意见
            if st.session_state.feedback_history:
                st.markdown("##### 📜 历史修改意见")
                for i, fb in enumerate(st.session_state.feedback_history):
                    st.info(f"**第 {i+1} 次意见**：{fb}")
                st.write("") # 加个空行提升美观度
            
            # 【修改 3】输入框动态显示当前是第几次意见
            new_feedback = st.text_area(
                f"请输入您的第 {len(st.session_state.feedback_history) + 1} 次修改要求：", 
                help="例如：请补充关于数字化监测的内容，减少传统结构说明。"
            )
            
            if st.button("结合全部意见重新生成", use_container_width=True):
                if not new_feedback.strip():
                    st.warning("意见不能为空！")
                else:
                    with st.spinner("正在重新生成摘要引导建议，请稍候..."):
                        try:
                            # 1. 构建本次请求的完整历史列表（旧意见 + 新意见）
                            current_history = st.session_state.feedback_history + [new_feedback.strip()]
                            
                            # 2. 将所有历史意见拼成一段清晰的文本，喂给大模型
                            combined_feedback = ""
                            for i, fb in enumerate(current_history):
                                combined_feedback += f"第{i+1}次修改意见：{fb}\n"
                            
                            api_base = api_address()
                            url = f"{api_base}/chat/innovation_guidance"
                            payload = {
                                "summary": summary_input,
                                "profession": selected_profession,
                                "kb_name": selected_kb,
                                "user_feedback": combined_feedback, # 传入拼接好的全部意见
                                "model_name": model_name,
                                "temperature": temperature
                            }
                            response = requests.post(url, json=payload, timeout=300)
                            
                            if response.status_code == 200 and response.json().get("code") == 200:
                                # 3. 成功后，更新状态：覆盖报告，并将新意见真正写入历史库
                                st.session_state.guidance_report = response.json().get("data", {})
                                st.session_state.feedback_history = current_history
                                st.rerun() # 立即刷新页面更新 UI
                            else:
                                st.error("重新生成失败！")
                        except Exception as e:
                            st.error(f"系统错误：{str(e)}")
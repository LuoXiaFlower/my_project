import sys

import streamlit as st
import streamlit_antd_components as sac

from chatchat import __version__
from chatchat.server.utils import api_address
from chatchat.webui_pages.dialogue.dialogue import  dialogue_page
from chatchat.webui_pages.kb_chat import kb_chat
from chatchat.webui_pages.knowledge_base.knowledge_base import knowledge_base_page
from chatchat.webui_pages.utils import *

# --- [新增 1/3] 引入新页面 ---
from chatchat.webui_pages.innovation.innovation import innovation_mining_page 
# ---------------------------
# 找到引入 innovation_mining_page 的地方，在旁边加上：
from chatchat.webui_pages.innovation.guidance import innovation_guidance_page

api = ApiRequest(base_url=api_address())

if __name__ == "__main__":
    is_lite = "lite" in sys.argv  # TODO: remove lite mode

    st.set_page_config(
        "Innovation Point Discovery Project",
        get_img_base64("zjq_pic2.png"),
        initial_sidebar_state="expanded",
        menu_items={
            "Get Help": "https://github.com/chatchat-space/Langchain-Chatchat",
            "Report a bug": "https://github.com/chatchat-space/Langchain-Chatchat/issues",
            "About": f"""欢迎使用 Langchain-Chatchat WebUI {__version__}！""",
        },
        layout="centered",
    )

    # use the following code to set the app to wide mode and the html markdown to increase the sidebar width
    st.markdown(
        """
        <style>
        [data-testid="stSidebarUserContent"] {
            padding-top: 20px;
        }
        .block-container {
            padding-top: 25px;
        }
        [data-testid="stBottomBlockContainer"] {
            padding-bottom: 20px;
        }
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.image(
            get_img_base64("zjq_pic3.jpg"), use_column_width=True
        )
        # st.caption(
        #     f"""<p align="right">当前版本：{__version__}</p>""",
        #     unsafe_allow_html=True,
        # )
        
        # st.markdown("""
        # # 🚀 创新型设备项目
        # ### 智能挖掘系统
        # """, unsafe_allow_html=True)
        # st.divider()

        selected_page = sac.menu(
            [
                # sac.MenuItem("多功能对话", icon="chat"),

                # --- [新增 2/3] 添加侧边栏菜单 ---
                sac.MenuItem("可研创新点智能挖掘", icon="lightbulb"),
                # -------------------------------
                sac.MenuItem("摘要创新点方向引导", icon="compass"),
                
                # sac.MenuItem("RAG 对话", icon="database"),
                sac.MenuItem("知识库管理", icon="hdd-stack"),
                
            ],
            key="selected_page",
            open_index=0,
        )

        sac.divider()

    if selected_page == "知识库管理":
        knowledge_base_page(api=api, is_lite=is_lite)
    elif selected_page == "RAG 对话":
        kb_chat(api=api)
        
    # --- [新增 3/3] 添加页面跳转 ---
    elif selected_page == "可研创新点智能挖掘":
        innovation_mining_page(api=api)
    elif selected_page == "摘要创新点方向引导":
        innovation_guidance_page(api=api)
    # -----------------------------
    
    else:
        dialogue_page(api=api, is_lite=is_lite)

import os
import time
from typing import Dict, Literal, Tuple, List
import re

import pandas as pd
import streamlit as st
import streamlit_antd_components as sac
from st_aggrid import AgGrid, JsCode
from st_aggrid.grid_options_builder import GridOptionsBuilder
from streamlit_antd_components.utils import ParseItems

from chatchat.settings import Settings
from chatchat.server.knowledge_base.kb_service.base import (
    get_kb_details,
    get_kb_file_details,
)
from chatchat.server.knowledge_base.utils import LOADER_DICT, get_file_path
from chatchat.server.utils import get_config_models, get_default_embedding

from chatchat.webui_pages.utils import *

# AgGrid 对号错号渲染器
cell_renderer = JsCode(
    """function(params) {if(params.value==true){return '✓'}else{return '×'}}"""
)

def config_aggrid(
    df: pd.DataFrame,
    columns: Dict[Tuple[str, str], Dict] = {},
    selection_mode: Literal["single", "multiple", "disabled"] = "single",
    use_checkbox: bool = False,
) -> GridOptionsBuilder:
    gb = GridOptionsBuilder.from_dataframe(df)
    gb.configure_column("No", width=40)
    for (col, header), kw in columns.items():
        gb.configure_column(col, header, wrapHeaderText=True, **kw)
    gb.configure_selection(
        selection_mode=selection_mode,
        use_checkbox=use_checkbox,
        # pre_selected_rows=st.session_state.get("selected_rows", [0]),
        pre_selected_rows=[0]
    )
    gb.configure_pagination(
        enabled=True, paginationAutoPageSize=False, paginationPageSize=10
    )
    # gb.configure_grid_options(rowHeight=28)
    return gb

def file_exists(kb: str, selected_rows: List) -> Tuple[str, str]:
    """检查文件是否存在并返回名称与路径"""
    if selected_rows:
        file_name = selected_rows[0]["file_name"]
        file_path = get_file_path(kb, file_name)
        if os.path.isfile(file_path):
            return file_name, file_path
    return "", ""

def knowledge_base_page(api: ApiRequest, is_lite: bool = None):
    try:
        kb_list = {x["kb_name"]: x for x in get_kb_details()}
    except Exception as e:
        st.error(
            "获取知识库信息错误，请检查是否已按照 `README.md` 中 `4 知识库初始化与迁移` 步骤完成初始化或迁移，或是否为数据库连接错误。"
        )
        st.stop()
    kb_names = list(kb_list.keys())

    # Session State 初始化
    if "kb_page_mode" not in st.session_state:
        st.session_state.kb_page_mode = "manage" # 'manage' 或 'create'
    if "show_add_files" not in st.session_state:
        st.session_state.show_add_files = False
    if "kb_node_action" not in st.session_state:
        st.session_state.kb_node_action = None
    if "selected_kb_info" not in st.session_state:
        st.session_state["selected_kb_info"] = ""

    # ===================================================================
    # 左侧侧边栏：知识库全局导航 (选择与新建)
    # ===================================================================
    with st.sidebar:
        st.title("📚 知识库配置")
        
        selected_kb = None
        if kb_names:
            # 默认选择第一个知识库
            selected_kb = st.selectbox(
                "选择现有的知识库：",
                kb_names,
                index=0,
                key="selected_kb_sidebar"
            )
            # 切换知识库时自动收起上传面板并切回管理模式
            if st.session_state.get("last_kb") != selected_kb:
                st.session_state.kb_page_mode = "manage"
                st.session_state.show_add_files = False
                st.session_state.last_kb = selected_kb
                st.session_state["selected_kb_info"] = kb_list[selected_kb]["kb_info"]
        else:
            st.warning("暂无知识库")

        # st.divider()
        if st.button("➕ 新建知识库", use_container_width=True, type="primary" if st.session_state.kb_page_mode == "create" else "secondary"):
            st.session_state.kb_page_mode = "create"


    # ===================================================================
    # 主页面逻辑：新建知识库模式 (全功能保留)
    # ===================================================================
    if st.session_state.kb_page_mode == "create":
        st.title("新建知识库")
        with st.form("新建知识库"):
            kb_name = st.text_input(
                "新建知识库名称",
                placeholder="新知识库名称，不支持中文命名",
                key="kb_name",
            )
            kb_info = st.text_input(
                "知识库简介",
                placeholder="知识库简介，方便Agent查找",
                key="kb_info",
            )

            col0, _ = st.columns([3, 1])

            vs_types = list(Settings.kb_settings.kbs_config.keys())
            vs_type = col0.selectbox(
                "向量库类型",
                vs_types,
                index=vs_types.index(Settings.kb_settings.DEFAULT_VS_TYPE),
                key="vs_type",
            )

            col1, _ = st.columns([3, 1])
            with col1:
                embed_models = list(get_config_models(model_type="embed"))
                index = 0
                if get_default_embedding() in embed_models:
                    index = embed_models.index(get_default_embedding())
                embed_model = st.selectbox("Embeddings模型", embed_models, index)

            submit_create_kb = st.form_submit_button("新建", use_container_width=True)

        if submit_create_kb:
            if not kb_name or not kb_name.strip():
                st.error(f"知识库名称不能为空！")
            elif kb_name in kb_list:
                st.error(f"名为 {kb_name} 的知识库已经存在！")
            elif embed_model is None:
                st.error(f"请选择Embedding模型！")
            else:
                ret = api.create_knowledge_base(
                    knowledge_base_name=kb_name,
                    vector_store_type=vs_type,
                    embed_model=embed_model,
                )
                st.toast(ret.get("msg", " "))
                st.session_state["selected_kb_name"] = kb_name
                st.session_state["selected_kb_info"] = kb_info
                st.session_state.kb_page_mode = "manage"
                st.rerun()

        st.divider()
        if st.button("⬅️ 返回管理页面"):
            st.session_state.kb_page_mode = "manage"
            st.rerun()

    # ===================================================================
    # 主页面逻辑：管理模式
    # ===================================================================
    elif st.session_state.kb_page_mode == "manage" and selected_kb:
        kb = selected_kb
        st.session_state["selected_kb_info"] = kb_list[kb]["kb_info"]
        st.title(f"知识库管理：`{kb}`")

        # 提取全局配置，用于后续向量库重建和文件上传
        chunk_size = Settings.kb_settings.CHUNK_SIZE
        chunk_overlap = Settings.kb_settings.OVERLAP_SIZE
        zh_title_enhance = Settings.kb_settings.ZH_TITLE_ENHANCE

        # --- 顶部三个核心操作按钮 (全功能保留) ---
        col1, col2, col3 = st.columns(3)
        
        if col1.button("📤 添加文件到知识库", use_container_width=True):
            st.session_state.show_add_files = not st.session_state.show_add_files
            st.rerun()
            
        if col2.button("🔄 依据源文件重建向量库", help="无需上传文件，通过其它方式将文档拷贝到对应知识库content目录下，点击本按钮即可重建知识库。", use_container_width=True):
            with st.spinner("向量库重构中，请耐心等待，勿刷新或关闭页面。"):
                empty = st.empty()
                empty.progress(0.0, "")
                for d in api.recreate_vector_store(
                    kb,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    zh_title_enhance=zh_title_enhance,
                ):
                    if msg := check_error_msg(d):
                        st.toast(msg)
                    else:
                        empty.progress(d["finished"] / d["total"], d["msg"])
                st.rerun()
                
        if col3.button("🗑️ 删除知识库", use_container_width=True):
            ret = api.delete_knowledge_base(kb)
            st.toast(ret.get("msg", " "))
            time.sleep(1)
            st.rerun()

        # --- 动态上传面板 (全功能保留) ---
        if st.session_state.show_add_files:
            with st.container(border=True):
                # st.markdown("##### 📥 上传知识文件与配置")

                files = st.file_uploader(
                    "上传知识文件：",
                    [i for ls in LOADER_DICT.values() for i in ls],
                    accept_multiple_files=True,
                )
                
                kb_info = st.text_area(
                    "知识库介绍:",
                    value=st.session_state["selected_kb_info"],
                    max_chars=None,
                    key="kb_info_manage",
                )
                if kb_info != st.session_state["selected_kb_info"]:
                    st.session_state["selected_kb_info"] = kb_info
                    api.update_kb_info(kb, kb_info)

                
                
                with st.expander("文件处理配置", expanded=True):
                    conf_cols = st.columns(3)
                    chunk_size = conf_cols[0].number_input("单段文本最大长度：", 1, 1000, Settings.kb_settings.CHUNK_SIZE)
                    chunk_overlap = conf_cols[1].number_input("相邻文本重合长度：", 0, chunk_size, Settings.kb_settings.OVERLAP_SIZE)
                    conf_cols[2].write("")
                    conf_cols[2].write("")
                    zh_title_enhance = conf_cols[2].checkbox("开启中文标题加强", Settings.kb_settings.ZH_TITLE_ENHANCE)
                    
                if st.button("添加文件到知识库", type="primary", disabled=len(files) == 0):
                    ret = api.upload_kb_docs(
                        files,
                        knowledge_base_name=kb,
                        override=True,
                        chunk_size=chunk_size,
                        chunk_overlap=chunk_overlap,
                        zh_title_enhance=zh_title_enhance,
                    )
                    if msg := check_success_msg(ret):
                        st.toast(msg, icon="✔")
                    elif msg := check_error_msg(ret):
                        st.toast(msg, icon="✖")

        st.divider()

        # --- 知识库中已有文件 (全功能保留 AgGrid) ---
        st.subheader(f"知识库 `{kb}` 中已有文件")
        st.info("知识库中包含源文件与向量库，请从下表中选择文件后操作")
        
        doc_details_raw = get_kb_file_details(kb)
        doc_details = pd.DataFrame(doc_details_raw)
        selected_rows = []
        
        if not len(doc_details):
            st.warning(f"知识库 `{kb}` 中暂无文件")
        else:
            doc_details.drop(columns=["kb_name"], inplace=True)
            doc_details = doc_details[
                [
                    "No",
                    "file_name",
                    "document_loader",
                    "text_splitter",
                    "docs_count",
                    "in_folder",
                    "in_db",
                ]
            ]
            doc_details["in_folder"] = doc_details["in_folder"].replace(True, "✓").replace(False, "×")
            doc_details["in_db"] = doc_details["in_db"].replace(True, "✓").replace(False, "×")
            
            gb = config_aggrid(
                doc_details,
                {
                    ("No", "序号"): {},
                    ("file_name", "文档名称"): {},
                    ("document_loader", "文档加载器"): {},
                    ("docs_count", "文档数量"): {},
                    ("text_splitter", "分词器"): {},
                    ("in_folder", "源文件"): {},
                    ("in_db", "向量库"): {},
                },
                "multiple",
            )

            grid_height = min(200 + len(doc_details) * 35, 500)

            doc_grid = AgGrid(
                doc_details,
                gb.build(),
                height=grid_height,  # 【核心修改点】：传入动态计算的高度
                columns_auto_size_mode="FIT_CONTENTS",
                theme="alpine",
                custom_css={"#gridToolBar": {"display": "none"}},
                allow_unsafe_jscode=True,
                enable_enterprise_modules=False,
                key=f"kb_file_grid_{kb}"
            )
            # doc_grid = AgGrid(
            #     doc_details,
            #     gb.build(),
            #     columns_auto_size_mode="FIT_CONTENTS",
            #     theme="alpine",
            #     custom_css={"#gridToolBar": {"display": "none"}},
            #     allow_unsafe_jscode=True,
            #     enable_enterprise_modules=False,
            #     # 【修改点 2】：增加固定的 key，绑定知识库名称，防止顶层 UI 布局变化导致组件被异常重载销毁
            #     key=f"kb_file_grid_{kb}"
            # )

            # 【修改点 3】：增强兼容性解析，防止某些情况下返回的是 List 导致后续的 to_dict() 报错崩溃
            selected_rows = doc_grid.get("selected_rows")
            
            # 【核心修改点 2】：双保险兜底。如果用户取消了所有勾选，或者刚进页面前端还没来得及传回选中数据，
            # 系统在后台也会强制把第一行的文件数据作为默认操作对象。
            if selected_rows is None or len(selected_rows) == 0:
                if not doc_details.empty:
                    selected_rows = [doc_details.iloc[0].to_dict()]
                else:
                    selected_rows = []
            elif isinstance(selected_rows, pd.DataFrame):
                selected_rows = selected_rows.to_dict("records")
            # 如果 isinstance(selected_rows, list) 则直接原样使用，无需额外处理

            grid_cols = st.columns(4)
            file_name, file_path = file_exists(kb, selected_rows)
            
            if file_path:
                with open(file_path, "rb") as fp:
                    grid_cols[0].download_button(
                        "下载选中文档",
                        fp,
                        file_name=file_name,
                        use_container_width=True,
                    )
            else:
                grid_cols[0].download_button("下载选中文档", "", disabled=True, use_container_width=True)

            if grid_cols[1].button(
                "重新添加至向量库" if selected_rows and (pd.DataFrame(selected_rows)["in_db"]).any() else "添加至向量库",
                disabled=not file_exists(kb, selected_rows)[0],
                use_container_width=True,
            ):
                file_names = [row["file_name"] for row in selected_rows]
                api.update_kb_docs(
                    kb,
                    file_names=file_names,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    zh_title_enhance=zh_title_enhance,
                )
                st.rerun()

            if grid_cols[2].button(
                "从向量库删除",
                disabled=not (selected_rows and selected_rows[0]["in_db"]),
                use_container_width=True,
            ):
                file_names = [row["file_name"] for row in selected_rows]
                api.delete_kb_docs(kb, file_names=file_names)
                st.rerun()

            if grid_cols[3].button(
                "从知识库中删除",
                type="primary",
                use_container_width=True,
                disabled=not selected_rows
            ):
                file_names = [row["file_name"] for row in selected_rows]
                api.delete_kb_docs(kb, file_names=file_names, delete_content=True)
                st.rerun()

        # ===================================================================
        # 结构化知识管理核心模块 (解析、展示、增删改)
        # ===================================================================
        if selected_rows and selected_rows[0]["file_name"].endswith((".md", ".txt")):
            target_file = selected_rows[0]["file_name"]
            _, file_path = file_exists(kb, selected_rows)
            
            if file_path:
                tags = []
                tree = {}
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                        
                    path_stack = [] 
                    for line in lines:
                        match = re.match(r'^(#{2,6})\s+(.*)', line)
                        if match:
                            level = len(match.group(1))
                            title = match.group(2).strip()
                            tags.append((level, title))
                            
                            idx = level - 2
                            path_stack = path_stack[:idx]
                            curr = tree
                            for p in path_stack:
                                curr = curr[p]
                                
                            if title not in curr:
                                curr[title] = {}
                            path_stack.append(title)
                except Exception as e:
                    st.error(f"读取或解析文件失败: {str(e)}")
                    lines = []

                # --- 当前文档知识标签树 ---
                st.divider()
                st.subheader(f"当前文档`{target_file}`知识标签树：")
                with st.expander("展开查看知识标签树", expanded=True):
                    if not tree:
                        st.info("当前文档尚未包含任何规范的层级标题（如 ## 标题）结构。")
                    else:
                        tab_drill, tab_full = st.tabs(["逐级查看", "全景导图"])
                        
                        with tab_drill:
                            # st.info("请点击下方横向选项，逐级深入探索知识树：")
                            current_view_tree = tree
                            view_level = 1
                            view_path = []
                            
                            while current_view_tree:
                                options = list(current_view_tree.keys())
                                choice = st.radio(f"**第 {view_level} 级**：", options=options, horizontal=True, key=f"view_rad_{view_level}_{target_file}")
                                view_path.append(choice)
                                current_view_tree = current_view_tree[choice]
                                
                                if current_view_tree:
                                    # st.markdown("<div style='color: gray; font-size: 14px;'>&nbsp;&nbsp;&nbsp;↳ 展开下级：</div>", unsafe_allow_html=True)
                                    pass
                                else:
                                    # st.markdown(f"🚩 **当前选中节点**：`{ ' > '.join(view_path) }`")
                                    search_start = 0
                                    search_end = len(lines)
                                    heading_idx = -1
                                    
                                    for lvl, name in enumerate(view_path, start=2):
                                        prefix = "#" * lvl + " "
                                        for i in range(search_start, search_end):
                                            if lines[i].startswith(prefix) and lines[i][len(prefix):].strip() == name:
                                                heading_idx = i
                                                search_start = i + 1
                                                search_end = len(lines)
                                                pattern = re.compile(r'^#{1,' + str(lvl) + r'}\s')
                                                for j in range(i + 1, len(lines)):
                                                    if pattern.match(lines[j]):
                                                        search_end = j
                                                        break
                                                break
                                                
                                    if heading_idx != -1:
                                        content_start = heading_idx + 1
                                        content_end = len(lines)
                                        for j in range(content_start, len(lines)):
                                            if lines[j].startswith('#'):
                                                content_end = j
                                                break
                                                
                                        node_content = "".join(lines[content_start:content_end]).strip()
                                        if node_content:
                                            with st.container(border=True):
                                                st.markdown(node_content)
                                        else:
                                            st.warning("该节点下暂无具体的正文描述。")
                                    break
                                view_level += 1

                        with tab_full:
                            with st.container(height=350):
                                min_level = min([t[0] for t in tags]) if tags else 0
                                md_lines = []
                                for lvl, title in tags:
                                    indent = "    " * (lvl - min_level)
                                    md_lines.append(f"{indent}- **{title}**")
                                st.markdown("\n".join(md_lines))

                # --- 结构化知识节点管理 (横向三按钮) ---
                st.divider()
                st.subheader("结构化知识节点管理")
                
                # 定义状态切换的回调函数，确保状态在 UI 渲染前更新
                def update_node_action(action):
                    st.session_state.kb_node_action = action

                col_app, col_mod, col_del = st.columns(3)
                
                col_app.button(
                    "➕ 追加知识节点", 
                    use_container_width=True,
                    type="primary" if st.session_state.kb_node_action == "append" else "secondary",
                    on_click=update_node_action,
                    args=("append",)
                )
                col_mod.button(
                    "✏️ 修改节点内容", 
                    use_container_width=True,
                    type="primary" if st.session_state.kb_node_action == "modify" else "secondary",
                    on_click=update_node_action,
                    args=("modify",)
                )
                col_del.button(
                    "🗑️ 删除知识节点", 
                    use_container_width=True,
                    type="primary" if st.session_state.kb_node_action == "delete" else "secondary",
                    on_click=update_node_action,
                    args=("delete",)
                )

                with st.container(border=True):
                    # ==================== 面板 A：追加知识 ====================
                    if st.session_state.kb_node_action == "append":
                        # st.markdown("##### 💡 在线结构化知识追加")
                        # st.info("系统已自动分析上方标签树。请逐级选择目标节点，支持无限层级联动和动态新增。")
                        
                        selected_path = []
                        current_tree = tree
                        level = 2
                        stop_drilling = False
                        is_complete = False
                        
                        while not stop_drilling:
                            is_root = (level == 2)
                            options = list(current_tree.keys())
                            
                            add_new_opt = "➕ 新增子节点" if not is_root else "➕ 新增一级专业节点"
                            append_here_opt = "✅ 结束选择，直接在此节点下追加内容"
                            
                            choices = options + [add_new_opt]
                            if not is_root: choices.append(append_here_opt)
                                
                            choice = st.selectbox(f"【第 {level-1} 级】节点选择：", choices, key=f"dyn_sel_{level}")
                            
                            if choice == add_new_opt:
                                new_node = st.text_input(f"请输入新的【第 {level-1} 级】节点名称：", key=f"dyn_inp_{level}")
                                if new_node:
                                    selected_path.append((level, new_node.strip()))
                                    is_complete = True
                                stop_drilling = True
                            elif choice == append_here_opt:
                                is_complete = True
                                stop_drilling = True
                            else:
                                selected_path.append((level, choice))
                                current_tree = current_tree[choice]
                                level += 1
                                    
                        innovation_desc = st.text_area("详细技术描述（包含具体参数、原理等）：", height=150, key="dyn_desc")
                        
                        if st.button("确认追加知识", type="primary"):
                            if not is_complete:
                                st.error("请完善节点层级选择或输入新节点名称！")
                            elif not innovation_desc.strip():
                                st.error("详细技术描述不能为空！")
                            else:
                                try:
                                    search_start = 0
                                    search_end = len(lines)
                                    missing_nodes = []

                                    for idx, (lvl, name) in enumerate(selected_path):
                                        prefix = "#" * lvl + " "
                                        found = False
                                        for i in range(search_start, search_end):
                                            if lines[i].startswith(prefix) and lines[i][len(prefix):].strip() == name:
                                                found = True
                                                search_start = i + 1
                                                search_end = len(lines)
                                                pattern = re.compile(r'^#{1,' + str(lvl) + r'}\s')
                                                for j in range(i + 1, len(lines)):
                                                    if pattern.match(lines[j]):
                                                        search_end = j
                                                        break
                                                break
                                                
                                        if not found:
                                            missing_nodes = selected_path[idx:]
                                            break
                                            
                                    insert_lines = ["\n"]
                                    for lvl, name in missing_nodes:
                                        insert_lines.append("#" * lvl + " " + name + "\n\n")
                                    insert_lines.append("- " + innovation_desc.strip() + "\n\n")
                                    
                                    lines = lines[:search_end] + insert_lines + lines[search_end:]
                                    
                                    with open(file_path, "w", encoding="utf-8") as f:
                                        f.writelines(lines)
                                    
                                    with st.spinner("正在将新知识同步切分至向量库，请稍候..."):
                                        api.update_kb_docs(kb, file_names=[target_file], chunk_size=chunk_size, chunk_overlap=chunk_overlap, zh_title_enhance=zh_title_enhance)
                                    st.success(f"✅ 知识已成功追加至 `{target_file}` 的匹配节点下！")
                                    for k in list(st.session_state.keys()):
                                        if k.startswith("dyn_"): del st.session_state[k]
                                    time.sleep(1.5); st.rerun()
                                except Exception as e:
                                    st.error(f"写入文件失败: {e}")

                    # ==================== 面板 B：修改知识 ====================
                    elif st.session_state.kb_node_action == "modify":
                        # st.markdown("##### ✏️ 在线修改节点内容")
                        # st.info("系统会自动读取末端节点下的现有正文文本，您可以在此基础上进行修改。")
                        
                        if not tree:
                            st.info("当前文档没有可修改的规范层级节点。")
                        else:
                            mod_path = []
                            current_mod_tree = tree
                            level = 2
                            stop_mod_drilling = False
                            target_to_modify = None

                            while not stop_mod_drilling:
                                options = list(current_mod_tree.keys())
                                choice = st.selectbox(f"【第 {level-1} 级】节点选择：", options, key=f"mod_sel_{level}")
                                mod_path.append((level, choice))
                                current_mod_tree = current_mod_tree[choice]
                                
                                if not current_mod_tree: 
                                    # st.info(f"「{choice}」已是末端子节点，自动确认为修改目标。")
                                    target_to_modify = list(mod_path)
                                    stop_mod_drilling = True
                                else:
                                    level += 1
                            
                            if target_to_modify:
                                search_start = 0
                                search_end = len(lines)
                                heading_idx = -1
                                
                                for lvl, name in target_to_modify:
                                    prefix = "#" * lvl + " "
                                    for i in range(search_start, search_end):
                                        if lines[i].startswith(prefix) and lines[i][len(prefix):].strip() == name:
                                            heading_idx = i
                                            search_start = i + 1
                                            search_end = len(lines)
                                            pattern = re.compile(r'^#{1,' + str(lvl) + r'}\s')
                                            for j in range(i + 1, len(lines)):
                                                if pattern.match(lines[j]):
                                                    search_end = j
                                                    break
                                            break
                                            
                                if heading_idx != -1:
                                    content_start = heading_idx + 1
                                    content_end = len(lines)
                                    for j in range(content_start, len(lines)):
                                        if lines[j].startswith('#'):
                                            content_end = j
                                            break
                                            
                                    original_text = "".join(lines[content_start:content_end]).strip()
                                    st.divider()
                                    target_name = target_to_modify[-1][1]
                                    breadcrumb = ' > '.join([n for _, n in target_to_modify])
                                    # st.markdown(f"**📝 当前修改节点路径：** `{breadcrumb}`")
                                    
                                    new_content = st.text_area(f"编辑「{target_name}」的内容：", value=original_text, height=200, key="mod_content")
                                    
                                    if st.button(f"确认修改知识", type="primary"):
                                        try:
                                            insert_lines = [new_content.strip() + "\n\n"] if new_content.strip() else ["\n\n"]
                                            new_lines = lines[:content_start] + insert_lines + lines[content_end:]
                                            
                                            with open(file_path, "w", encoding="utf-8") as f:
                                                f.writelines(new_lines)
                                            with st.spinner("正在同步修改向量库中的对应数据，请稍候..."):
                                                api.update_kb_docs(kb, file_names=[target_file], chunk_size=chunk_size, chunk_overlap=chunk_overlap, zh_title_enhance=zh_title_enhance)
                                            st.success(f"✅ 节点「{target_name}」内容已成功修改！")
                                            for k in list(st.session_state.keys()):
                                                if k.startswith("mod_sel_") or k.startswith("mod_content"): del st.session_state[k]
                                            time.sleep(1.5); st.rerun()
                                        except Exception as e:
                                            st.error(f"修改节点失败: {str(e)}")

                    # ==================== 面板 C：删除知识 ====================
                    elif st.session_state.kb_node_action == "delete":
                        # st.markdown("##### 🗑️ 在线删除结构化知识节点")
                        st.warning("⚠️ 注意：删除某个节点将连同其下属的**所有子节点和文本描述**一并彻底删除！操作不可逆。")
                        
                        if not tree:
                            st.info("当前文档没有可删除的规范层级节点。")
                        else:
                            del_path = []
                            current_del_tree = tree
                            level = 2
                            stop_del_drilling = False
                            target_to_delete = None

                            while not stop_del_drilling:
                                is_root = (level == 2)
                                options = list(current_del_tree.keys())
                                choices = options.copy()
                                
                                if not is_root:
                                    parent_name = del_path[-1][1]
                                    delete_here_opt = f"🗑️ 结束选择，彻底删除「{parent_name}」及其所有下属内容"
                                    choices.append(delete_here_opt)

                                choice = st.selectbox(f"【第 {level-1} 级】节点选择：", choices, key=f"del_sel_{level}")

                                if not is_root and choice == delete_here_opt:
                                    target_to_delete = parent_name
                                    stop_del_drilling = True
                                else:
                                    del_path.append((level, choice))
                                    current_del_tree = current_del_tree[choice]
                                    if not current_del_tree: 
                                        # st.info(f"「{choice}」已是末端节点，自动确认为彻底删除目标。")
                                        target_to_delete = choice
                                        stop_del_drilling = True
                                    else:
                                        level += 1
                            
                            if target_to_delete:
                                st.divider()
                                if st.button(f"确认删除知识", type="primary"):
                                    try:
                                        search_start = 0
                                        search_end = len(lines)

                                        for lvl, name in del_path:
                                            prefix = "#" * lvl + " "
                                            for i in range(search_start, search_end):
                                                if lines[i].startswith(prefix) and lines[i][len(prefix):].strip() == name:
                                                    search_start = i
                                                    search_end = len(lines)
                                                    pattern = re.compile(r'^#{1,' + str(lvl) + r'}\s')
                                                    for j in range(i + 1, len(lines)):
                                                        if pattern.match(lines[j]):
                                                            search_end = j
                                                            break
                                                    break

                                        new_lines = lines[:search_start] + lines[search_end:]
                                        
                                        with open(file_path, "w", encoding="utf-8") as f:
                                            f.writelines(new_lines)
                                            
                                        with st.spinner("正在同步删除向量库中的对应数据，请稍候..."):
                                            api.update_kb_docs(kb, file_names=[target_file], chunk_size=chunk_size, chunk_overlap=chunk_overlap, zh_title_enhance=zh_title_enhance)
                                        st.success(f"✅ 节点「{target_to_delete}」及下属内容已成功删除！")
                                        for k in list(st.session_state.keys()):
                                            if k.startswith("del_sel_") or k.startswith("del_rad_"): del st.session_state[k]
                                        time.sleep(1.5); st.rerun()
                                    except Exception as e:
                                        st.error(f"删除节点失败: {str(e)}")
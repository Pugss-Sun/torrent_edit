import tkinter as tk
from tkinter import ttk, messagebox
import threading
from qbittorrentapi import Client as QbClient
from transmission_rpc import Client as TrClient

class TrackerModApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PT Tracker 批量修改工具 (qBit & Transmission)")
        self.root.geometry("900x600")
        
        # 全局变量
        self.client = None
        self.client_type = tk.StringVar(value="qbittorrent")
        self.scan_results = {} # 存储搜索结果 {iid: (hash, original_url, name)}

        self._init_ui()

    def _init_ui(self):
        # 1. 连接设置区域
        conn_frame = tk.LabelFrame(self.root, text="第一步：连接客户端", padx=10, pady=10)
        conn_frame.pack(fill="x", padx=10, pady=5)

        # 客户端类型选择
        tk.Radiobutton(conn_frame, text="qBittorrent", variable=self.client_type, value="qbittorrent").grid(row=0, column=0)
        tk.Radiobutton(conn_frame, text="Transmission", variable=self.client_type, value="transmission").grid(row=0, column=1)

        # 地址/端口/用户/密码
        tk.Label(conn_frame, text="IP地址(带http):").grid(row=0, column=2, padx=5)
        self.entry_host = tk.Entry(conn_frame, width=20)
        self.entry_host.insert(0, "http://127.0.0.1")
        self.entry_host.grid(row=0, column=3)

        tk.Label(conn_frame, text="端口:").grid(row=0, column=4, padx=5)
        self.entry_port = tk.Entry(conn_frame, width=8)
        self.entry_port.insert(0, "8080")
        self.entry_port.grid(row=0, column=5)

        tk.Label(conn_frame, text="用户名:").grid(row=0, column=6, padx=5)
        self.entry_user = tk.Entry(conn_frame, width=10)
        self.entry_user.insert(0, "admin")
        self.entry_user.grid(row=0, column=7)

        tk.Label(conn_frame, text="密码:").grid(row=0, column=8, padx=5)
        self.entry_pass = tk.Entry(conn_frame, show="*", width=10)
        self.entry_pass.grid(row=0, column=9)

        btn_connect = tk.Button(conn_frame, text="连接测试", command=self.connect_client, bg="#dddddd")
        btn_connect.grid(row=0, column=10, padx=10)

        # 2. 搜索与替换设置
        op_frame = tk.LabelFrame(self.root, text="第二步：查找与设置", padx=10, pady=10)
        op_frame.pack(fill="x", padx=10, pady=5)

        tk.Label(op_frame, text="查找旧域名/关键字:").grid(row=0, column=0)
        self.entry_find = tk.Entry(op_frame, width=30)
        self.entry_find.grid(row=0, column=1, padx=5)
        
        btn_scan = tk.Button(op_frame, text="扫描匹配种子", command=self.start_scan_thread, bg="#add8e6")
        btn_scan.grid(row=0, column=2, padx=10)

        tk.Label(op_frame, text="替换为新 Tracker URL (完整链接):").grid(row=1, column=0, pady=10)
        self.entry_replace = tk.Entry(op_frame, width=50)
        self.entry_replace.grid(row=1, column=1, columnspan=2, sticky="w", padx=5)

        # 3. 结果列表
        list_frame = tk.Frame(self.root)
        list_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        columns = ("name", "current_tracker", "status")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("name", text="种子名称")
        self.tree.heading("current_tracker", text="当前匹配到的 Tracker")
        self.tree.heading("status", text="状态")
        
        self.tree.column("name", width=300)
        self.tree.column("current_tracker", width=400)
        self.tree.column("status", width=100)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 4. 底部操作栏
        action_frame = tk.Frame(self.root, pady=10)
        action_frame.pack(fill="x", padx=10)

        btn_exec = tk.Button(action_frame, text="执行替换 (仅对选中项)", command=self.start_exec_thread, bg="#ffcccb", font=("Arial", 10, "bold"))
        btn_exec.pack(side="right")
        
        self.status_lbl = tk.Label(action_frame, text="就绪", fg="gray")
        self.status_lbl.pack(side="left")

    def log(self, msg):
        self.status_lbl.config(text=msg)

    def connect_client(self):
        raw_host = self.entry_host.get().strip()
        port_str = self.entry_port.get().strip()
        user = self.entry_user.get().strip()
        pwd = self.entry_pass.get().strip()
        c_type = self.client_type.get()

        try:
            # 自动处理端口：如果用户没填端口，根据协议自动填补
            if not port_str:
                if raw_host.startswith("https://"):
                    port = 443
                elif raw_host.startswith("http://"):
                    port = 80
                else:
                    port = 9091 # 默认 fallback
            else:
                port = int(port_str)

            if c_type == "qbittorrent":
                # qBittorrent 逻辑保持不变，它比较智能
                base_url = f"{raw_host}:{port}" if str(port) not in raw_host else raw_host
                if not base_url.startswith("http"):
                    base_url = "http://" + base_url # qBit 库默认需要协议头
                
                self.client = QbClient(host=base_url, username=user, password=pwd, request_timeout=10)
                self.client.auth_log_in()
                ver = self.client.app.version()
                messagebox.showinfo("成功", f"已连接 qBittorrent v{ver}")
                
            else:
                # --- Transmission 修复核心 ---
                # 1. 提取协议
                protocol = 'http'
                clean_host = raw_host
                
                if raw_host.startswith("https://"):
                    protocol = 'https'
                    clean_host = raw_host[8:] # 去掉 https://
                elif raw_host.startswith("http://"):
                    protocol = 'http'
                    clean_host = raw_host[7:] # 去掉 http://
                
                # 去掉尾部可能存在的斜杠
                clean_host = clean_host.rstrip('/')
                
                # 如果 host 里混入了端口 (比如 192.168.1.1:9091)，需要分离
                if ':' in clean_host:
                    clean_host, port_in_host = clean_host.split(':')
                    port = int(port_in_host)

                # 显式指定 protocol
                self.client = TrClient(
                    host=clean_host, 
                    port=port, 
                    username=user, 
                    password=pwd, 
                    protocol=protocol, # 关键修复：告诉库使用 https
                    timeout=10
                )
                
                ver = self.client.rpc_version
                messagebox.showinfo("成功", f"已连接 Transmission RPC v{ver}")

            self.log(f"已连接: {c_type}")

        except Exception as e:
            # 打印详细错误到控制台以便调试
            print(f"Connection Error Detail: {e}")
            messagebox.showerror("连接失败", f"无法连接。\n\n可能原因：\n1. Cloudflare 拦截 (请用内网IP)\n2. 账号密码错误\n3. 错误信息: {str(e)}")
            self.client = None

    def start_scan_thread(self):
        if not self.client:
            messagebox.showwarning("错误", "请先连接客户端")
            return
        threading.Thread(target=self.scan_torrents, daemon=True).start()

    def scan_torrents(self):
        keyword = self.entry_find.get().strip()
        if not keyword:
            return
        
        self.log("正在扫描...")
        # 清空列表
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.scan_results.clear()

        count = 0
        try:
            c_type = self.client_type.get()
            
            if c_type == "qbittorrent":
                torrents = self.client.torrents_info()
                for tor in torrents:
                    trackers = self.client.torrents_trackers(torrent_hash=tor.hash)
                    for tr in trackers:
                        if keyword in tr.url:
                            iid = self.tree.insert("", "end", values=(tor.name, tr.url, "待处理"))
                            self.scan_results[iid] = (tor.hash, tr.url, tor.name)
                            count += 1
                            break # 一个种子只要命中一次即可

            else: # Transmission
                torrents = self.client.get_torrents()
                for tor in torrents:
                    if not tor.tracker_stats: continue
                    for tr in tor.tracker_stats:
                        if keyword in tr.announce:
                            iid = self.tree.insert("", "end", values=(tor.name, tr.announce, "待处理"))
                            # Trans 需要 ID 而不是 Hash，且需要移除的具体 tracker ID
                            self.scan_results[iid] = (tor.id, tr.announce, tr.id) 
                            count += 1
                            break
            
            self.log(f"扫描完成，发现 {count} 个相关种子")
            
        except Exception as e:
            self.log(f"扫描出错: {e}")

    def start_exec_thread(self):
        if not self.client: return
        new_url = self.entry_replace.get().strip()
        if not new_url:
            messagebox.showwarning("警告", "请输入新的 Tracker URL")
            return
            
        selected_items = self.tree.selection()
        if not selected_items:
            messagebox.showwarning("警告", "请在列表中选择要修改的种子")
            return

        if not messagebox.askyesno("确认", f"即将修改 {len(selected_items)} 个种子的 Tracker，确认吗？"):
            return

        threading.Thread(target=self.execute_replace, args=(selected_items, new_url), daemon=True).start()

    def execute_replace(self, items, new_url):
        c_type = self.client_type.get()
        success_count = 0
        
        for iid in items:
            data = self.scan_results.get(iid)
            if not data: continue
            
            # data 结构在 scan 时定义不同
            # qBit: (hash, old_url, name)
            # Trans: (id, old_url, tracker_id)
            
            try:
                if c_type == "qbittorrent":
                    t_hash, old_url, _ = data
                    self.client.torrents_edit_tracker(torrent_hash=t_hash, original_url=old_url, new_url=new_url)
                
                else: # Transmission
                    t_id, _, tr_id = data
                    # 先加后删
                    self.client.change_torrent(t_id, tracker_add=[new_url])
                    self.client.change_torrent(t_id, tracker_remove=[tr_id])

                self.tree.set(iid, "status", "成功")
                success_count += 1
                
            except Exception as e:
                print(e)
                self.tree.set(iid, "status", "失败")
        
        self.log(f"批量操作完成，成功修改 {success_count} 个")
        messagebox.showinfo("完成", f"已处理 {len(items)} 个任务，成功 {success_count} 个")

if __name__ == "__main__":
    root = tk.Tk()
    app = TrackerModApp(root)
    root.mainloop()
import os
import mimetypes
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError
from tqdm import tqdm

# ===== 設定 =====
SCOPES = ["https://www.googleapis.com/auth/drive"]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"


# ===== 認証処理 =====
def authenticate() -> Credentials:
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("🔄 トークンを更新中...")
            creds.refresh(Request())
        else:
            print("🔐 ブラウザで認証を行ってください...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
        print("✅ 認証成功！\n")

    return creds


# ===== Drive上のフォルダ一覧を取得 =====
def list_drive_folders(service) -> list:
    """Drive上のフォルダ一覧を取得する"""
    results = service.files().list(
        q="mimeType='application/vnd.google-apps.folder' and trashed=false",
        fields="files(id, name)",
        orderBy="name",
        pageSize=50,
    ).execute()
    return results.get("files", [])


# ===== GUIでDriveフォルダを選択 =====
def select_drive_folder_gui(service) -> Optional[str]:
    """
    Drive上のフォルダをGUIリストから選択する
    Returns: 選択されたフォルダのID（ルートの場合はNone）
    """
    folders = list_drive_folders(service)

    root = tk.Tk()
    root.title("📁 Drive保存先フォルダを選択")
    root.geometry("420x400")
    root.attributes("-topmost", True)
    root.resizable(False, False)

    selected_id = [None]  # リストで囲むことでネスト関数から変更可能に

    # ===== ラベル =====
    tk.Label(
        root, text="Google Drive 保存先フォルダを選択",
        font=("Helvetica", 13, "bold"), pady=10
    ).pack()

    tk.Label(
        root, text="（「マイドライブ直下」を選ぶとルートに保存されます）",
        font=("Helvetica", 9), fg="gray"
    ).pack()

    # ===== フォルダリスト =====
    frame = tk.Frame(root)
    frame.pack(fill="both", expand=True, padx=20, pady=10)

    scrollbar = tk.Scrollbar(frame)
    scrollbar.pack(side="right", fill="y")

    listbox = tk.Listbox(
        frame,
        yscrollcommand=scrollbar.set,
        font=("Helvetica", 11),
        selectbackground="#4A90D9",
        height=12,
    )

    # ルートを先頭に追加
    listbox.insert(tk.END, "📂  マイドライブ直下（ルート）")

    # フォルダ一覧を追加
    for folder in folders:
        listbox.insert(tk.END, f"📁  {folder['name']}")

    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=listbox.yview)
    listbox.select_set(0)  # デフォルトはルート

    # ===== 選択ボタン =====
    def on_select():
        idx = listbox.curselection()
        if idx:
            if idx[0] == 0:
                selected_id[0] = None  # ルート
            else:
                selected_id[0] = folders[idx[0] - 1]["id"]
        root.destroy()

    def on_new_folder():
        """新しいフォルダを作成して選択"""
        root.destroy()
        selected_id[0] = "NEW"

    tk.Button(
        root, text="✅ このフォルダに保存",
        command=on_select,
        bg="#4CAF50", fg="white",
        font=("Helvetica", 11, "bold"),
        width=22, height=1
    ).pack(pady=5)

    tk.Button(
        root, text="➕ 新しいフォルダを作成",
        command=on_new_folder,
        bg="#2196F3", fg="white",
        font=("Helvetica", 11),
        width=22, height=1
    ).pack(pady=2)

    root.mainloop()
    return selected_id[0]


# ===== 新規フォルダ名入力GUI =====
def input_new_folder_name_gui() -> Optional[str]:
    """新しいフォルダ名をGUIで入力する"""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    name = simpledialog.askstring(
        "新しいフォルダを作成",
        "作成するフォルダ名を入力してください:",
        parent=root
    )
    root.destroy()
    return name.strip() if name else None


# ===== フォルダ作成 =====
def create_folder(
    service, folder_name: str, parent_id: Optional[str] = None
) -> str:
    file_metadata = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        file_metadata["parents"] = [parent_id]

    folder = service.files().create(body=file_metadata, fields="id").execute()
    folder_id = folder.get("id")
    print(f"📁 新規フォルダ作成: {folder_name} (ID: {folder_id})")
    return folder_id


# ===== ファイルアップロード =====
def upload_file(
    service,
    file_path: str,
    folder_id: Optional[str] = None,
    chunk_size: int = 256 * 1024,
) -> dict:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {file_path}")

    mime_type, _ = mimetypes.guess_type(file_path)
    mime_type = mime_type or "application/octet-stream"

    file_metadata = {"name": path.name}
    if folder_id:
        file_metadata["parents"] = [folder_id]

    media = MediaFileUpload(
        file_path,
        mimetype=mime_type,
        chunksize=chunk_size,
        resumable=True,
    )

    print(f"\n📤 アップロード開始: {path.name}")
    print(f"   サイズ    : {path.stat().st_size / 1024:.1f} KB")
    print(f"   MIMEタイプ: {mime_type}")

    request = service.files().create(
        body=file_metadata, media_body=media, fields="id, name, webViewLink"
    )

    file_info = None
    with tqdm(total=100, desc="   進捗", unit="%", ncols=60) as pbar:
        prev_progress = 0
        while file_info is None:
            status, file_info = request.next_chunk()
            if status:
                progress = int(status.progress() * 100)
                pbar.update(progress - prev_progress)
                prev_progress = progress

    print(f"   ✅ 完了！")
    print(f"   🔗 {file_info.get('webViewLink')}")
    return file_info


# ===== GUIファイル選択 =====
def select_files_gui() -> list:
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    file_paths = filedialog.askopenfilenames(
        title="アップロードするファイルを選択（複数可）",
        filetypes=[
            ("すべてのファイル",  "*.*"),
            ("画像ファイル",      "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
            ("PDFファイル",       "*.pdf"),
            ("Wordファイル",      "*.docx *.doc"),
            ("Excelファイル",     "*.xlsx *.xls"),
            ("テキストファイル",  "*.txt *.csv *.md"),
            ("動画ファイル",      "*.mp4 *.mov *.avi *.mkv"),
        ],
    )
    root.destroy()
    return list(file_paths)


# ===== メイン =====
def main():
    print("=" * 55)
    print("  🚀 Google Drive ファイルアップローダー")
    print("=" * 55)

    # ① 認証
    print("\n🔐 認証中...")
    creds = authenticate()
    service = build("drive", "v3", credentials=creds)

    # ② ローカルファイルを選択
    print("📂 アップロードするファイルを選択してください...")
    file_paths = select_files_gui()

    if not file_paths:
        print("❌ ファイルが選択されませんでした。終了します。")
        return

    print(f"\n選択されたファイル（{len(file_paths)}件）:")
    for p in file_paths:
        size = Path(p).stat().st_size / 1024
        print(f"  📄 {Path(p).name}  ({size:.1f} KB)")

    # ③ Drive上の保存先フォルダを選択
    print("\n📁 Drive上の保存先フォルダを選択してください...")
    drive_folder_id = select_drive_folder_gui(service)

    # 新規フォルダ作成を選んだ場合
    if drive_folder_id == "NEW":
        new_name = input_new_folder_name_gui()
        if new_name:
            drive_folder_id = create_folder(service, new_name)
        else:
            print("⚠️ フォルダ名が未入力のためルートに保存します。")
            drive_folder_id = None

    # 保存先の確認表示
    if drive_folder_id:
        folder_info = service.files().get(
            fileId=drive_folder_id, fields="name"
        ).execute()
        print(f"\n📁 保存先: 「{folder_info.get('name')}」フォルダ")
    else:
        print(f"\n📁 保存先: マイドライブ直下（ルート）")

    # ④ アップロード実行
    print("\n" + "=" * 55)
    results = []
    for file_path in file_paths:
        try:
            info = upload_file(service, file_path, drive_folder_id)
            results.append({
                "name": info["name"],
                "url": info.get("webViewLink"),
                "status": "✅"
            })
        except Exception as e:
            results.append({
                "name": Path(file_path).name,
                "url": None,
                "status": f"❌ {e}"
            })

    # ⑤ 結果表示
    print("\n" + "=" * 55)
    print("  📊 アップロード結果")
    print("=" * 55)
    for r in results:
        print(f"\n  {r['status']} {r['name']}")
        if r["url"]:
            print(f"     🔗 {r['url']}")

    success = sum(1 for r in results if r["status"] == "✅")
    print(f"\n🎉 合計: {success}/{len(results)} 件成功！")


if __name__ == "__main__":
    main()

# import os
# import mimetypes
# from pathlib import Path
# from typing import Optional  # ← 追加

# from google.auth.transport.requests import Request
# from google.oauth2.credentials import Credentials
# from google_auth_oauthlib.flow import InstalledAppFlow
# from googleapiclient.discovery import build
# from googleapiclient.http import MediaFileUpload
# from googleapiclient.errors import HttpError
# from tqdm import tqdm

# # ===== 設定 =====
# SCOPES = ["https://www.googleapis.com/auth/drive"]
# CREDENTIALS_FILE = "credentials.json"
# TOKEN_FILE = "token.json"


# # ===== 認証処理 =====
# def authenticate() -> Credentials:
#     """Google Drive APIの認証を行い、認証情報を返す"""
#     creds = None

#     if os.path.exists(TOKEN_FILE):
#         creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

#     if not creds or not creds.valid:
#         if creds and creds.expired and creds.refresh_token:
#             print("🔄 トークンを更新中...")
#             creds.refresh(Request())
#         else:
#             print("🔐 ブラウザで認証を行ってください...")
#             flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
#             creds = flow.run_local_server(port=0)

#         with open(TOKEN_FILE, "w") as token:
#             token.write(creds.to_json())
#         print("✅ 認証成功！トークンを保存しました。")

#     return creds


# # ===== フォルダ作成 =====
# def create_folder(
#     service, folder_name: str, parent_id: Optional[str] = None  # ✅ 修正
# ) -> str:
#     """Google Drive上にフォルダを作成し、フォルダIDを返す"""
#     file_metadata = {
#         "name": folder_name,
#         "mimeType": "application/vnd.google-apps.folder",
#     }
#     if parent_id:
#         file_metadata["parents"] = [parent_id]

#     folder = service.files().create(body=file_metadata, fields="id").execute()
#     folder_id = folder.get("id")
#     print(f"📁 フォルダ作成: {folder_name} (ID: {folder_id})")
#     return folder_id


# # ===== フォルダ検索 =====
# def find_folder(
#     service, folder_name: str, parent_id: Optional[str] = None  # ✅ 修正
# ) -> Optional[str]:                                              # ✅ 修正
#     """指定名のフォルダを検索し、存在すればIDを返す"""
#     query = (
#         f"name='{folder_name}' "
#         f"and mimeType='application/vnd.google-apps.folder' "
#         f"and trashed=false"
#     )
#     if parent_id:
#         query += f" and '{parent_id}' in parents"

#     results = service.files().list(q=query, fields="files(id, name)").execute()
#     files = results.get("files", [])
#     return files[0]["id"] if files else None


# # ===== ファイルアップロード =====
# def upload_file(
#     service,
#     file_path: str,
#     folder_id: Optional[str] = None,  # ✅ 修正
#     chunk_size: int = 256 * 1024,
# ) -> dict:
#     """ファイルをGoogle Driveにアップロードする"""
#     path = Path(file_path)
#     if not path.exists():
#         raise FileNotFoundError(f"ファイルが見つかりません: {file_path}")

#     mime_type, _ = mimetypes.guess_type(file_path)
#     mime_type = mime_type or "application/octet-stream"

#     file_metadata = {"name": path.name}
#     if folder_id:
#         file_metadata["parents"] = [folder_id]

#     media = MediaFileUpload(
#         file_path,
#         mimetype=mime_type,
#         chunksize=chunk_size,
#         resumable=True,
#     )

#     print(f"\n📤 アップロード開始: {path.name}")
#     print(f"   サイズ: {path.stat().st_size / 1024:.1f} KB")
#     print(f"   MIMEタイプ: {mime_type}")

#     request = service.files().create(
#         body=file_metadata, media_body=media, fields="id, name, webViewLink"
#     )

#     file_info = None
#     with tqdm(total=100, desc="アップロード中", unit="%", ncols=60) as pbar:
#         prev_progress = 0
#         while file_info is None:
#             status, file_info = request.next_chunk()
#             if status:
#                 progress = int(status.progress() * 100)
#                 pbar.update(progress - prev_progress)
#                 prev_progress = progress

#     print(f"✅ アップロード完了！")
#     print(f"   ファイルID  : {file_info.get('id')}")
#     print(f"   表示URL     : {file_info.get('webViewLink')}")
#     return file_info


# # ===== フォルダごとアップロード =====
# def upload_folder(
#     service, local_folder: str, parent_drive_id: Optional[str] = None  # ✅ 修正
# ) -> None:
#     """ローカルフォルダを再帰的にGoogle Driveにアップロードする"""
#     local_path = Path(local_folder)
#     if not local_path.is_dir():
#         raise NotADirectoryError(f"フォルダが見つかりません: {local_folder}")

#     folder_name = local_path.name

#     drive_folder_id = find_folder(service, folder_name, parent_drive_id)
#     if not drive_folder_id:
#         drive_folder_id = create_folder(service, folder_name, parent_drive_id)

#     for item in local_path.iterdir():
#         if item.is_file():
#             upload_file(service, str(item), drive_folder_id)
#         elif item.is_dir():
#             upload_folder(service, str(item), drive_folder_id)


# # ===== メイン =====
# def main():
#     print("=" * 50)
#     print("  🚀 Google Drive アップローダー")
#     print("=" * 50)

#     creds = authenticate()
#     service = build("drive", "v3", credentials=creds)

#     target_file = "sample.txt"

#     if not os.path.exists(target_file):
#         with open(target_file, "w", encoding="utf-8") as f:
#             f.write("Google Drive APIテスト用ファイルです！\n")
#         print(f"📝 テストファイル '{target_file}' を作成しました。")

#     try:
#         result = upload_file(service, target_file)
#         print(f"\n🎉 完了！ブラウザで確認: {result.get('webViewLink')}")
#     except HttpError as e:
#         print(f"❌ APIエラー: {e}")
#     except FileNotFoundError as e:
#         print(f"❌ {e}")


# if __name__ == "__main__":
#     main()

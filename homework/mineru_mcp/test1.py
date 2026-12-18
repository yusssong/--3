"""作业一：MinerU 的 MCP 服务端。

直接运行这个文件，服务就起来了（SSE，0.0.0.0:8010）。
它只是"转发器"：把 MCP 的调用翻译成对本地 MinerU 服务（默认 8000 端口）的 HTTP 请求。

前置条件（另开一个窗口先起 MinerU）：
    D:\\Student\\GitHub_how\\MinerU\\.venv\\Scripts\\mineru-api.exe --host 127.0.0.1 --port 8000 --tier basic

然后运行本文件，再运行 test2.py 验证客户端能连上。
"""

import hashlib
import io
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import requests
from mcp.server.mcpserver import MCPServer

# ============================================================ 1. 配置

MINERU_API_URL = "http://127.0.0.1:8000"   # MinerU 解析服务地址
OUTPUT_DIR = Path(__file__).parent / "mineru_output"
HOST = "0.0.0.0"
PORT = 8010

TERMINAL = {"completed", "partial", "failed", "canceled"}


# ============================================================ 2. HTTP 客户端

class MinerUClient:
    """照抄官方 SDK 的四步：建任务 → 上传 → 轮询 → 下载 ZIP。

    为什么不 pip install mineru：那要拖一整套 torch，而这里只需要发 HTTP。
    """

    def __init__(self, base_url: str = MINERU_API_URL, timeout: int = 120) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def health(self) -> dict:
        response = requests.get(f"{self.base_url}/v1/health", timeout=self.timeout)
        if response.status_code >= 400:
            raise RuntimeError(f"health 检查失败 {response.status_code}: {response.text[:200]}")
        return response.json()

    def create_task(self, pdf: Path, page_range: str = "", tier: str = "basic") -> dict:
        """登记任务，服务端回一个"往哪上传"的地址。"""
        payload = {
            "files": [{
                "file_name": pdf.name,
                "bytes": pdf.stat().st_size,
                "sha256sum": _sha256(pdf),
            }],
            "output_formats": ["default"],
            "tier": tier,
        }
        if page_range:
            payload["files"][0]["page_range"] = page_range
        response = requests.post(f"{self.base_url}/v1/tasks", json=payload, timeout=self.timeout)
        if response.status_code >= 400:
            raise RuntimeError(f"建任务失败 {response.status_code}: {response.text[:200]}")
        return response.json()

    def upload(self, task: dict, pdf: Path) -> dict:
        """把 PDF 字节 PUT 上去。上传地址自带 headers，照抄即可。"""
        link = task["files"][0].get("upload")
        if not link:
            return task
        url = link["url"] if link["url"].startswith("http") else self.base_url + link["url"]
        headers = dict(link.get("headers") or {})
        body = pdf.read_bytes()
        headers["content-length"] = str(len(body))
        response = requests.put(url, data=body, headers=headers, timeout=self.timeout)
        if response.status_code >= 400:
            raise RuntimeError(f"上传失败 {response.status_code}: {response.text[:200]}")
        return self.query(task["task_id"])

    def query(self, task_id: str) -> dict:
        response = requests.get(f"{self.base_url}/v1/tasks/{task_id}", timeout=self.timeout)
        return response.json()

    def wait(self, task_id: str, interval: float = 2.0, max_wait: float = 1800.0) -> dict:
        """轮询到终态。解析一页要几秒，所以要等，但不能无限等。"""
        import time
        deadline = time.monotonic() + max_wait
        task = self.query(task_id)
        while task.get("status") not in TERMINAL:
            if time.monotonic() > deadline:
                raise RuntimeError(f"任务 {task_id} 超时")
            time.sleep(interval)
            task = self.query(task_id)
        if task.get("status") not in {"completed", "partial"}:
            raise RuntimeError(f"任务失败：{task.get('status')} {task.get('error') or ''}")
        return task

    def download_markdown(self, task: dict, out_dir: Path) -> tuple[str, Path]:
        """下载结果 ZIP，解压，取出 markdown.md。"""
        url = task["files"][0].get("result_url")
        if not url:
            raise RuntimeError("任务还没有 result_url")
        url = url if url.startswith("http") else self.base_url + url
        response = requests.get(url, timeout=self.timeout)
        if response.status_code >= 400:
            raise RuntimeError(f"下载结果失败 {response.status_code}")

        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            # 防 zip-slip：ZIP 里如果藏着 "../../x" 这种成员名，解压会写到目录外面
            root = out_dir.resolve()
            for member in archive.namelist():
                if not (root / member).resolve().is_relative_to(root):
                    raise RuntimeError(f"结果包里有非法路径: {member}")
            archive.extractall(out_dir)

        md_path = out_dir / "markdown.md"
        if not md_path.exists():
            candidates = sorted(out_dir.rglob("*.md"))
            if not candidates:
                raise RuntimeError("结果包里没有 markdown")
            md_path = candidates[0]
        return md_path.read_text(encoding="utf-8", errors="replace"), md_path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ============================================================ 3. 任务登记表

@dataclass
class Job:
    task_id: str
    pdf: Path
    status: str = "submitted"
    message: str = ""
    markdown_path: Path | None = None
    chars: int = 0


JOBS: dict[str, Job] = {}
JOBS_LOCK = threading.Lock()


def _worker(job: Job, page_range: str, tier: str) -> None:
    """后台线程：上传 → 轮询 → 下载。异常记进 job.message，不让线程静默死掉。"""
    try:
        client = MinerUClient()
        job.status = "uploading"
        task = client.query(job.task_id)
        if task["files"][0].get("upload"):
            task = client.upload(task, job.pdf)

        job.status = "running"
        task = client.wait(job.task_id)

        markdown, md_path = client.download_markdown(task, OUTPUT_DIR / job.task_id)
        job.markdown_path = md_path
        job.chars = len(markdown)
        job.status = "completed"
        job.message = f"完成：{job.chars} 字符 → {md_path}"
    except Exception as error:  # noqa: BLE001 - 工具里要把错误原样回给模型
        job.status = "failed"
        job.message = f"{type(error).__name__}: {error}"


# ============================================================ 4. MCP 工具

server = MCPServer(name="mineru", description="把 PDF 解析成 markdown")


@server.tool()
def mineru_health() -> str:
    """检查 MinerU 解析服务是否在线，返回版本和可用档位。"""
    try:
        return f"MinerU 在线: {MINERU_API_URL}\n{MinerUClient().health()}"
    except Exception as error:  # noqa: BLE001
        return f"MinerU 不可用: {type(error).__name__}: {error}"


@server.tool()
def parse_pdf(path: str, page_range: str = "", tier: str = "basic") -> str:
    """提交一个 PDF 解析任务，立刻返回 task_id（不阻塞）。

    Args:
        path: PDF 路径，绝对路径或相对于本文件的路径都可以。
        page_range: 只解析部分页，例如 "1-20"；留空表示全部。
        tier: basic 用 onnx 小模型（老 CPU 也能跑）；standard 需要 VLM。
    """
    pdf = Path(path).expanduser()
    if not pdf.is_absolute():
        pdf = (Path(__file__).parent / pdf).resolve()
    if not pdf.is_file():
        return f"找不到文件: {pdf}"

    try:
        task = MinerUClient().create_task(pdf, page_range=page_range, tier=tier)
    except Exception as error:  # noqa: BLE001
        return f"提交失败: {type(error).__name__}: {error}"

    task_id = task["task_id"]
    job = Job(task_id=task_id, pdf=pdf)
    with JOBS_LOCK:
        JOBS[task_id] = job

    # 守护线程：主进程退出时不会因为还有解析在跑而卡死
    threading.Thread(target=_worker, args=(job, page_range, tier), daemon=True).start()
    return (f"已提交。task_id={task_id}\n"
            f"用 parse_status('{task_id}') 查进度，parse_result('{task_id}') 取结果。")


@server.tool()
def parse_status(task_id: str) -> str:
    """查看某个解析任务的进度。"""
    with JOBS_LOCK:                       # 后台线程在改 job，读的时候也上锁
        job = JOBS.get(task_id)
    if job is None:
        return f"没有这个任务: {task_id}（服务重启后登记表会清空）"
    lines = [f"status: {job.status}", f"pdf: {job.pdf}"]
    if job.markdown_path:
        lines.append(f"markdown: {job.markdown_path} ({job.chars} 字符)")
    if job.message:
        lines.append(f"message: {job.message}")
    return "\n".join(lines)


@server.tool()
def parse_result(task_id: str, max_chars: int = 3000) -> str:
    """取解析出的 markdown。默认只回前 3000 字，全文在磁盘上。"""
    with JOBS_LOCK:
        job = JOBS.get(task_id)
    if job is None:
        return f"没有这个任务: {task_id}"
    if job.status != "completed" or not job.markdown_path:
        return f"还没完成（当前 {job.status}）: {job.message}"
    text = job.markdown_path.read_text(encoding="utf-8", errors="replace")
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n\n... 还有 {len(text) - max_chars} 字符，完整文件: {job.markdown_path}"


@server.tool()
def list_tasks() -> str:
    """列出本次进程内提交过的所有任务。"""
    with JOBS_LOCK:
        snapshot = list(JOBS.values())
    if not snapshot:
        return "还没有任务"
    return "\n".join(f"{j.task_id}  {j.status:<10} {j.pdf.name}" for j in snapshot)


# ============================================================ 5. 启动

if __name__ == "__main__":
    print(f"MinerU 后端: {MINERU_API_URL}")
    print(f"MCP 服务监听: http://{HOST}:{PORT}/sse")
    print("另开窗口运行 test2.py 可以验证客户端能连上\n")
    server.run(transport="sse", host=HOST, port=PORT)
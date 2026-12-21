"""
hecos/modules/executor/dev_tools_mixin.py
Git, code intelligence, project test, managed app lifecycle, and coding CLI methods for ExecutorTools.
"""
import os

from .aider_bridge import run_aider_task_tool
from .code_intel import build_repo_map
from .dev_tools import (
    check_syntax_tool,
    inspect_web_project_issues,
    project_tree_tool,
    run_project_test_tool,
    search_code_tool,
)
from .file_manager import AgentTracer, create_dir_tool, delete_file_tool, list_dir_tool, logger
from .git_tools import git_checkpoint_tool, git_diff_tool, git_restore_tool, git_status_tool
from .process_runner import get_process_registry, probe_local_http_url, resolve_authorized_target


class _ExecutorDevToolsMixin:
    """Mixin supplying repository, testing, app lifecycle, and coding CLI tools."""

    def repo_map(self, path: str = "", max_files: int = 60, max_lines: int = 160) -> str:
        """
        Generates a compact multi-language AST map (files, classes, functions, line numbers) for a codebase.
        :param path: Project root directory (defaults to projects workspace).
        :param max_files: Maximum files to inspect (default 60).
        :param max_lines: Maximum output lines (default 160).
        """
        resolved = self._resolve_target_path(path) if path else self._resolve_workspace_dir()
        return build_repo_map(resolved, max_files=max_files, max_lines=max_lines)

    def git_status(self, repo_path: str = "") -> str:
        """
        Inspects Git branch and modified/untracked files inside a project repository.
        :param repo_path: Repository path (defaults to projects workspace).
        """
        resolved = self._resolve_target_path(repo_path) if repo_path else self._resolve_workspace_dir()
        return git_status_tool(resolved)

    def git_diff(self, repo_path: str = "", file_path: str = "", staged: bool = False) -> str:
        """
        Shows unified Git diff (size-capped) for the repository or a specific file.
        :param repo_path: Repository path (defaults to projects workspace).
        :param file_path: Optional file path filter inside the repository.
        :param staged: When true, inspect staged changes instead of unstaged changes.
        """
        resolved = self._resolve_target_path(repo_path) if repo_path else self._resolve_workspace_dir()
        return git_diff_tool(resolved, file_path=file_path, staged=staged)

    def git_checkpoint(self, repo_path: str = "", message: str = "hecos checkpoint") -> str:
        """
        Saves a non-destructive Git checkpoint snapshot (tracked + untracked files) without mutating HEAD.
        :param repo_path: Project or repository directory (auto-initializes .git if missing).
        :param message: Short label describing the checkpoint.
        """
        resolved = self._resolve_target_path(repo_path) if repo_path else self._resolve_workspace_dir()
        return git_checkpoint_tool(resolved, message=message, auto_init=True)

    def git_restore(
        self,
        repo_path: str = "",
        file_path: str = "",
        target_ref: str = "HEAD",
        confirm_all: bool = False,
    ) -> str:
        """
        Restores a file (or the full tree when confirm_all=True) from HEAD or a saved checkpoint ('latest' or SHA).
        :param repo_path: Project or repository directory.
        :param file_path: File path inside the repo to restore.
        :param target_ref: Git ref, commit SHA, or 'latest' for the last checkpoint.
        :param confirm_all: Must be true if restoring all tracked files without specifying file_path.
        """
        resolved = self._resolve_target_path(repo_path) if repo_path else self._resolve_workspace_dir()
        return git_restore_tool(resolved, file_path=file_path, target_ref=target_ref, confirm_all=confirm_all)

    def run_aider_task(self, repo_path: str, instruction: str, files: str = "", model: str = "") -> str:
        """
        Delegates a multi-file refactor/generation task to isolated Aider CLI (if installed).
        :param repo_path: Target Git project directory.
        :param instruction: Detailed coding task prompt for Aider.
        :param files: Optional comma-separated list of target file paths.
        :param model: Optional LiteLLM/Ollama model override (e.g. 'ollama_chat/qwen2.5-coder:14b').
        """
        resolved = self._resolve_target_path(repo_path) if repo_path else self._resolve_workspace_dir()
        return run_aider_task_tool(resolved, instruction=instruction, files=files, model=model)

    def delete_file(self, file_path: str) -> str:
        return delete_file_tool(self._resolve_target_path(file_path))

    def create_dir(self, directory_path: str) -> str:
        """
        Creates a directory and any missing parent folders.
        :param directory_path: Directory path to create.
        """
        return create_dir_tool(self._resolve_target_path(directory_path))

    def list_dir(self, directory_path: str) -> str:
        return list_dir_tool(self._resolve_target_path(directory_path))

    def project_tree(self, path: str = "", max_depth: int = 3) -> str:
        """
        Generates a compact project folder tree (skipping .git, __pycache__, python_env, node_modules).
        :param path: Root directory to inspect (defaults to projects workspace).
        :param max_depth: Maximum folder depth (1 to 6, default 3).
        """
        resolved = self._resolve_target_path(path) if path else self._resolve_workspace_dir()
        return project_tree_tool(resolved, max_depth=max_depth, default_workspace=self._resolve_workspace_dir())

    def search_code(self, query: str, path: str = "", file_glob: str = "") -> str:
        """
        Searches text/code recursively inside a project or module directory.
        :param query: Case-insensitive substring to find in files.
        :param path: Root directory or file to search (defaults to projects workspace).
        :param file_glob: Optional filename filter such as '*.py' or '*.js'.
        """
        resolved = self._resolve_target_path(path) if path else self._resolve_workspace_dir()
        return search_code_tool(query, path=resolved, file_glob=file_glob, default_workspace=self._resolve_workspace_dir())

    def check_syntax(self, file_path: str) -> str:
        """
        Checks syntax of a Python (.py), JSON (.json), YAML (.yaml/.yml), or JS (.js) file on disk.
        :param file_path: Path to the file to validate.
        """
        return check_syntax_tool(self._resolve_target_path(file_path))

    def run_project_test(self, target_path_or_command: str, cwd: str = "", timeout_seconds: int = 30) -> str:
        """
        Runs a real Python script, unittest, or pytest suite inside an authorized workspace/project using python_env.
        Unlike run_python_code, allows standard imports (os, sys, pathlib, requests, project modules).
        :param target_path_or_command: Script path (e.g. 'main.py') or test command (e.g. '-m unittest discover').
        :param cwd: Working directory for execution (defaults to projects workspace).
        :param timeout_seconds: Execution timeout in seconds (5 to 180, default 30).
        """
        work_dir = self._resolve_target_path(cwd) if cwd else self._resolve_workspace_dir()
        return run_project_test_tool(
            target_path_or_command=target_path_or_command,
            cwd=work_dir,
            timeout_seconds=timeout_seconds,
            default_workspace=self._resolve_workspace_dir(),
        )

    def start_app(self, target_path: str, args: str = "", wait_seconds: float = 2.5) -> str:
        """
        Starts a persistent workspace script, local web server (Flask/FastAPI/Streamlit), or desktop GUI app
        using ManagedProcessRegistry with logs saved under media/sandbox/runs.
        :param target_path: Workspace-relative or authorized path to the script to launch.
        :param args: Optional CLI arguments string.
        :param wait_seconds: Initial startup wait window in seconds to capture banner/URL or immediate errors.
        """
        ws_dir = self._resolve_workspace_dir()
        sb_dir = self._resolve_sandbox_dir()
        res = get_process_registry().start_target(
            target_path,
            ws_dir,
            sb_dir,
            args=args,
            wait_seconds=wait_seconds,
            strict_workspace_only=False,
            require_stay_alive=False,
        )
        if not res.get("ok") and res.get("status") == "error":
            logger.warning(f"[EXECUTOR] start_app failed for {target_path}: {res.get('error')}")
            return f"[EXECUTOR] {res.get('error', 'Failed to start application.')}"
        lines = [
            f"[EXECUTOR] Process {res.get('status', 'unknown').upper()} | run_id={res.get('run_id')} | PID={res.get('pid')} | file={res.get('path')}",
        ]
        if res.get("log_path"):
            lines.append(f"Log File: {res.get('log_path')}")
        if res.get("exit_code") is not None:
            lines.append(f"Exit Code: {res.get('exit_code')}")
        urls = res.get("detected_urls") or []
        if urls:
            lines.append("Detected URL(s): " + ", ".join(urls))
        probe = res.get("http_probe")
        if isinstance(probe, dict):
            if probe.get("ok"):
                lines.append(f"[HEALTH-CHECK OK] {probe.get('url')} -> {probe.get('summary')}")
            else:
                lines.append(
                    f"[HEALTH-CHECK FAILED] {probe.get('url')} -> {probe.get('summary')} "
                    "(fix templates/static/routes before finishing!)"
                )
                target_file = res.get("path")
                if target_file:
                    for diag in inspect_web_project_issues(target_file):
                        lines.append(f"[WEB-DIAGNOSTIC] {diag}")
        out = (res.get("output") or "").strip()[-1800:]
        if out:
            lines.append(f"--- LOG ---\n{out}")
        return "\n".join(lines)

    def probe_url(self, url: str) -> str:
        """
        Tests a local running web server URL (http://127.0.0.1:<port> or http://localhost:<port>),
        verifies the HTML HTTP status, and checks referenced local CSS/JS assets for 404/500 errors.
        :param url: Local URL to probe (e.g. 'http://127.0.0.1:5000/').
        """
        res = probe_local_http_url(url, timeout=2.5, check_assets=True, retries=2)
        AgentTracer.emit_action("probe_url", url, res.get("summary") or res.get("error", ""))
        if res.get("ok"):
            return f"[EXECUTOR] [HEALTH-CHECK OK] {res.get('url')} -> {res.get('summary')}"
        return f"[EXECUTOR] [HEALTH-CHECK FAILED] {res.get('url')} -> {res.get('summary') or res.get('error')}"

    def get_app_logs(self, run_id: str, tail_lines: int = 80) -> str:
        """Reads live status and log output of a managed workspace application."""
        res = get_process_registry().get_logs(run_id.strip(), offset=0, tail_lines=tail_lines)
        if not res.get("ok"):
            logger.debug(f"[EXECUTOR] get_app_logs miss run_id={run_id}: {res.get('error')}")
            return f"[EXECUTOR] {res.get('error', 'Log lookup failed.')}"
        logger.debug(f"[EXECUTOR] get_app_logs run_id={res['run_id']} status={res['status']} bytes={len(res.get('chunk') or '')}")
        resolved_note = f" (resolved from '{res['resolved_from']}')" if res.get("resolved_from") else ""
        header = f"[EXECUTOR] run_id={res['run_id']}{resolved_note} | status={res['status']} | exit_code={res.get('exit_code')}"
        urls = res.get("detected_urls") or []
        if urls:
            header += " | URL=" + ", ".join(urls)
        chunk = (res.get("chunk") or "").strip() or "(no log output yet)"
        return f"{header}\n{chunk}"

    def list_running_apps(self) -> str:
        """Lists all active and recent workspace runs, including orphaned OS processes."""
        ws_dir = self._resolve_workspace_dir()
        runs = get_process_registry().list_all_processes(workspace_dir=ws_dir)
        if not runs:
            return "[EXECUTOR] No managed or orphaned workspace processes running."
        lines = ["Workspace Processes (managed + OS):"]
        for r in runs[:25]:
            urls = f" | URLs: {', '.join(r['detected_urls'])}" if r.get("detected_urls") else ""
            src_tag = "ORPHAN_OS" if r.get("source") == "orphan_os" else "managed"
            lines.append(
                f"- {r['run_id']} | {r['name']} | {src_tag} | status={r['status']} | PID={r['pid']} | exit={r.get('exit_code')}{urls}"
            )
        return "\n".join(lines)

    def stop_app(self, run_id: str) -> str:
        """
        Stops a running workspace application by run_id, OS PID (e.g. '38300' or 'os_38300'),
        project folder/name (e.g. 'task_studio'), or 'all'.
        """
        token = (run_id or "").strip()
        if not token:
            return "[EXECUTOR] Provide a run_id, PID, project path/name, or 'all'."
        ws_dir = self._resolve_workspace_dir()
        reg = get_process_registry()

        if token.lower() == "all":
            res = reg.stop_all_runs(include_orphans=True, workspace_dir=ws_dir)
            return f"[EXECUTOR] Stopped all workspace processes (count={res.get('stopped_count', 0)})."

        if token.lower().startswith(("pid:", "os_")):
            raw_pid = token.split(":", 1)[1] if ":" in token else token[3:]
            if raw_pid.isdigit():
                res = reg.stop_pid(int(raw_pid), workspace_dir=ws_dir)
                return f"[EXECUTOR] {res.get('message') or res.get('error', 'Failed.')}"

        if token.isdigit():
            res = reg.stop_pid(int(token), workspace_dir=ws_dir)
            return f"[EXECUTOR] {res.get('message') or res.get('error', 'Failed.')}"

        # Try run_id first; fall back to stopping by workspace path/project folder name
        if any(r.get("run_id") == token for r in reg.list_runs()):
            res = reg.stop_run(token)
            if not res.get("ok"):
                return f"[EXECUTOR] {res.get('error', 'Failed to stop process.')}"
            return f"[EXECUTOR] {res.get('message', 'Stopped.')} (status={res.get('status')})"

        return self.stop_project_processes(token)

    def stop_project_processes(self, target_path: str) -> str:
        """Stops all managed and orphaned OS processes locking a workspace project or file."""
        ws_dir = self._resolve_workspace_dir()
        raw = (target_path or "").strip()
        if not raw:
            return "[EXECUTOR] Missing target_path."
        abs_target, _ = resolve_authorized_target(raw, ws_dir, strict_workspace_only=False)
        target = abs_target or (raw if os.path.isabs(raw) else os.path.join(ws_dir, raw))
        res = get_process_registry().stop_by_path(target, workspace_dir=ws_dir)
        return (
            f"[EXECUTOR] Stopped {res.get('stopped_count', 0)} process(es) for {target} "
            f"(PIDs={res.get('stopped_pids') or []})."
        )

    def open_coding_cli(self, target_path: str = "", mode: str = "aider") -> str:
        """
        Opens a native Windows coding CLI window for a workspace project:
        - mode='aider': Interactive Aider CLI connected to Hecos's active LLM/Ollama settings
        - mode='shell': PowerShell in the project folder with python_env & aider_env on PATH
        - mode='trace': Live Coding Action Trace console
        """
        from .cli_bridge.terminal_launcher import launch_native_terminal

        ws_dir = self._resolve_workspace_dir()
        raw = (target_path or "").strip()
        resolved = ws_dir
        if raw:
            abs_t, _ = resolve_authorized_target(raw, ws_dir, strict_workspace_only=False)
            resolved = abs_t or (raw if os.path.isabs(raw) else os.path.join(ws_dir, raw))
        res = launch_native_terminal(mode=mode, target_path=resolved, workspace_dir=ws_dir)
        if not res.get("ok"):
            return f"[EXECUTOR] {res.get('error', 'Failed to open coding CLI.')}"
        return f"[EXECUTOR] Opened {res.get('title')} in {res.get('cwd')}."

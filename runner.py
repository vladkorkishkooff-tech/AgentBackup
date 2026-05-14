import os
import shlex
import subprocess
import shutil
import datetime
import logging
import traceback
import re
import sys
from typing import Dict, List, Optional, Tuple

import messages

logger = logging.getLogger("agent.runner")


def q_local(arg: str) -> str:
    """Экранирование аргумента для локальной ОС (где запущен агент)."""
    if os.name == 'nt':
        if not arg:
            return '""'
        if '"' not in arg and ' ' not in arg and '(' not in arg and ')' not in arg:
            return arg
        # Для Windows cmd.exe надежнее всего двойные кавычки. 
        # Внутренние кавычки в путях на Windows встречаются крайне редко, но если есть - удваиваем.
        return '"' + arg.replace('"', '""') + '"'
    return shlex.quote(arg)


# ==========================================
# Helper: subprocess wrapper with PID logging
# ==========================================

def _run_cmd_impl(cmd: str, shell=True, check=True, success_codes=None,
                  encoding=None) -> subprocess.CompletedProcess:
    """Запуск подпроцесса с логированием PID и кода возврата."""
    if success_codes is None:
        success_codes = [0]
    logger.info(f"CMD: {cmd}")
    kwargs: dict = {"shell": shell, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    if encoding:
        kwargs["encoding"] = encoding
        kwargs["errors"] = "replace"
    else:
        kwargs["text"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    logger.info(f"PID: {proc.pid}")
    stdout, stderr = proc.communicate()
    return_code = proc.returncode
    if check and return_code not in success_codes:
        raise subprocess.CalledProcessError(return_code, cmd, stdout, stderr)
    logger.info(f"PID={proc.pid} завершён, код={return_code}")
    return subprocess.CompletedProcess(cmd, return_code, stdout, stderr)


def win_path(path: str) -> str:
    """Добавляет префикс \\\\?\\ для обхода лимита 260 символов на Windows только для длинных абсолютных путей."""
    if os.name == 'nt' and path and os.path.isabs(path) and not path.startswith("\\\\?\\"):
        abs_path = os.path.normpath(os.path.abspath(path))
        if len(abs_path) > 240:
            return "\\\\?\\" + abs_path
        return abs_path
    return path

# ==========================================
# Connectors
# ==========================================
class Connector:
    def __init__(self, target: dict):
        self.target = dict(target)
        self.ip = self.target.get("host")
        self.port = self.target.get("port") or 22
        self.ssh_key = self.target.get("ssh_key_path", "")

    def run_cmd(self, cmd: str, check=True, success_codes=None) -> subprocess.CompletedProcess:
        raise NotImplementedError

    def copy_to_target(self, local_path: str, remote_path: str):
        raise NotImplementedError

    def copy_from_target(self, remote_path: str, local_path: str):
        raise NotImplementedError

    def get_tmp_dir(self) -> str:
        return "/var/tmp"

    def execute_script(self, script_path: str, script_display_name: str, task_name: str, is_windows: bool, ts: str):
        if not script_path or not os.path.isfile(script_path):
            raise FileNotFoundError(f"Скрипт не найден: {script_path}")
        script_name = os.path.basename(script_display_name or script_path)
        base_name, display_ext = os.path.splitext(script_name)
        path_ext = os.path.splitext(script_path)[1]
        ext = display_ext or path_ext
        if not ext:
            ext = ".bat" if is_windows else ".sh"
        safe_base = "".join(c if c.isalnum() else "_" for c in (base_name or "script")).strip("_") or "script"
        if is_windows:
            remote_script_path = f"{self.get_tmp_dir()}\\{ts}_{safe_base}{ext}"
        else:
            remote_script_path = f"{self.get_tmp_dir()}/{ts}_{safe_base}{ext}"

        execution_error = None
        try:
            self.copy_to_target(script_path, remote_script_path)
            if is_windows:
                self.run_cmd(f'icacls "{remote_script_path}" /grant "%USERNAME%:RX"')
                self.run_cmd(f'cmd.exe /c "{remote_script_path}"')
            else:
                self.run_cmd(f"chmod u+rx {shlex.quote(remote_script_path)} && {shlex.quote(remote_script_path)}")
        except Exception as exc:
            execution_error = exc
            raise
        finally:
            cleanup_check = execution_error is None
            if is_windows:
                self.run_cmd(f'del /Q "{remote_script_path}"', check=cleanup_check)
            else:
                self.run_cmd(f"rm -f {shlex.quote(remote_script_path)}", check=cleanup_check)


class LocalWindowsConnector(Connector):
    def get_tmp_dir(self) -> str:
        return os.environ.get("TEMP", "C:\\Windows\\Temp")

    def run_cmd(self, cmd: str, check=True, success_codes=None) -> subprocess.CompletedProcess:
        logger.info(f"[WinLocal] RUN: {cmd}")
        if success_codes is None:
            success_codes = [0]

        if "\n" in cmd.strip():
            ts_str = datetime.datetime.now().strftime("%H%M%S_%f")
            tmp_bat = os.path.join(self.get_tmp_dir(), f"run_{ts_str}.bat")
            with open(tmp_bat, "w", encoding="cp866") as f:
                f.write("@echo off\n" + cmd)
            try:
                return _run_cmd_impl(f'"{tmp_bat}"', shell=True, check=check,
                                     success_codes=success_codes, encoding="cp866")
            finally:
                if os.path.exists(tmp_bat):
                    try:
                        os.remove(tmp_bat)
                    except Exception:
                        pass
        else:
            return _run_cmd_impl(cmd, shell=True, check=check,
                                 success_codes=success_codes, encoding="cp866")

    def copy_to_target(self, local_path: str, remote_path: str):
        d, f = os.path.split(os.path.abspath(local_path))
        rd, rf = os.path.split(os.path.abspath(remote_path))
        opts = self.target.get("robocopy_opts") or ""
        cmd = f'robocopy "{win_path(d)}" "{win_path(rd)}" "{f}" /R:3 /W:2 {opts}'
        logger.info(f"[WinLocal] CP TO: {cmd}")
        self.run_cmd(cmd, check=True, success_codes=list(range(8)))

        if f.lower() != rf.lower():
            self.run_cmd(f'move /Y "{win_path(os.path.join(rd, f))}" "{win_path(remote_path)}"')

    def copy_from_target(self, remote_path: str, local_path: str):
        rd, rf = os.path.split(os.path.abspath(remote_path))
        d, f = os.path.split(os.path.abspath(local_path))
        opts = self.target.get("robocopy_opts") or ""
        cmd = f'robocopy "{win_path(rd)}" "{win_path(d)}" "{rf}" /R:3 /W:2 {opts}'
        logger.info(f"[WinLocal] CP FROM: {cmd}")
        self.run_cmd(cmd, check=True, success_codes=list(range(8)))

        if rf.lower() != f.lower():
            self.run_cmd(f'move /Y "{win_path(os.path.join(d, rf))}" "{win_path(local_path)}"')
        if not os.path.exists(local_path):
            raise FileNotFoundError(f"Файл не скопирован: {remote_path}")


class LocalLinuxCPConnector(Connector):
    def run_cmd(self, cmd: str, check=True, success_codes=None) -> subprocess.CompletedProcess:
        logger.info(f"[Local-CP] RUN: {cmd}")
        if success_codes is None:
            success_codes = [0]
        return _run_cmd_impl(cmd, shell=True, check=check, success_codes=success_codes)

    def copy_to_target(self, local_path: str, remote_path: str):
        opts = self.target.get("cp_opts") or ""
        self.run_cmd(f"cp {opts} {shlex.quote(local_path)} {shlex.quote(remote_path)}")

    def copy_from_target(self, remote_path: str, local_path: str):
        opts = self.target.get("cp_opts") or ""
        self.run_cmd(f"cp {opts} {shlex.quote(remote_path)} {shlex.quote(local_path)}")


class LocalLinuxRsyncConnector(Connector):
    def run_cmd(self, cmd: str, check=True, success_codes=None) -> subprocess.CompletedProcess:
        logger.info(f"[Local-Rsync] RUN: {cmd}")
        if success_codes is None:
            success_codes = [0]
        return _run_cmd_impl(cmd, shell=True, check=check, success_codes=success_codes)

    def copy_to_target(self, local_path: str, remote_path: str):
        opts = self.target.get("rsync_opts") or ""
        self.run_cmd(f"rsync {opts} {shlex.quote(local_path)} {shlex.quote(remote_path)}")

    def copy_from_target(self, remote_path: str, local_path: str):
        opts = self.target.get("rsync_opts") or ""
        self.run_cmd(f"rsync {opts} {shlex.quote(remote_path)} {shlex.quote(local_path)}")


class SSHConnector(Connector):
    def run_cmd(self, cmd: str, check=True, success_codes=None) -> subprocess.CompletedProcess:
        logger.info(f"[SSH {self.ip}] RUN: {cmd}")
        if success_codes is None:
            success_codes = [0]
        ssh_opts = self.target.get("ssh_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        # На Windows cmd.exe нужны двойные кавычки для удалённой команды,
        # на Linux/sh - одинарные (shlex.quote через q_local).
        remote_cmd = q_local(cmd)
        full_ssh = f"ssh {ssh_opts} {key_part} -p {self.port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new {self.target['user']}@{self.ip} {remote_cmd}"
        return _run_cmd_impl(full_ssh, shell=True, check=check, success_codes=success_codes)


class SSHSCPConnector(SSHConnector):
    """SCP-коннектор: команды копирования выполняются напрямую (без SSH-обёртки базового run_cmd)."""

    def copy_to_target(self, local_path: str, remote_path: str):
        opts = self.target.get("scp_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        cmd = f"scp {opts} -O {key_part} -P {self.port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new {q_local(local_path)} {self.target['user']}@{self.ip}:{shlex.quote(remote_path)}"
        logger.info(f"[SSHSCP] CP TO: {cmd}")
        _run_cmd_impl(cmd, shell=True, check=True)

    def copy_from_target(self, remote_path: str, local_path: str):
        opts = self.target.get("scp_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        cmd = f"scp {opts} -O {key_part} -P {self.port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new {self.target['user']}@{self.ip}:{shlex.quote(remote_path)} {q_local(local_path)}"
        logger.info(f"[SSHSCP] CP FROM: {cmd}")
        _run_cmd_impl(cmd, shell=True, check=True)


class SSHSFTPConnector(SSHConnector):
    """SFTP-коннектор: команды копирования выполняются напрямую (без SSH-обёртки базового run_cmd)."""

    def _run_sftp_batch(self, batch_cmd: str):
        opts = self.target.get("sftp_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        sftp_full_cmd = f"sftp {opts} {key_part} -P {self.port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new {self.target['user']}@{self.ip}"
        
        logger.info(f"SFTP BATCH: {batch_cmd}")
        # На Windows echo pipe работает плохо с кавычками, поэтому используем stdin напрямую через Popen
        kwargs = {"shell": True, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "stdin": subprocess.PIPE, "text": True}
        if os.name == 'nt':
            kwargs["encoding"] = "cp866" # sftp на Windows может ожидать этого
        
        logger.info(f"CMD: {sftp_full_cmd}")
        proc = subprocess.Popen(sftp_full_cmd, **kwargs)
        logger.info(f"PID: {proc.pid}")
        stdout, stderr = proc.communicate(input=batch_cmd + "\nbye\n")
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, sftp_full_cmd, stdout, stderr)
        logger.info(f"PID={proc.pid} завершён, код={proc.returncode}")

    def copy_to_target(self, local_path: str, remote_path: str):
        batch = f"put {shlex.quote(local_path)} {shlex.quote(remote_path)}"
        logger.info(f"[SSHSFTP] CP TO: {local_path} -> {remote_path}")
        self._run_sftp_batch(batch)

    def copy_from_target(self, remote_path: str, local_path: str):
        batch = f"get {shlex.quote(remote_path)} {shlex.quote(local_path)}"
        logger.info(f"[SSHSFTP] CP FROM: {remote_path} -> {local_path}")
        self._run_sftp_batch(batch)


class SSHRsyncConnector(SSHConnector):
    """Rsync-SSH коннектор: команды копирования выполняются напрямую (без SSH-обёртки базового run_cmd)."""

    def copy_to_target(self, local_path: str, remote_path: str):
        opts = self.target.get("rsync_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        ssh_opts = self.target.get("ssh_opts") or ""
        # Внутри rsync -e нужно экранировать команду ssh. 
        # Это сложный случай, так как кавычки вкладываются.
        ssh_cmd = f"ssh {ssh_opts} -p {self.port} {key_part} -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
        cmd = f"rsync -av {opts} -e {q_local(ssh_cmd)} {q_local(local_path)} {self.target['user']}@{self.ip}:{shlex.quote(remote_path)}"
        logger.info(f"[SSHRsync] CP TO: {cmd}")
        _run_cmd_impl(cmd, shell=True, check=True)

    def copy_from_target(self, remote_path: str, local_path: str):
        opts = self.target.get("rsync_opts") or ""
        key_part = f"-i {q_local(self.ssh_key)}" if self.ssh_key else ""
        ssh_opts = self.target.get("ssh_opts") or ""
        ssh_cmd = f"ssh {ssh_opts} -p {self.port} {key_part} -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
        cmd = f"rsync -av {opts} -e {q_local(ssh_cmd)} {self.target['user']}@{self.ip}:{shlex.quote(remote_path)} {q_local(local_path)}"
        logger.info(f"[SSHRsync] CP FROM: {cmd}")
        _run_cmd_impl(cmd, shell=True, check=True)

# ==========================================
# Runner Functions
# ==========================================
def get_connector(target: dict) -> Connector:
    bc = target.get("backend_connect")
    if bc == "local-linux-cp": return LocalLinuxCPConnector(target)
    if bc == "local-linux-rsync": return LocalLinuxRsyncConnector(target)
    if bc == "local-windows": return LocalWindowsConnector(target)
    if bc == "ssh-linux-scp": return SSHSCPConnector(target)
    if bc == "ssh-linux-sftp": return SSHSFTPConnector(target)
    if bc == "ssh-linux-rsync": return SSHRsyncConnector(target)
    raise ValueError(f"Unknown backend_connect: {bc}")

def read_remote_int(conn: Connector, path: str) -> int:
    res = conn.run_cmd(f"cat {shlex.quote(path)}", check=False)
    if res.returncode != 0:
        stderr = (res.stderr or "").lower()
        if "no such file" in stderr or "cannot open" in stderr or "не удается" in stderr:
            return 0
        raise subprocess.CalledProcessError(res.returncode, res.args, res.stdout, res.stderr)
    try:
        return int(res.stdout.strip())
    except (ValueError, AttributeError):
        return 0

def write_remote_int(conn: Connector, path: str, val: int):
    conn.run_cmd(f"echo {val} > {shlex.quote(path)}")

def shell_cmd(command: str) -> str:
    return f"bash -lc {shlex.quote(command)}"

def safe_task_name(name: str) -> str:
    return str(name)

def _split_paths(value: str) -> List[str]:
    return [item.strip() for item in (value or "").split(";") if item.strip()]

def _prepare_incremental_state(conn: Connector, tmp_dir: str, safe_name: str, ts: str) -> dict:
    snar_path = f"{tmp_dir}/{safe_name}.snar"
    inc_count_path = f"{tmp_dir}/{safe_name}_inc_count"
    state = {
        "snar_path": snar_path,
        "inc_count_path": inc_count_path,
        "snar_backup": f"{tmp_dir}/{ts}_{safe_name}.snar.bak",
        "inc_count_backup": f"{tmp_dir}/{ts}_{safe_name}_inc_count.bak",
        "snar_existed": conn.run_cmd(f"test -f {shlex.quote(snar_path)}", check=False).returncode == 0,
        "inc_count_existed": conn.run_cmd(f"test -f {shlex.quote(inc_count_path)}", check=False).returncode == 0,
    }
    if state["snar_existed"]:
        conn.run_cmd(f"cp {shlex.quote(snar_path)} {shlex.quote(state['snar_backup'])}")
    if state["inc_count_existed"]:
        conn.run_cmd(f"cp {shlex.quote(inc_count_path)} {shlex.quote(state['inc_count_backup'])}")
    return state

def _cleanup_incremental_state(conn: Connector, state: Optional[dict]):
    if not state:
        return
    conn.run_cmd(
        f"rm -f {shlex.quote(state['snar_backup'])} {shlex.quote(state['inc_count_backup'])}",
        check=False,
    )

def _rollback_incremental_state(conn: Connector, state: Optional[dict]):
    if not state:
        return
    if state["snar_existed"]:
        conn.run_cmd(f"mv -f {shlex.quote(state['snar_backup'])} {shlex.quote(state['snar_path'])}", check=False)
    else:
        conn.run_cmd(f"rm -f {shlex.quote(state['snar_path'])}", check=False)
    if state["inc_count_existed"]:
        conn.run_cmd(f"mv -f {shlex.quote(state['inc_count_backup'])} {shlex.quote(state['inc_count_path'])}", check=False)
    else:
        conn.run_cmd(f"rm -f {shlex.quote(state['inc_count_path'])}", check=False)

def do_tar_backup(task: dict, conn: Connector, ts: str) -> str:
    tmp_dir = conn.get_tmp_dir()
    safe_name = safe_task_name(task["name"])
    tar_path = f"{tmp_dir}/{ts}_{safe_name}.tar.gz"
    includes = _split_paths(task.get("include", ""))
    excludes = _split_paths(task.get("exclude", ""))
    inc_part = ""
    if task.get("incremental"):
        state = _prepare_incremental_state(conn, tmp_dir, safe_name, ts)
        task["_incremental_state"] = state
        snar_path = state["snar_path"]
        inc_count_path = state["inc_count_path"]
        current_inc = read_remote_int(conn, inc_count_path)
        if current_inc >= task.get("inc_count", 7):
            conn.run_cmd(f"rm -f {shlex.quote(snar_path)}")
            current_inc = 0
        inc_part = f"--listed-incremental={shlex.quote(snar_path)}"
        tar_path = f"{tmp_dir}/{ts}_{safe_name}_inc{current_inc}.tar.gz"
    exc_part = " ".join([f"--exclude={shlex.quote(x)}" for x in excludes if x])
    inc_list = " ".join([shlex.quote(x) for x in includes if x])
    cmd = shell_cmd(f"tar --absolute-names {inc_part} -czpf {shlex.quote(tar_path)} {exc_part} {inc_list}")
    logger.info(messages.MSG_RUNNING_TAR)
    conn.run_cmd(cmd)
    if task.get("incremental"):
        write_remote_int(conn, inc_count_path, current_inc + 1)
    logger.info(messages.MSG_TAR_COMPLETED.format(tar_path))
    return tar_path

def do_robocopy_backup(task: dict, conn: Connector, ts: str) -> str:
    is_windows = os.name == "nt"
    tmp_dir = conn.get_tmp_dir()
    safe_name = safe_task_name(task["name"])
    includes = _split_paths(task.get("include", ""))
    excludes = _split_paths(task.get("exclude", ""))
    src_path = includes[0].strip() if includes else ""
    if os.path.isfile(src_path):
        src_dir, file_mask = os.path.split(src_path)
        recursive_part = ""
    else:
        src_dir, file_mask = src_path, "*.*"
        recursive_part = "/E"
    out_dir = os.path.join(tmp_dir, f"{ts}_{safe_name}")
    tar_path = f"{out_dir}.tar.gz"
    if is_windows and not os.path.exists(out_dir): os.makedirs(out_dir, exist_ok=True)
    xd_part = ""
    xf_part = ""
    if excludes:
        exclude_dirs = []
        exclude_files = []
        for item in excludes:
            item = item.strip()
            if not item:
                continue
            if os.path.isfile(item):
                exclude_files.append(item)
            else:
                exclude_dirs.append(item)
        if exclude_dirs:
            xd_part = "/XD " + " ".join(f'"{win_path(x)}"' for x in exclude_dirs)
        if exclude_files:
            xf_part = "/XF " + " ".join(f'"{win_path(x)}"' for x in exclude_files)
    robo_opts = conn.target.get("robocopy_opts") or ""
    robo_cmd = f'robocopy "{win_path(src_dir)}" "{win_path(out_dir)}" "{file_mask}" {recursive_part} /R:3 /W:2 {xd_part} {xf_part} {robo_opts}'
    logger.info(messages.MSG_RUNNING_ROBOCOPY.format(robo_cmd))
    conn.run_cmd(robo_cmd, check=True, success_codes=list(range(8)))
    tar_cmd = f'tar -czf "{win_path(tar_path)}" -C "{win_path(out_dir)}" .'
    logger.info(messages.MSG_RUNNING_WIN_TAR.format(tar_cmd))
    conn.run_cmd(tar_cmd)
    if is_windows: conn.run_cmd(f'rmdir /S /Q "{win_path(out_dir)}"')
    else: conn.run_cmd(f"rm -rf {shlex.quote(out_dir)}")
    logger.info(messages.MSG_ROBOCOPY_COMPLETED.format(tar_path))
    return tar_path

def do_gpg_encrypt(task: dict, conn: Connector, remote_path: str, pubkey_path: str, ts: str) -> str:
    is_windows = (conn.target.get("backend_connect") == "local-windows")
    safe_name = safe_task_name(task["name"])
    remote_key = f"{conn.get_tmp_dir()}\\{ts}_{safe_name}.asc" if is_windows else f"{conn.get_tmp_dir()}/{ts}_{safe_name}.asc"
    result_path = remote_path + ".gpg"
    conn.copy_to_target(pubkey_path, remote_key)
    if is_windows:
        win_key = win_path(remote_key)
        win_file = win_path(remote_path)
        win_result = win_path(result_path)
        script = f'gpg --batch --yes --always-trust --output "{win_result}" --encrypt --recipient-file "{win_key}" "{win_file}"'
        verify_cmd = f'if not exist "{win_result}" exit /b 2'
    else:
        script = (
            f"gpg --batch --yes --always-trust --output {shlex.quote(result_path)} "
            f"--encrypt --recipient-file {shlex.quote(remote_key)} {shlex.quote(remote_path)}"
        )
        verify_cmd = f"test -f {shlex.quote(result_path)}"
    logger.info(messages.MSG_RUNNING_GPG)
    conn.run_cmd(script)
    conn.run_cmd(verify_cmd)
    if is_windows:
        conn.run_cmd(f'del /Q "{win_path(remote_key)}"', check=False)
        conn.run_cmd(f'del /Q "{win_path(remote_path)}"', check=False)
    else:
        conn.run_cmd(f"rm -f {shlex.quote(remote_key)} {shlex.quote(remote_path)}", check=False)
    logger.info(messages.MSG_GPG_COMPLETED.format(result_path))
    return result_path

def do_split(conn: Connector, remote_path: str, size_mb: int) -> List[str]:
    """Разбиение архива на части. Если size_mb <= 0, возвращает пустой список."""
    logger.info(messages.MSG_RUNNING_SPLIT.format(size_mb))
    if size_mb <= 0:
        logger.info("Пропуск split: size_mb <= 0")
        return []
    is_windows = (conn.target.get("backend_connect") == "local-windows")
    bytes_count = size_mb * 1000000
    parts_prefix = remote_path + ".part"
    if is_windows:
        def ps_quote(value: str) -> str:
            return "'" + win_path(value).replace("'", "''") + "'"

        script_path = os.path.join(
            conn.get_tmp_dir(),
            f"split_{datetime.datetime.now().strftime('%H%M%S_%f')}.ps1",
        )
        script = (
            f"$size = {bytes_count}\n"
            f"$inputPath = {ps_quote(remote_path)}\n"
            f"$partsPrefix = {ps_quote(parts_prefix)}\n"
            "$inputStream = [System.IO.File]::OpenRead($inputPath)\n"
            "try {\n"
            "    $buffer = New-Object byte[] $size\n"
            "    $count = 0\n"
            "    while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {\n"
            "        $partPath = $partsPrefix + $count.ToString('000')\n"
            "        $out = [System.IO.File]::Create($partPath)\n"
            "        try { $out.Write($buffer, 0, $read) } finally { $out.Close() }\n"
            "        $count++\n"
            "    }\n"
            "} finally {\n"
            "    $inputStream.Close()\n"
            "}\n"
        )
        with open(script_path, "w", encoding="utf-8-sig") as f:
            f.write(script)
        try:
            conn.run_cmd(f'powershell -NoProfile -ExecutionPolicy Bypass -File "{win_path(script_path)}"')
        finally:
            if os.path.exists(script_path):
                try:
                    os.remove(script_path)
                except Exception:
                    pass
    else:
        tmp_prefix = remote_path + ".split_tmp_"
        conn.run_cmd(f"split -b {bytes_count} -a 3 {shlex.quote(remote_path)} {shlex.quote(tmp_prefix)}")
        rename_script = (
            "set -e; "
            "i=0; "
            f"for f in {shlex.quote(tmp_prefix)}*; do "
            f"new=$(printf '%s%03d' {shlex.quote(parts_prefix)} \"$i\"); "
            'mv "$f" "$new"; '
            "i=$((i+1)); "
            "done"
        )
        conn.run_cmd(f"sh -c {shlex.quote(rename_script)}")
    parts = []
    if is_windows:
        parent, base = os.path.dirname(remote_path), os.path.basename(parts_prefix)
        for f in os.listdir(parent):
            if f.startswith(base): parts.append(os.path.join(parent, f))
        parts = sorted(parts)
        if not parts:
            raise RuntimeError(f"Split не создал частей для архива: {remote_path}")
        for part in parts:
            if not os.path.isfile(part) or os.path.getsize(part) <= 0:
                raise FileNotFoundError(f"Часть split не создана или пуста: {part}")
        conn.run_cmd(f'del /Q "{win_path(remote_path)}"')
    else:
        res = conn.run_cmd(f"ls -1 {shlex.quote(parts_prefix)}*")
        for line in res.stdout.splitlines():
            if line.strip(): parts.append(line.strip())
        parts = sorted(parts)
        if not parts:
            raise RuntimeError(f"Split не создал частей для архива: {remote_path}")
        for part in parts:
            conn.run_cmd(f"test -s {shlex.quote(part)}")
        conn.run_cmd(f"rm -f {shlex.quote(remote_path)}")
    logger.info(messages.MSG_SPLIT_COMPLETED.format(len(parts)))
    return parts

def run_backup_job(task: dict, target: dict, pre_script=None, post_script=None, gpg_pubkey_path=None, backup_dir=None) -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    conn = get_connector(target)
    completed = False
    try:
        if pre_script:
            logger.info(messages.MSG_RUNNING_PRE_SCRIPT)
            conn.execute_script(pre_script["path"], pre_script["name"], task["name"], "windows" in target["backend_connect"], ts)
            logger.info(messages.MSG_PRE_SCRIPT_COMPLETED)
        if target["backend_copy"] == "robocopy-tar": remote_file = do_robocopy_backup(task, conn, ts)
        else: remote_file = do_tar_backup(task, conn, ts)
        if task.get("encrypt") and gpg_pubkey_path: remote_file = do_gpg_encrypt(task, conn, remote_file, gpg_pubkey_path, ts)
        parts = [remote_file]
        if task.get("split") and task.get("split_size_mb10"): parts = do_split(conn, remote_file, task["split_size_mb10"])
        if not parts:
            raise RuntimeError("Не найдено файлов для загрузки после создания архива.")
        if not os.path.exists(backup_dir): os.makedirs(backup_dir, exist_ok=True)
        local_files = []
        for part in parts:
            local_dst = os.path.join(backup_dir, os.path.basename(part))
            try:
                logger.info(messages.MSG_DOWNLOADING.format(part, local_dst))
                conn.copy_from_target(part, local_dst)
                if not os.path.isfile(local_dst) or os.path.getsize(local_dst) <= 0:
                    raise FileNotFoundError(f"Локальный файл не создан или пуст после загрузки: {local_dst}")
                local_files.append(local_dst)
                logger.info(messages.MSG_DOWNLOAD_COMPLETED.format(local_dst))
            except Exception as e:
                logger.error(f"Error downloading {part}: {e}")
                raise
        for part in parts:
            if "windows" in target["backend_connect"]: conn.run_cmd(f'del /Q "{win_path(part)}"')
            else: conn.run_cmd(f"rm -f {shlex.quote(part)}")
        if post_script:
            logger.info(messages.MSG_RUNNING_POST_SCRIPT)
            conn.execute_script(post_script["path"], post_script["name"], task["name"], "windows" in target["backend_connect"], ts)
            logger.info(messages.MSG_POST_SCRIPT_COMPLETED)
        completed = True
        return ";".join(local_files)
    finally:
        state = task.get("_incremental_state")
        if completed:
            _cleanup_incremental_state(conn, state)
        else:
            _rollback_incremental_state(conn, state)

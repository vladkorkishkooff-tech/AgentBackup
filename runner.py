import os
import shlex
import subprocess
import shutil
import datetime
import logging
import traceback
from typing import Dict, List, Optional, Tuple

import messages

logger = logging.getLogger("agent.runner")

# ==========================================
# Connectors
# ==========================================
class Connector:
    def __init__(self, target: dict):
        self.target = dict(target)
        self.ip = self.target.get("host")
        self.port = self.target.get("port") or 22
        self.ssh_key = self.target.get("ssh_key_path", "")

    def run_cmd(self, cmd: str, check=True) -> subprocess.CompletedProcess: 
        raise NotImplementedError
    def copy_to_target(self, local_path: str, remote_path: str): 
        raise NotImplementedError
    def copy_from_target(self, remote_path: str, local_path: str): 
        raise NotImplementedError
    def get_tmp_dir(self) -> str: 
        return "/var/tmp"
    
    def execute_script(self, script_path: str, script_display_name: str, task_name: str, is_windows: bool, ts: str):
        """Копирует файл скрипта с диска агента на целевой хост и выполняет (имя на стороне цели: ts + task)."""
        if not script_path or not os.path.isfile(script_path):
            raise FileNotFoundError(f"Скрипт не найден: {script_path}")
        safe_task = "".join(c if c.isalnum() else "_" for c in task_name)
        _, ext = os.path.splitext(script_path)
        if not ext:
            ext = ".bat" if is_windows else ".sh"
        if is_windows:
            remote_script_path = f"{self.get_tmp_dir()}\\{ts}_{safe_task}{ext}"
        else:
            remote_script_path = f"{self.get_tmp_dir()}/{ts}_{safe_task}{ext}"

        execution_error = None
        try:
            self.copy_to_target(script_path, remote_script_path)
            if is_windows:
                self.run_cmd(f'icacls "{remote_script_path}" /grant "%USERNAME%:RX"')
                self.run_cmd(f'cmd.exe /c "{remote_script_path}"')
            else:
                self.run_cmd(f"chmod +x {shlex.quote(remote_script_path)} && {shlex.quote(remote_script_path)}")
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
        
    def run_cmd(self, cmd: str, check=True) -> subprocess.CompletedProcess:
        logger.info(f"[WinLocal] RUN: {cmd}")
        # Use shell=True for internal cmd commands
        proc = subprocess.Popen(f"cmd.exe /c {cmd}", text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=True)
        logger.info(f"[WinLocal] Process started with PID: {proc.pid}")
        stdout, stderr = proc.communicate()
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, cmd, stdout, stderr)
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
        
    def copy_to_target(self, local_path: str, remote_path: str):
        d, f = os.path.split(os.path.abspath(local_path))
        rd, rf = os.path.split(os.path.abspath(remote_path))
        cmd = f'robocopy "{d}" "{rd}" "{f}" /R:3 /W:2'
        logger.info(f"[WinLocal] CP TO: {cmd}")
        res = self.run_cmd(cmd, check=False)
        if res.returncode > 7: # Robocopy success codes are 0-7
            raise subprocess.CalledProcessError(res.returncode, cmd, res.stdout, res.stderr)
        if f.lower() != rf.lower():
            self.run_cmd(f'move /Y "{os.path.join(rd, f)}" "{remote_path}"')

    def copy_from_target(self, remote_path: str, local_path: str):
        rd, rf = os.path.split(os.path.abspath(remote_path))
        d, f = os.path.split(os.path.abspath(local_path))
        cmd = f'robocopy "{rd}" "{d}" "{rf}" /R:3 /W:2'
        logger.info(f"[WinLocal] CP FROM: {cmd}")
        res = self.run_cmd(cmd, check=False)
        if res.returncode > 7:
            raise subprocess.CalledProcessError(res.returncode, cmd, res.stdout, res.stderr)
        if rf.lower() != f.lower():
            self.run_cmd(f'move /Y "{os.path.join(d, rf)}" "{local_path}"')

class LocalLinuxConnector(Connector):
    def run_cmd(self, cmd: str, check=True) -> subprocess.CompletedProcess:
        logger.info(f"[LinLocal] RUN: {cmd}")
        proc = subprocess.Popen(["bash", "-lc", cmd], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        logger.info(f"[LinLocal] Process started with PID: {proc.pid}")
        stdout, stderr = proc.communicate()
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, cmd, stdout, stderr)
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)

    def copy_to_target(self, local_path: str, remote_path: str):
        bconn = self.target["backend_connect"]
        if bconn == "local-linux-cp":
            opts = self.target.get("cp_opts", "")
            cmd = f"cp {opts} {shlex.quote(local_path)} {shlex.quote(remote_path)}"
        else:
            opts = self.target.get("rsync_opts", "")
            cmd = f"rsync {opts} {shlex.quote(local_path)} {shlex.quote(remote_path)}"
        self.run_cmd(cmd)

    def copy_from_target(self, remote_path: str, local_path: str):
        bconn = self.target["backend_connect"]
        if bconn == "local-linux-cp":
            opts = self.target.get("cp_opts", "")
            cmd = f"cp {opts} {shlex.quote(remote_path)} {shlex.quote(local_path)}"
        else:
            opts = self.target.get("rsync_opts", "")
            cmd = f"rsync {opts} {shlex.quote(remote_path)} {shlex.quote(local_path)}"
        self.run_cmd(cmd)

class SshLinuxConnector(Connector):
    def _ssh_base_opts(self, is_scp=False) -> str:
        key_part = ""
        if self.target.get("ssh_key_path"):
            key_part = f"-i {shlex.quote(self.target['ssh_key_path'])}"
        
        port_opt = "-P" if is_scp else "-p"
        port = self.port if self.port is not None else 22
        return f"{port_opt} {port} -o BatchMode=yes -o StrictHostKeyChecking=accept-new {key_part}"

    def run_cmd(self, cmd: str, check=True) -> subprocess.CompletedProcess:
        opts = self._ssh_base_opts(is_scp=False)
        ssh_opts = self.target.get("ssh_opts") or ""
        opts += f" {ssh_opts}"
        
        target_str = f"{self.target['user']}@{self.ip}"
        inner_cmd = f"bash -lc {shlex.quote(cmd)}"
        
        if os.name == 'nt':
            full_cmd = f'ssh {opts} {target_str} "{inner_cmd}"'
        else:
            full_cmd = f"ssh {opts} {target_str} {shlex.quote(inner_cmd)}"
            
        logger.info(f"[SSH] RUN: {full_cmd}")
        proc = subprocess.Popen(full_cmd, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        logger.info(f"[SSH] Process started with PID: {proc.pid}")
        stdout, stderr = proc.communicate()
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, full_cmd, stdout, stderr)
        return subprocess.CompletedProcess(full_cmd, proc.returncode, stdout, stderr)

    def copy_to_target(self, local_path: str, remote_path: str):
        bconn = self.target["backend_connect"]
        target_str = f"{self.target['user']}@{self.ip}"
        
        if bconn == "ssh-linux-scp":
            opts = self._ssh_base_opts(is_scp=True)
            scp_opts = self.target.get("scp_opts") or ""
            if os.name == 'nt':
                full = f'scp -O {opts} {scp_opts} "{local_path}" {target_str}:"{remote_path}"'
            else:
                full = f"scp -O {opts} {scp_opts} {shlex.quote(local_path)} {target_str}:{shlex.quote(remote_path)}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)
        elif bconn == "ssh-linux-sftp":
            opts = self._ssh_base_opts(is_scp=False) # sftp uses -P (uppercase) too!
            opts = opts.replace("-p ", "-P ") # Quick fix
            sftp_opts = self.target.get("sftp_opts") or ""
            if os.name == 'nt':
                full = f'echo put "{local_path}" "{remote_path}" | sftp {opts} {sftp_opts} {target_str}'
            else:
                full = f"echo 'put {shlex.quote(local_path)} {shlex.quote(remote_path)}' | sftp {opts} {sftp_opts} {target_str}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)
        elif bconn == "ssh-linux-rsync":
            opts = self._ssh_base_opts(is_scp=False)
            rsync_opts = self.target.get("rsync_opts") or ""
            ssh_part = f"ssh {opts}"
            if os.name == 'nt':
                full = f'rsync -av {rsync_opts} -e "{ssh_part}" "{local_path}" {target_str}:"{remote_path}"'
            else:
                full = f"rsync -av {rsync_opts} -e \"{ssh_part}\" {shlex.quote(local_path)} {target_str}:{shlex.quote(remote_path)}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)

    def copy_from_target(self, remote_path: str, local_path: str):
        bconn = self.target["backend_connect"]
        target_str = f"{self.target['user']}@{self.ip}"
        
        if bconn == "ssh-linux-scp":
            opts = self._ssh_base_opts(is_scp=True)
            scp_opts = self.target.get("scp_opts") or ""
            if os.name == 'nt':
                full = f'scp -O {opts} {scp_opts} {target_str}:"{remote_path}" "{local_path}"'
            else:
                full = f"scp -O {opts} {scp_opts} {target_str}:{shlex.quote(remote_path)} {shlex.quote(local_path)}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)
        elif bconn == "ssh-linux-sftp":
            opts = self._ssh_base_opts(is_scp=False).replace("-p ", "-P ")
            sftp_opts = self.target.get("sftp_opts") or ""
            if os.name == 'nt':
                full = f'echo get "{remote_path}" "{local_path}" | sftp {opts} {sftp_opts} {target_str}'
            else:
                full = f"echo 'get {shlex.quote(remote_path)} {shlex.quote(local_path)}' | sftp {opts} {sftp_opts} {target_str}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)
        elif bconn == "ssh-linux-rsync":
            opts = self._ssh_base_opts(is_scp=False)
            rsync_opts = self.target.get("rsync_opts") or ""
            ssh_part = f"ssh {opts}"
            if os.name == 'nt':
                full = f'rsync -av {rsync_opts} -e "{ssh_part}" {target_str}:"{remote_path}" "{local_path}"'
            else:
                full = f"rsync -av {rsync_opts} -e \"{ssh_part}\" {target_str}:{shlex.quote(remote_path)} {shlex.quote(local_path)}"
            logger.info(f"[SSH-CP] CMD: {full}")
            proc = subprocess.Popen(full, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            logger.info(f"[SSH-CP] Process started with PID: {proc.pid}")
            stdout, stderr = proc.communicate()
            if proc.returncode != 0:
                raise subprocess.CalledProcessError(proc.returncode, full, stdout, stderr)

def get_connector(target: dict) -> Connector:
    target = dict(target)
    bconn = target["backend_connect"]
    if bconn == "local-windows":
        return LocalWindowsConnector(target)
    elif bconn in ("local-linux-cp", "local-linux-rsync"):
        return LocalLinuxConnector(target)
    else:
        return SshLinuxConnector(target)


# ==========================================
# Archivers
# ==========================================

def get_job_state_paths(task_name: str, tmp_dir: str) -> tuple[str, str]:
    safe_name = "".join(c if c.isalnum() else "_" for c in task_name)
    return f"{tmp_dir}/{safe_name}.snar", f"{tmp_dir}/{safe_name}_inc_count"

def read_remote_int(conn: Connector, path: str, default=0) -> int:
    script = f'cat {shlex.quote(path)} 2>/dev/null || echo {default}'
    cp = conn.run_cmd(script)
    out = (cp.stdout or "").strip()
    if not out: return default
    s = out.splitlines()[-1]
    try: return int(s.strip())
    except: return default

def write_remote_int(conn: Connector, path: str, value: int):
    script = f"printf '%s' {shlex.quote(str(int(value)))} > {shlex.quote(path)}"
    conn.run_cmd(script, check=True)

def do_tar_backup(task: dict, conn: Connector, ts: str) -> str:
    tmp_dir = conn.get_tmp_dir()
    safe_name = "".join(c if c.isalnum() else "_" for c in task["name"])
    snar_path, seq_path = get_job_state_paths(task["name"], tmp_dir)
    
    includes = [p for p in task["include"].split(";") if p.strip()]
    excludes = [p for p in task["exclude"].split(";") if p.strip()] if task["exclude"] else []
    
    inc_seq = 0
    if task["incremental"]:
        inc_seq = read_remote_int(conn, seq_path, 0)
        if task["inc_count"] is not None and inc_seq >= task["inc_count"]:
            inc_seq = 0
            conn.run_cmd(f"rm -f {shlex.quote(snar_path)}")
        tar_name = f"{ts}_{safe_name}_inc{inc_seq}.tar.gz"
        inc_opt = f"--listed-incremental={shlex.quote(snar_path)}"
    else:
        tar_name = f"{ts}_{safe_name}.tar.gz"
        inc_opt = ""
        
    tar_path = f"{tmp_dir}/{tar_name}"
    include_parts = " ".join(shlex.quote(p) for p in includes)
    
    eparts = []
    seen = set()
    for p in excludes:
        p = p.strip()
        if not p: continue
        # TZ requires specific exclude format
        eparts.append(f"--exclude={shlex.quote(p)}")
    exclude_parts = " ".join(eparts)
    
    # Exact command structure from TZ
    cmd = f"tar --absolute-names -czpf {shlex.quote(tar_path)} {inc_opt} {exclude_parts} {include_parts}"
    
    logger.info(messages.MSG_RUNNING_TAR)
    conn.run_cmd(cmd)
    
    if task["incremental"]:
        write_remote_int(conn, seq_path, inc_seq + 1)
        
    return tar_path

def do_robocopy_backup(task: dict, conn: Connector, ts: str) -> str:
    is_windows = conn.target["backend_connect"] == "local-windows"
    tmp_dir = conn.get_tmp_dir()
    safe_name = "".join(c if c.isalnum() else "_" for c in task["name"])
    
    includes = [p for p in task["include"].split(";") if p.strip()]
    excludes = [p for p in task["exclude"].split(";") if p.strip()] if task["exclude"] else []
    
    if not includes:
        raise ValueError("Include paths empty")
        
    # Robocopy logic according to TZ
    src_dir = includes[0].strip()
    out_dir = os.path.join(tmp_dir, f"{ts}_{safe_name}")
    tar_path = f"{out_dir}.tar.gz"
    
    xd_part = ""
    if excludes:
        xd_part = "/XD " + " ".join(f'"{x}"' for x in excludes)
        
    robo_opts = conn.target.get("robocopy_opts") or ""
    robo_cmd = f'robocopy "{src_dir}" "{out_dir}" *.* /E {xd_part} /R:3 /W:2 {robo_opts}'
    logger.info(messages.MSG_RUNNING_ROBOCOPY.format(robo_cmd))
    robo_res = conn.run_cmd(robo_cmd, check=False) # Robocopy returns non-zero on success often
    if robo_res.returncode > 7:
        raise subprocess.CalledProcessError(
            robo_res.returncode,
            robo_cmd,
            robo_res.stdout,
            robo_res.stderr or messages.MSG_ROBOCOPY_FAILED.format(robo_res.returncode),
        )
    
    tar_cmd = f'tar -czf "{tar_path}" -C "{out_dir}" .'
    logger.info(messages.MSG_RUNNING_WIN_TAR.format(tar_cmd))
    conn.run_cmd(tar_cmd)
    
    # Cleanup temp dir (using connector to be safe)
    if is_windows:
        conn.run_cmd(f'rmdir /S /Q "{out_dir}"')
    else:
        conn.run_cmd(f"rm -rf {shlex.quote(out_dir)}")
    
    return tar_path

# ==========================================
# Encryption and Splitting
# ==========================================

def do_gpg_encrypt(task: dict, conn: Connector, remote_tar_path: str, gpg_pubkey_path: str, ts: str) -> str:
    tmp_dir = conn.get_tmp_dir()
    is_windows = conn.target["backend_connect"] == "local-windows"
    
    if task["encrypt"]:
        if not gpg_pubkey_path or not os.path.exists(gpg_pubkey_path):
            raise ValueError(f"Шифрование включено, но GPG-ключ не найден или не указан: {gpg_pubkey_path}")
        
        safe_name = "".join(c if c.isalnum() else "_" for c in task["name"])
        remote_pubkey_tmp = os.path.join(tmp_dir, f"{ts}_{safe_name}.asc") if is_windows else f"{tmp_dir}/{ts}_{safe_name}.asc"
        conn.copy_to_target(gpg_pubkey_path, remote_pubkey_tmp)
    
    remote_gpg_path = remote_tar_path + ".gpg"
    
    logger.info(messages.MSG_RUNNING_GPG)
    if is_windows:
        # Use temp GNUPGHOME to not touch user keyring
        # Note: del of pubkey is done via separate run_cmd after script execution
        # because cmd.exe /c cannot reliably run multi-line scripts inline
        script = f"""
set "GNUPGHOME=%TEMP%\\gnupg_tmp_{ts}"
if not exist "%GNUPGHOME%" mkdir "%GNUPGHOME%"
gpg --batch --import "{remote_pubkey_tmp}"
for /f "tokens=10 delims=:" %%a in ('gpg --batch --with-colons --list-keys ^| findstr /C:"fpr"') do set FP=%%a
gpg --batch --yes --trust-model always --output "{remote_gpg_path}" --encrypt --recipient %FP% "{remote_tar_path}"
rmdir /S /Q "%GNUPGHOME%"
echo {remote_gpg_path}
"""
    else:
        script = f"""
set -euo pipefail
GNUPGHOME="$(mktemp -d)"
export GNUPGHOME
chmod 700 "$GNUPGHOME"
gpg --batch --import {shlex.quote(remote_pubkey_tmp)} >/dev/null 2>&1
FP="$(gpg --batch --with-colons --list-keys | awk -F: '$1=="fpr" {{print $10; exit}}')"
gpg --batch --yes --trust-model always --output {shlex.quote(remote_gpg_path)} --encrypt --recipient "$FP" {shlex.quote(remote_tar_path)}
rm -rf "$GNUPGHOME"
rm -f {shlex.quote(remote_pubkey_tmp)}
echo {shlex.quote(remote_gpg_path)}
"""

    cp = conn.run_cmd(script)
    # On Windows, explicitly delete the pubkey after the script runs
    # (inline multi-line cmd.exe scripts may not execute all lines reliably)
    if is_windows and task["encrypt"]:
        conn.run_cmd(f'del /Q "{remote_pubkey_tmp}"', check=False)
    lines = [l for l in (cp.stdout or "").strip().splitlines() if l.strip()]
    return lines[-1] if lines else remote_gpg_path

def do_split(task: dict, conn: Connector, remote_path: str) -> List[str]:
    is_windows = conn.target["backend_connect"] == "local-windows"
    # TZ: "Размер архива, МБ -- максимальный размер архива, в МБ (по системе 1мб=10^6 байт). Заполняется если Разделять -- Да"
    size_mb = task.get("split_size_mb10") or 1
        
    logger.info(messages.MSG_RUNNING_SPLIT.format(size_mb))
    parts_prefix = f"{remote_path}.part"
    
    # 1MB = 1,000,000 bytes as per TZ
    bytes_count = size_mb * 1000000
    
    if is_windows:
        script = f"""
$size = {bytes_count}
$in = [System.IO.File]::OpenRead("{remote_path}")
$buffer = New-Object byte[] $size
$count = 0
while (($read = $in.Read($buffer, 0, $buffer.Length)) -gt 0) {{
    $partPath = "{parts_prefix}" + $count.ToString("000")
    $out = [System.IO.File]::Create($partPath)
    $out.Write($buffer, 0, $read)
    $out.Close()
    $count++
}}
$in.Close()
"""
        # Run powershell with the script
        conn.run_cmd(f'powershell -Command "& {{ {script} }}"')
        # We need to list files to know how many parts were created
        cp = conn.run_cmd(f'dir /B "{parts_prefix}*"')
        return [os.path.join(os.path.dirname(remote_path), f.strip()) for f in (cp.stdout or "").strip().splitlines() if f.strip()]
    else:
        script = f"""
set -euo pipefail
split -b {bytes_count} -d -a 3 {shlex.quote(remote_path)} {shlex.quote(parts_prefix)}
ls {shlex.quote(parts_prefix)}*
"""
        cp = conn.run_cmd(script)
        return [p.strip() for p in (cp.stdout or "").strip().splitlines() if p.strip()]

# ==========================================
# Main Flow
# ==========================================

def run_backup_job(task: dict, target: dict, pre_script: dict, post_script: dict, gpg_pubkey_path: str, backup_dir: str):
    task = dict(task)
    target = dict(target)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    conn = get_connector(target)
    is_windows = target["backend_connect"] == "local-windows"
    
    # 1. Pre-script
    if pre_script:
        logger.info(messages.MSG_RUNNING_PRE_SCRIPT)
        conn.execute_script(pre_script["path"], pre_script["name"], task["name"], is_windows, ts)

    # 2. Archive
    if target["backend_copy"] == "tar":
        final_remote_path = do_tar_backup(task, conn, ts)
    elif target["backend_copy"] == "robocopy-tar":
        final_remote_path = do_robocopy_backup(task, conn, ts)
    else:
        raise ValueError(f"Unknown backend_copy: {target['backend_copy']}")
        
    # 3. Encrypt
    if task["encrypt"]:
        tar_to_del = final_remote_path
        final_remote_path = do_gpg_encrypt(task, conn, final_remote_path, gpg_pubkey_path, ts)
        if is_windows:
            conn.run_cmd(f'del /Q "{tar_to_del}"')
        else:
            conn.run_cmd(f"rm -f {shlex.quote(tar_to_del)}")
        
    # 4. Split
    if task.get("split"):
        parts = do_split(task, conn, final_remote_path)
        # Cleanup unsplit file
        if is_windows:
            conn.run_cmd(f'del /Q "{final_remote_path}"')
        else:
            conn.run_cmd(f"rm -f {shlex.quote(final_remote_path)}")
    else:
        parts = [final_remote_path]
        
    # 5. Download
    os.makedirs(backup_dir, exist_ok=True)
    local_files = []
    for part in parts:
        local_dst = os.path.join(backup_dir, os.path.basename(part))
        try:
            logger.info(messages.MSG_DOWNLOADING.format(part, local_dst))
            conn.copy_from_target(part, local_dst)
            local_files.append(local_dst)
            # Cleanup part on remote
            if is_windows:
                conn.run_cmd(f'del /Q "{part}"')
            else:
                conn.run_cmd(f"rm -f {shlex.quote(part)}")
        except Exception as e:
            # Handle potential split part issues
            logger.error(f"Error downloading {part}: {e}")
            raise
    
    # 6. Post-script
    if post_script:
        logger.info(messages.MSG_RUNNING_POST_SCRIPT)
        conn.execute_script(post_script["path"], post_script["name"], task["name"], is_windows, ts)

    return local_files[0] if len(local_files) == 1 else local_files

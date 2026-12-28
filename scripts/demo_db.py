"""Start the loopback-only Windows demo database. Seed only a newly created instance."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import time

import pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "backend" / ".env"
BIN = Path(os.environ.get("RDG_MYSQL_BIN", r"C:\Program Files\MySQL\MySQL Server 8.0\bin"))
DEMO = ROOT / ".rdg-demo"
LEGACY = ROOT / ".git" / "rdg-demo"
PORT = 13306


def connect(user, password):
    return pymysql.connect(host="127.0.0.1", port=PORT, user=user, password=password, connect_timeout=2)


def start():
    config = dotenv_values(ENV)
    fresh = not ENV.exists()
    location = LEGACY if (LEGACY / "data").is_dir() else DEMO
    data = location / "data"
    server = [str(BIN / "mysqld.exe"), "--no-defaults", f"--datadir={data}"]
    if os.getenv("DATABASE_URL"):
        raise SystemExit("请移除当前终端的 DATABASE_URL 后再启动独立演示库。")
    if fresh:
        if location.exists():
            raise SystemExit("已有数据库或外部连接配置，请先恢复 backend/.env，未执行初始化。")
        location.mkdir(exist_ok=False)
        subprocess.run([*server, "--initialize-insecure"], check=True)
        password = secrets.token_hex(24)
        init = location / "init.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';", encoding="ascii")
        client = location / "client.ini"
        client.write_text(f"[client]\nuser=root\npassword={password}\nhost=127.0.0.1\n"
                          f"port={PORT}\nprotocol=tcp\n", encoding="ascii")
        server.append(f"--init-file={init}")
        username = "root"
    else:
        url = make_url(config.get("DATABASE_URL") or "mysql://localhost")
        if (url.host, url.port, url.database) != ("127.0.0.1", PORT, "research_data_guard"):
            raise SystemExit("已有 backend/.env 不是本地演示库配置，请使用普通启动模式。")
        if not data.is_dir():
            raise SystemExit("找不到演示库目录，请恢复数据目录后再启动。")
        username, password = url.username, url.password

    process = subprocess.Popen(
        [*server, "--bind-address=127.0.0.1", f"--port={PORT}", "--mysqlx=OFF", "--skip-log-bin"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    for _ in range(60):
        if process.poll() is not None:
            raise SystemExit(f"MySQL 启动失败，请查看 {data} 下的 .err 日志。")
        try:
            connection = connect(username, password)
            break
        except pymysql.OperationalError:
            time.sleep(0.5)
    else:
        raise SystemExit("演示库连接超时，请检查端口和数据库配置。")
    with connection:
        if not fresh:
            return
        with connection.cursor() as cursor:
            cursor.execute("SELECT @@datadir")
            if not data.samefile(cursor.fetchone()[0]):
                raise SystemExit("数据库目录不匹配，已取消导入。")
    init.unlink()
    cli = [str(BIN / "mysql.exe"), f"--defaults-file={client}", "--default-character-set=utf8mb4"]
    sql_dir = ROOT / "backend" / "sql"
    for name in (sql_dir / "bootstrap.txt").read_text(encoding="ascii").splitlines():
        subprocess.run(cli, input=(sql_dir / name).read_bytes(), stdout=subprocess.DEVNULL, check=True)

    accounts = (
        ("DATABASE_URL", "rdg_app"),
        ("READONLY_DATABASE_URL", "rdg_ai_ro"),
        ("LAB_ADMIN_DATABASE_URL", "rdg_lab_admin"),
        ("BACKUP_DATABASE_URL", "rdg_backup"),
        ("LAB_DEMO_DATABASE_URL", "rdg_lab_demo"),
    )
    lines = []
    with connect("root", password) as connection, connection.cursor() as cursor:
        for key, user in accounts:
            secret = secrets.token_hex(20)
            cursor.execute("ALTER USER %s@'localhost' IDENTIFIED BY %s", (user, secret))
            lines.append(f"{key}=mysql+pymysql://{user}:{secret}@127.0.0.1:{PORT}/research_data_guard?charset=utf8mb4")
    with ENV.open("x", encoding="utf-8") as output:
        print(*lines, "SECRET_KEY=" + secrets.token_hex(32), sep="\n", file=output)


def upgrade_demo():
    """仅在仓库自己的演示实例中升级，保留用户录入的业务数据。"""
    location = LEGACY if (LEGACY / "data").is_dir() else DEMO
    client = location / "client.ini"
    if not client.is_file():
        raise SystemExit("缺少本仓库演示库连接文件，无法确认实例归属。")
    cli = [str(BIN / "mysql.exe"), f"--defaults-file={client}", "--default-character-set=utf8mb4"]
    actual = subprocess.check_output([*cli, "-N", "-e", "SELECT @@datadir"]).decode().strip()
    if not (location / "data").samefile(actual):
        raise SystemExit("演示数据库目录不匹配，停止升级。")
    sql_dir = ROOT / "backend" / "sql"
    subprocess.run(cli, input=(sql_dir / "16_reviews.sql").read_bytes(), check=True)
    version = subprocess.check_output([
        *cli, "-N", "-e",
        "SELECT ROUTINE_COMMENT FROM information_schema.ROUTINES "
        "WHERE ROUTINE_SCHEMA='research_data_guard' AND ROUTINE_NAME='sp_publish_version'",
    ]).decode().strip()
    if version != "release_readiness_v1":
        subprocess.run(cli, input=(sql_dir / "17_publish_readiness.sql").read_bytes(), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--upgrade", "--upgrade-reviews", action="store_true")
    if parser.parse_args().upgrade:
        upgrade_demo()
    else:
        start()

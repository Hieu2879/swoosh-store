import argparse
import base64
import getpass
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import signal
import sqlite3
import sys
import threading
import time
import urllib.parse
import urllib.request
import unicodedata

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from datetime import date, datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

# Load local .env values without requiring third-party packages.
_env_file = Path(__file__).resolve().parent / ".env"
if _env_file.is_file():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _value = _line.split("=", 1)
            os.environ.setdefault(_key.strip(), _value.strip().strip("\"'"))

# Allow an explicit static/app root for Windows launchers and deployments.
# Default remains the directory containing this file.
_script_root = Path(__file__).resolve().parent
_configured_root = Path(os.environ.get("SWOOSH_ROOT", _script_root)).expanduser().resolve()

def _has_store_entry(folder: Path) -> bool:
    return (folder / "index.html").is_file() or (folder / "nike-store.html").is_file()

# Prefer a configured root only when it actually contains the storefront.
# Otherwise use the directory containing this server script. This prevents a
# stale SWOOSH_ROOT environment variable from making every page return 404.
if _has_store_entry(_configured_root):
    ROOT = _configured_root
elif _has_store_entry(_script_root):
    ROOT = _script_root
else:
    ROOT = _script_root
    for _candidate in sorted(_script_root.iterdir()) if _script_root.is_dir() else []:
        if _candidate.is_dir() and _has_store_entry(_candidate):
            ROOT = _candidate.resolve()
            break
DATABASE = Path(os.environ.get("SWOOSH_DB", ROOT / "data" / "swoosh.sqlite3"))
SESSION_SECONDS = 8 * 60 * 60
COOKIE_SECURE = os.environ.get("SWOOSH_COOKIE_SECURE") == "1"
TRUST_PROXY = os.environ.get("TRUST_PROXY", os.environ.get("SWOOSH_TRUST_PROXY", "0")) == "1"
DEFAULT_ADMIN_USERNAME = os.environ.get("SWOOSH_ADMIN_USERNAME", "dat67")
DEFAULT_ADMIN_PASSWORD = os.environ.get("SWOOSH_ADMIN_PASSWORD", "1192009TuanDat@")
SIZES = {38, 39, 40, 41, 42, 43, 44, 45}
INITIAL_PRODUCTS = [
    ("aj5", "Air Jordan 5", 210, 10, "#e5e0f0", [["#2b4a9a", "#111", "#fff"], ["#111", "#c4161c", "#eee"], ["#e8e8e8", "#222", "#777"]]),
    ("aj1", "Air Jordan 1 Low", 149, 10, "#f2e0eb", [["#d9d9d9", "#111", "#fff"], ["#f5f5f5", "#1b3a8a", "#fff"], ["#111", "#e03a2f", "#eee"]]),
    ("aj12", "Air Jordan 12 Retro", 189, 10, "#edf2d7", [["#f1f1f1", "#111", "#c9a227"]]),
    ("dunk", "Dunk Low", 115, 10, "#e5e5e5", [["#fff", "#1e7a46", "#fff"], ["#fff", "#111", "#fff"]]),
    ("af1", "Air Force 1", 125, 10, "#e8e0e9", [["#fff", "#fff", "#ddd"], ["#111", "#111", "#333"]]),
]
PRODUCT_FILTER_DATA = {
    "aj5": {
        "purpose": "Đi bộ, thời trang, bóng rổ",
        "terrain": "ROAD",
        "arch": "NORMAL_ARCH",
        "cushionTechnology": "Nike Air-Sole",
        "cushionLevel": "Medium",
        "gripScore": 4.0,
        "soleThicknessMm": 24.0,
        "discountPercent": 0,
        "colorNames": "xanh, đen, trắng, đỏ, nâu, xanh nhạt, tím",
        "stability": "Neutral",
        "weightGrams": 460,
        "sizesEU": list(range(38, 46)),
    },
    "aj1": {
        "purpose": "Đi bộ, thời trang, bóng rổ",
        "terrain": "ROAD",
        "arch": "NORMAL_ARCH",
        "cushionTechnology": "Nike Air-Sole",
        "cushionLevel": "Firm",
        "gripScore": 3.5,
        "soleThicknessMm": 20.0,
        "discountPercent": 0,
        "colorNames": "hồng, xanh lá, nâu, đen, trắng",
        "stability": "Neutral",
        "weightGrams": 390,
        "sizesEU": list(range(38, 46)),
    },
    "aj12": {
        "purpose": "Đi bộ, thời trang, bóng rổ",
        "terrain": "ROAD",
        "arch": "NORMAL_ARCH",
        "cushionTechnology": "Zoom Air",
        "cushionLevel": "Medium",
        "gripScore": 4.0,
        "soleThicknessMm": 27.0,
        "discountPercent": 0,
        "colorNames": "xanh lá, đỏ, xanh dương, trắng, nâu, đen",
        "stability": "Neutral",
        "weightGrams": 450,
        "sizesEU": list(range(38, 46)),
    },
    "dunk": {
        "purpose": "Đi bộ, thời trang, trượt ván",
        "terrain": "ROAD",
        "arch": "NORMAL_ARCH",
        "cushionTechnology": "Foam",
        "cushionLevel": "Firm",
        "gripScore": 3.5,
        "soleThicknessMm": 17.0,
        "discountPercent": 0,
        "colorNames": "xanh lá, trắng, đen, đỏ, nâu, xanh nhạt",
        "stability": "Neutral",
        "weightGrams": 430,
        "sizesEU": list(range(38, 46)),
    },
    "af1": {
        "purpose": "Đi bộ, thời trang, sử dụng hằng ngày",
        "terrain": "ROAD",
        "arch": "NORMAL_ARCH",
        "cushionTechnology": "Nike Air-Sole",
        "cushionLevel": "Medium",
        "gripScore": 3.5,
        "soleThicknessMm": 27.0,
        "discountPercent": 0,
        "colorNames": "trắng, đen",
        "stability": "Neutral",
        "weightGrams": 460,
        "sizesEU": list(range(38, 46)),
    },
}
LOGIN_ATTEMPTS = {}
LOGIN_LOCK = threading.Lock()

ALLOWED_STATIC_EXTENSIONS = {
    ".html", ".htm", ".css", ".js", ".png", ".jpg", ".jpeg",
    ".webp", ".svg", ".ico", ".txt", ".json", ".xml", ".woff2", ".woff"
}
FORBIDDEN_FILES = {
    "store_server.py", "swoosh.sqlite3", "README.md", "Dockerfile",
    "docker-compose.yml", "nginx.conf", ".env", ".gitignore", ".dockerignore"
}


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def connect_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE, timeout=15, factory=ClosingConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


def init_db():
    with connect_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                full_name TEXT,
                address TEXT,
                citizen_id TEXT,
                birth_date TEXT,
                email TEXT
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                csrf_token TEXT NOT NULL,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS products (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                price INTEGER NOT NULL CHECK (price > 0),
                stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
                active INTEGER NOT NULL DEFAULT 1,
                bg TEXT NOT NULL,
                colors TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                order_number TEXT NOT NULL UNIQUE,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                total INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                product_id TEXT NOT NULL,
                product_name TEXT NOT NULL,
                size INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS staff_roles (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                permissions TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS vouchers (
                code TEXT PRIMARY KEY COLLATE NOCASE,
                discount_type TEXT NOT NULL CHECK (discount_type IN ('percent', 'fixed')),
                discount_value INTEGER NOT NULL CHECK (discount_value > 0),
                min_total INTEGER NOT NULL DEFAULT 0 CHECK (min_total >= 0),
                starts_at TEXT,
                expires_at TEXT,
                usage_limit INTEGER,
                used_count INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                entity TEXT NOT NULL,
                entity_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                ip_address TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS loyalty_tiers (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                min_points INTEGER NOT NULL UNIQUE CHECK (min_points >= 0),
                benefits TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS loyalty_accounts (
                id INTEGER PRIMARY KEY,
                phone TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS product_media (
                id INTEGER PRIMARY KEY,
                filename TEXT NOT NULL UNIQUE,
                alt_text TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blog_articles (
                article_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                slug TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                thumbnail_url TEXT,
                author_id INTEGER REFERENCES users(id),
                status TEXT NOT NULL DEFAULT 'PUBLISHED',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shipping_addresses (
                address_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                recipient_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                province TEXT NOT NULL,
                district TEXT NOT NULL,
                ward TEXT NOT NULL,
                detailed_address TEXT NOT NULL,
                is_default INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS user_wishlists (
                wishlist_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                shoe_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, shoe_id)
            );
            CREATE TABLE IF NOT EXISTS runner_profiles (
                profile_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                weight_kg REAL,
                distance_code TEXT,
                terrain_code TEXT,
                arch_code TEXT,
                budget_code TEXT,
                goal TEXT,
                foot_length_mm REAL,
                foot_width_mm REAL,
                arch_type TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS recommendation_sessions (
                session_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                weight_kg REAL,
                distance_code TEXT,
                terrain_code TEXT,
                arch_code TEXT,
                budget_code TEXT,
                recommendations TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS return_requests (
                request_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
                customer_phone TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS exchange_requests (
                request_id INTEGER PRIMARY KEY,
                order_item_id INTEGER NOT NULL UNIQUE REFERENCES order_items(id) ON DELETE CASCADE,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                customer_phone TEXT NOT NULL,
                product_id TEXT NOT NULL,
                old_size INTEGER NOT NULL,
                new_size INTEGER NOT NULL,
                new_color TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        for column in ("full_name", "address", "citizen_id", "birth_date", "phone_number", "email"):
            if column not in user_columns:
                db.execute(f"ALTER TABLE users ADD COLUMN {column} TEXT")
        if "role_id" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN role_id INTEGER REFERENCES staff_roles(id)")
        product_columns = {row["name"] for row in db.execute("PRAGMA table_info(products)")}
        for column, definition in (
            ("brand", "TEXT NOT NULL DEFAULT 'Nike'"),
            ("gender", "TEXT"),
            ("material", "TEXT"),
            ("toe_width_mm", "REAL"),
            ("foot_width_mm", "REAL"),
        ):
            if column not in product_columns:
                db.execute(f"ALTER TABLE products ADD COLUMN {column} {definition}")
        order_columns = {row["name"] for row in db.execute("PRAGMA table_info(orders)")}
        for column, definition in (
            ("voucher_code", "TEXT"),
            ("discount", "INTEGER NOT NULL DEFAULT 0"),
            ("points_awarded", "INTEGER NOT NULL DEFAULT 0"),
            ("payment_method", "TEXT NOT NULL DEFAULT 'COD'"),
        ):
            if column not in order_columns:
                db.execute(f"ALTER TABLE orders ADD COLUMN {column} {definition}")
        runner_columns = {row["name"] for row in db.execute("PRAGMA table_info(runner_profiles)")}
        for column in ("goal TEXT", "foot_length_mm REAL", "foot_width_mm REAL", "arch_type TEXT"):
            name, definition = column.split(" ", 1)
            if name not in runner_columns:
                db.execute(f"ALTER TABLE runner_profiles ADD COLUMN {name} {definition}")
        db.execute(
            "INSERT OR IGNORE INTO staff_roles (id, name, permissions) VALUES (1, 'Nhân viên bán hàng', ?)",
            (json.dumps(["orders.read", "orders.update"]),),
        )
        db.execute("UPDATE users SET role_id=1 WHERE role='staff' AND role_id IS NULL")
        db.executemany(
            "INSERT OR IGNORE INTO loyalty_tiers (name, min_points, benefits) VALUES (?, ?, ?)",
            [
                ("Đồng", 0, "Tích điểm cho mỗi đơn hàng hoàn tất."),
                ("Bạc", 500, "Ưu đãi dành cho khách hàng thân thiết."),
                ("Vàng", 1500, "Ưu đãi đặc biệt dành cho thành viên Vàng."),
            ],
        )
        db.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS users_staff_citizen_id
               ON users(citizen_id) WHERE role='staff' AND citizen_id IS NOT NULL"""
        )
        for product_id, name, price, stock, bg, colors in INITIAL_PRODUCTS:
            db.execute(
                """INSERT OR IGNORE INTO products (id, name, price, stock, bg, colors)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (product_id, name, price, stock, bg, json.dumps(colors)),
            )
        default_admin = db.execute(
            "SELECT id FROM users WHERE username=?", (DEFAULT_ADMIN_USERNAME,)
        ).fetchone()
        if not default_admin:
            db.execute(
                """INSERT INTO users
                   (username, password_hash, role, active, created_at, full_name)
                   VALUES (?, ?, 'admin', 1, ?, ?)""",
                (
                    DEFAULT_ADMIN_USERNAME,
                    password_hash(DEFAULT_ADMIN_PASSWORD),
                    datetime.now(timezone.utc).isoformat(),
                    "Nguyen Duc Tuan Dat",
                ),
            )
        else:
            db.execute(
                "UPDATE users SET role='admin', active=1 WHERE id=?",
                (default_admin["id"],),
            )
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))


def password_hash(password):
    salt = secrets.token_bytes(16)
    result = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${result.hex()}"


def password_matches(password, stored):
    try:
        algorithm, salt_hex, digest_hex = stored.split("$", 2)
        if algorithm != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def validate_staff_profile(data, required=False):
    fields = ("full_name", "address", "citizen_id", "birth_date")
    profile = {}
    for field in fields:
        value = data.get(field)
        if value is None and not required:
            continue
        if not isinstance(value, str):
            raise ValueError("Vui lòng nhập đầy đủ họ tên, địa chỉ, số CCCD và ngày sinh.")
        value = value.strip()
        if field == "full_name" and not 2 <= len(value) <= 100:
            raise ValueError("Họ tên phải có từ 2 đến 100 ký tự.")
        if field == "address" and not 5 <= len(value) <= 200:
            raise ValueError("Địa chỉ phải có từ 5 đến 200 ký tự.")
        if field == "citizen_id" and not re.fullmatch(r"[0-9]{12}", value):
            raise ValueError("Số CCCD phải gồm đúng 12 chữ số.")
        if field == "birth_date":
            try:
                parsed_date = date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Ngày sinh không hợp lệ.") from exc
            if parsed_date.isoformat() != value or parsed_date < date(1900, 1, 1) or parsed_date > date.today():
                raise ValueError("Ngày sinh phải từ năm 1900 đến hiện tại.")
        profile[field] = value
    if required and len(profile) != len(fields):
        raise ValueError("Vui lòng nhập đầy đủ họ tên, địa chỉ, số CCCD và ngày sinh.")
    return profile


def create_user(username, password, role, profile=None, role_id=None):
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username):
        raise ValueError("Tên đăng nhập phải có 3–40 ký tự: chữ, số, dấu chấm, gạch ngang hoặc gạch dưới.")
    if len(password) < 12 or len(password) > 256:
        raise ValueError("Mật khẩu phải có từ 12 đến 256 ký tự.")
    if role not in {"admin", "staff"}:
        raise ValueError("Vai trò tài khoản không hợp lệ.")
    profile = validate_staff_profile(profile or {}, required=role == "staff")
    with connect_db() as db:
        try:
            if role == "staff":
                role_id = 1 if role_id is None else role_id
                if not db.execute("SELECT 1 FROM staff_roles WHERE id=?", (role_id,)).fetchone():
                    raise ValueError("Vai trò nhân viên không tồn tại.")
            db.execute(
                """INSERT INTO users
                   (username, password_hash, role, created_at, full_name, address, citizen_id, birth_date, role_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    username, password_hash(password), role, datetime.now(timezone.utc).isoformat(),
                    profile.get("full_name"), profile.get("address"), profile.get("citizen_id"),
                    profile.get("birth_date"), role_id if role == "staff" else None,
                ),
            )
        except sqlite3.IntegrityError as exc:
            if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                raise ValueError("Tên đăng nhập đã tồn tại.") from exc
            if role == "staff":
                raise ValueError("Số CCCD đã được sử dụng cho nhân viên khác.") from exc
            raise ValueError("Tên đăng nhập đã tồn tại.") from exc


def prompt_admin_passwords(gui=False):
    # 1. Environment variable
    env_pass = os.environ.get("SWOOSH_ADMIN_PASSWORD") or os.environ.get("ADMIN_PASSWORD")
    if env_pass:
        return env_pass

    # 2. Try Tkinter if explicitly requested and GUI is available
    if gui and os.environ.get("DISPLAY"):
        try:
            import tkinter as tk
            from tkinter import messagebox, simpledialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                p1 = simpledialog.askstring("Tạo tài khoản Admin", "Nhập mật khẩu (tối thiểu 12 ký tự):", show="*", parent=root)
                if not p1:
                    raise SystemExit("Đã hủy tạo tài khoản Admin.")
                p2 = simpledialog.askstring("Tạo tài khoản Admin", "Nhập lại mật khẩu để xác nhận:", show="*", parent=root)
                if not p2:
                    raise SystemExit("Đã hủy tạo tài khoản Admin.")
                if p1 != p2:
                    messagebox.showerror("Không khớp", "Hai mật khẩu không giống nhau.", parent=root)
                    raise SystemExit("Mật khẩu xác nhận không khớp.")
                return p1
            finally:
                root.destroy()
        except Exception:
            pass

    # 3. Terminal prompt (getpass)
    try:
        if sys.stdin.isatty():
            p1 = getpass.getpass("Nhập mật khẩu Admin (tối thiểu 12 ký tự): ")
            p2 = getpass.getpass("Nhập lại mật khẩu để xác nhận: ")
        else:
            p1 = sys.stdin.readline().strip()
            p2 = p1
        if p1 != p2:
            raise SystemExit("Mật khẩu xác nhận không khớp.")
        return p1
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("\nĐã hủy tạo tài khoản Admin.")


def product_json(row):
    product = {
        "id": row["id"],
        "name": row["name"],
        "price": row["price"],
        "stock": row["stock"],
        "active": bool(row["active"]),
        "bg": row["bg"],
        "colors": json.loads(row["colors"]),
    }
    product.update({
        "brand": row["brand"] if "brand" in row.keys() else "Nike",
        "gender": row["gender"] if "gender" in row.keys() else None,
        "material": row["material"] if "material" in row.keys() else None,
        "toeWidthMm": row["toe_width_mm"] if "toe_width_mm" in row.keys() else None,
        "footWidthMm": row["foot_width_mm"] if "foot_width_mm" in row.keys() else None,
    })
    product.update(PRODUCT_FILTER_DATA.get(row["id"], {}))
    product["originalPrice"] = product["price"]
    return product


RUNNER_BUDGET_RANGES = {
    "UNDER_1M": (0, 1000),
    "1M_2M": (1000, 2000),
    "2M_3M": (2000, 3000),
    "OVER_4M": (4000, None),
}
RUNNER_DISTANCE_CODES = {"5K", "10K", "HALF_MARATHON", "MARATHON"}
RUNNER_TERRAIN_CODES = {"ROAD", "TRAIL", "TRACK", "TREADMILL"}
RUNNER_ARCH_CODES = {
    "NORMAL_ARCH", "LOW_ARCH", "HIGH_ARCH", "FLAT_FEET", "WIDE_FEET", "NARROW_FEET"
}


def recommend_running_shoes(products, weight_kg, distance_code, terrain_code, arch_code, budget_code):
    budget_min, budget_max = RUNNER_BUDGET_RANGES[budget_code]
    distance_is_long = distance_code in {"HALF_MARATHON", "MARATHON"}
    recommendations = []

    for product in products:
        specs = PRODUCT_FILTER_DATA.get(product["id"], {})
        score = 40
        terrain_matches = specs.get("terrain") == terrain_code
        arch_matches = specs.get("arch") == arch_code
        price = product["price"]
        budget_matches = price >= budget_min and (budget_max is None or price <= budget_max)
        cushioning = specs.get("cushionLevel", "")
        shoe_weight = specs.get("weightGrams")

        score += 15 if terrain_matches else -15
        score += 15 if arch_matches else -10
        score += 15 if budget_matches else -15

        if distance_is_long:
            score += 12 if cushioning == "Medium" else -5
        else:
            score += 6 if cushioning in {"Firm", "Medium"} else 0

        if weight_kg >= 80:
            score += 8 if cushioning == "Medium" else -4
        elif weight_kg <= 55 and isinstance(shoe_weight, (int, float)):
            score += 8 if shoe_weight <= 430 else 2
        else:
            score += 5 if cushioning == "Medium" else 2

        recommendations.append({
            "shoeCode": product["id"],
            "shoeName": product["name"],
            "brand": "Nike",
            "price": price * 1000,
            "score": max(0, min(100, score)),
            "weightReason": (
                f"Khối lượng tham khảo {shoe_weight} g."
                if isinstance(shoe_weight, (int, float))
                else "Chưa có dữ liệu khối lượng."
            ),
            "distanceReason": (
                f"Đệm {cushioning or 'chưa có dữ liệu'} "
                f"{'được ưu tiên cho cự ly dài.' if distance_is_long else 'phù hợp để cân nhắc cho cự ly ngắn.'}"
            ),
            "terrainReason": (
                "Địa hình sản phẩm khớp lựa chọn."
                if terrain_matches else "Địa hình sản phẩm chưa khớp lựa chọn."
            ),
            "archReason": (
                "Kiểu vòm chân khớp thông số sản phẩm."
                if arch_matches else "Kiểu bàn chân chưa khớp thông số hiện có."
            ),
            "budgetReason": (
                "Giá nằm trong ngân sách đã chọn."
                if budget_matches else "Giá nằm ngoài ngân sách đã chọn."
            ),
        })

    return sorted(
        recommendations,
        key=lambda item: (-item["score"], item["price"], item["shoeName"]),
    )[:3]


def normalize_filter_text(value):
    normalized = unicodedata.normalize("NFKD", str(value)).casefold().replace("đ", "d")
    return "".join(char for char in normalized if not unicodedata.combining(char))


def product_filter_number(query, name):
    values = query.get(name, [])
    if not values or not values[0].strip():
        return None
    try:
        number = float(values[0])
    except ValueError as exc:
        raise APIError(400, f"Giá trị bộ lọc {name} không hợp lệ.") from exc
    if not math.isfinite(number) or number < 0:
        raise APIError(400, f"Giá trị bộ lọc {name} không hợp lệ.")
    return number


def filter_products(products, query):
    text_filters = {
        "name": lambda product: f"{product['name']} {product['id']}",
        "brand": lambda product: product.get("brand", ""),
        "purpose": lambda product: product.get("purpose", ""),
        "color": lambda product: product.get("colorNames", ""),
        "material": lambda product: product.get("material", ""),
    }
    for field, get_value in text_filters.items():
        value = query.get(field, [""])[0].strip()
        if value:
            terms = [normalize_filter_text(term) for term in value.split(",") if term.strip()]
            products = [
                product for product in products
                if any(term in normalize_filter_text(get_value(product)) for term in terms)
            ]

    for field in ("gender", "terrain", "arch", "cushionTechnology", "cushionLevel", "stability"):
        value = query.get(field, [""])[0].strip()
        if value:
            normalized = normalize_filter_text(value)
            products = [
                product for product in products
                if normalize_filter_text(product.get(field, "")) == normalized
            ]

    numeric_filters = (
        ("minGrip", "gripScore", "min"),
        ("minSoleThickness", "soleThicknessMm", "min"),
        ("maxSoleThickness", "soleThicknessMm", "max"),
        ("minDiscount", "discountPercent", "min"),
        ("maxDiscount", "discountPercent", "max"),
        ("maxPrice", "price", "max"),
        ("maxWeight", "weightGrams", "max"),
        ("minToeWidth", "toeWidthMm", "min"),
        ("maxToeWidth", "toeWidthMm", "max"),
        ("minFootWidth", "footWidthMm", "min"),
        ("maxFootWidth", "footWidthMm", "max"),
        ("sizeEU", "sizesEU", "contains"),
    )
    for query_key, product_key, comparison in numeric_filters:
        target = product_filter_number(query, query_key)
        if target is None:
            continue
        if query_key == "maxPrice":
            target /= 1000
        if comparison == "min":
            products = [
                product for product in products
                if product.get(product_key) is not None and product[product_key] >= target
            ]
        elif comparison == "max":
            products = [
                product for product in products
                if product.get(product_key) is not None and product[product_key] <= target
            ]
        else:
            products = [
                product for product in products
                if target in product.get(product_key, [])
            ]
    in_stock = query.get("inStock", [""])[0].strip()
    if in_stock:
        if in_stock != "1":
            raise APIError(400, "Giá trị bộ lọc inStock không hợp lệ.")
        products = [product for product in products if product.get("stock", 0) > 0]

    sort_by = query.get("sortBy", ["name"])[0].strip()
    if sort_by == "price_desc":
        products.sort(key=lambda product: (-product["price"], product["name"]))
    elif sort_by == "price_asc":
        products.sort(key=lambda product: (product["price"], product["name"]))
    elif sort_by == "name":
        products.sort(key=lambda product: product["name"].casefold())
    else:
        raise APIError(400, "Kiểu sắp xếp sản phẩm không hợp lệ.")
    return products


def order_json(db, row):
    items = db.execute(
        "SELECT id, product_id, product_name, size, quantity, unit_price FROM order_items WHERE order_id = ?",
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "number": row["order_number"],
        "customerName": row["customer_name"],
        "phone": row["phone"],
        "address": row["address"],
        "note": row["note"],
        "total": row["total"],
        "status": row["status"],
        "createdAt": row["created_at"],
        "voucherCode": row["voucher_code"],
        "discount": row["discount"],
        "paymentMethod": row["payment_method"] if "payment_method" in row.keys() else "COD",
        "items": [dict(item) for item in items],
    }


def record_activity(db, actor, action, entity, entity_id="", ip_address=""):
    db.execute(
        """INSERT INTO activity_logs
           (actor, action, entity, entity_id, created_at, ip_address)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (actor or "Khách", action, entity, str(entity_id), datetime.now(timezone.utc).isoformat(), ip_address),
    )


def voucher_discount(db, code, subtotal):
    if not code:
        return None, 0
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{3,30}", code.strip()):
        raise APIError(400, "Mã voucher không hợp lệ.")
    voucher = db.execute("SELECT * FROM vouchers WHERE code=? COLLATE NOCASE", (code.strip(),)).fetchone()
    now = datetime.now(timezone.utc).isoformat()
    if (
        not voucher or not voucher["active"]
        or (voucher["starts_at"] and voucher["starts_at"] > now)
        or (voucher["expires_at"] and voucher["expires_at"] < now)
        or (voucher["usage_limit"] is not None and voucher["used_count"] >= voucher["usage_limit"])
    ):
        raise APIError(400, "Voucher không tồn tại, đã hết hạn hoặc đã hết lượt sử dụng.")
    if subtotal < voucher["min_total"]:
        raise APIError(400, f"Đơn hàng cần đạt tối thiểu {voucher['min_total']:,} ₫ để dùng mã này.")
    discount = (
        subtotal * voucher["discount_value"] // 100
        if voucher["discount_type"] == "percent"
        else voucher["discount_value"]
    )
    return voucher, min(subtotal, discount)


def validate_voucher_data(data, code=None):
    code = code or data.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{3,30}", code.strip()):
        raise APIError(400, "Mã voucher phải gồm 3–30 ký tự chữ, số, gạch ngang hoặc gạch dưới.")
    discount_type = data.get("discountType")
    value = data.get("discountValue")
    min_total = data.get("minTotal", 0)
    usage_limit = data.get("usageLimit")
    active = data.get("active", True)
    if discount_type not in {"percent", "fixed"}:
        raise APIError(400, "Loại giảm giá không hợp lệ.")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise APIError(400, "Giá trị giảm giá phải là số nguyên dương.")
    if discount_type == "percent" and value > 100:
        raise APIError(400, "Mức giảm theo phần trăm không được vượt quá 100%.")
    if isinstance(min_total, bool) or not isinstance(min_total, int) or min_total < 0:
        raise APIError(400, "Giá trị đơn hàng tối thiểu không hợp lệ.")
    if usage_limit is not None and (
        isinstance(usage_limit, bool) or not isinstance(usage_limit, int) or usage_limit < 1
    ):
        raise APIError(400, "Giới hạn lượt sử dụng phải là số nguyên dương.")
    if not isinstance(active, bool):
        raise APIError(400, "Trạng thái voucher không hợp lệ.")
    parsed_dates = {}
    for field in ("startsAt", "expiresAt"):
        value_date = data.get(field) or None
        if value_date is not None:
            if not isinstance(value_date, str):
                raise APIError(400, "Thời hạn voucher không hợp lệ.")
            try:
                parsed = datetime.fromisoformat(value_date)
            except ValueError as exc:
                raise APIError(400, "Thời hạn voucher không hợp lệ.") from exc
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            value_date = parsed.astimezone(timezone.utc).isoformat()
        parsed_dates[field] = value_date
    if (
        parsed_dates["startsAt"] and parsed_dates["expiresAt"]
        and parsed_dates["startsAt"] >= parsed_dates["expiresAt"]
    ):
        raise APIError(400, "Ngày hết hạn phải sau ngày bắt đầu.")
    return {
        "code": code.strip().upper(),
        "discount_type": discount_type,
        "discount_value": value,
        "min_total": min_total,
        "starts_at": parsed_dates["startsAt"],
        "expires_at": parsed_dates["expiresAt"],
        "usage_limit": usage_limit,
        "active": int(active),
    }


class StoreHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'",
        )
        # Dynamic Cache-Control
        path = unquote(urlsplit(self.path).path)
        if path.startswith("/images/"):
            self.send_header("Cache-Control", "public, max-age=604800, stale-while-revalidate=86400")
        elif path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        elif path in ("/robots.txt", "/sitemap.xml", "/favicon.ico"):
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def client_ip(self):
        if TRUST_PROXY:
            forwarded = self.headers.get("X-Forwarded-For")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def send_json(self, status, payload, headers=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if headers:
            for name, value in headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise APIError(400, "Độ dài dữ liệu không hợp lệ.") from exc
        if length < 1 or length > 1024 * 1024:
            raise APIError(413, "Dữ liệu gửi lên quá lớn hoặc bị thiếu.")
        try:
            data = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise APIError(400, "Dữ liệu JSON không hợp lệ.") from exc
        if not isinstance(data, dict):
            raise APIError(400, "Dữ liệu gửi lên không hợp lệ.")
        return data

    def cookie_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return ""
        morsel = cookie.get("swoosh_session")
        return morsel.value if morsel else ""

    def current_session(self):
        token = self.cookie_token()
        if not token:
            return None
        with connect_db() as db:
            row = db.execute(
                """SELECT sessions.token_hash, sessions.csrf_token, sessions.user_id,
                          sessions.expires_at, users.username, users.role, users.active,
                          users.role_id, users.phone_number, users.full_name, users.email
                   FROM sessions LEFT JOIN users ON users.id = sessions.user_id
                   WHERE sessions.token_hash = ? AND sessions.expires_at > ?""",
                (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
            ).fetchone()
        if not row:
            return None
        if row["user_id"] and not row["active"]:
            return None
        return row

    def make_session(self, user_id=None):
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        expires = int(time.time()) + SESSION_SECONDS
        with connect_db() as db:
            db.execute(
                "INSERT INTO sessions (token_hash, csrf_token, user_id, expires_at) VALUES (?, ?, ?, ?)",
                (hashlib.sha256(token.encode()).hexdigest(), csrf, user_id, expires),
            )
        is_https = COOKIE_SECURE or (self.headers.get("X-Forwarded-Proto") == "https")
        cookie = f"swoosh_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_SECONDS}"
        if is_https:
            cookie += "; Secure"
        return csrf, cookie

    def require_csrf(self, session):
        supplied = self.headers.get("X-CSRF-Token", "")
        if not supplied or not hmac.compare_digest(supplied, session["csrf_token"]):
            raise APIError(403, "Phiên gửi biểu mẫu hết hạn. Hãy tải lại trang rồi thử lại.")

    def require_role(self, *roles):
        session = self.current_session()
        if not session or not session["user_id"]:
            raise APIError(401, "Vui lòng đăng nhập.")
        if session["role"] not in roles:
            raise APIError(403, "Tài khoản không có quyền thực hiện thao tác này.")
        return session

    def require_permission(self, permission):
        session = self.require_role("admin", "staff")
        if session["role"] == "admin":
            return session
        if not session["role_id"]:
            raise APIError(403, "Tài khoản chưa được gán vai trò.")
        with connect_db() as db:
            row = db.execute(
                "SELECT permissions FROM staff_roles WHERE id=?",
                (session["role_id"],),
            ).fetchone()
        permissions = json.loads(row["permissions"]) if row else []
        if permission not in permissions:
            raise APIError(403, "Vai trò của bạn không có quyền thực hiện thao tác này.")
        return session

    def session_user(self, session):
        if session["role"] == "staff" and session["username"].startswith("google-customer-"):
            return {"username": session["full_name"] or session["email"], "fullName": session["full_name"] or "", "phone": "", "email": session["email"] or "", "role": "customer"}
        if session["role"] == "staff" and session["phone_number"]:
            return {
                "username": session["full_name"] or session["username"],
                "fullName": session["full_name"] or "",
                "phone": session["phone_number"] or "",
                "email": session["email"] or "",
                "role": "customer",
            }
        user = {"username": session["username"], "role": session["role"]}
        if session["role"] == "customer":
            user["phone"] = session["phone_number"]
            user["fullName"] = session["full_name"]
            user["email"] = session["email"] or ""
        if session["role"] == "staff":
            with connect_db() as db:
                row = db.execute(
                    "SELECT permissions FROM staff_roles WHERE id=?",
                    (session["role_id"],),
                ).fetchone()
            user["permissions"] = json.loads(row["permissions"]) if row else []
        return user

    def login_rate_limited(self):
        now = time.monotonic()
        address = self.client_ip()
        with LOGIN_LOCK:
            attempts = [stamp for stamp in LOGIN_ATTEMPTS.get(address, []) if now - stamp < 300]
            LOGIN_ATTEMPTS[address] = attempts
            if len(attempts) >= 10:
                return True
            attempts.append(now)
        return False

    def do_HEAD(self):
        self.do_GET(head_only=True)

    def do_GET(self, head_only=False):
        path = unquote(urlsplit(self.path).path)
        try:
            # Health check endpoint
            if path in ("/api/health", "/healthz"):
                self.send_json(200, {"status": "ok", "time": datetime.now(timezone.utc).isoformat()})
                return
            if path == "/api/google/config":
                client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
                self.send_json(200, {"enabled": bool(client_id), "clientId": client_id})
                return
            if path == "/api/store/payment-config":
                self.send_json(200, {
                    "phone": os.environ.get("SWOOSH_STORE_PHONE", ""),
                    "email": os.environ.get("SWOOSH_STORE_EMAIL", ""),
                    "bankName": os.environ.get("SWOOSH_BANK_NAME", ""),
                    "bankBin": os.environ.get("SWOOSH_BANK_BIN", ""),
                    "accountNumber": os.environ.get("SWOOSH_BANK_ACCOUNT_NUMBER", "0896031805"),
                    "accountName": os.environ.get("SWOOSH_BANK_ACCOUNT_NAME", ""),
                })
                return

            # SEO: robots.txt
            if path == "/robots.txt":
                robots = (
                    "User-agent: *\n"
                    "Allow: /\n"
                    "Disallow: /api/\n"
                    "Disallow: /data/\n"
                    "Sitemap: /sitemap.xml\n"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(robots)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(robots)
                return

            # SEO: sitemap.xml
            if path == "/sitemap.xml":
                sitemap = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                    '  <url><loc>/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>\n'
                    '  <url><loc>/#collection</loc><changefreq>weekly</changefreq><priority>0.8</priority></url>\n'
                    '  <url><loc>/#about</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>\n'
                    '  <url><loc>/#policies</loc><changefreq>monthly</changefreq><priority>0.3</priority></url>\n'
                    '</urlset>\n'
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(sitemap)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(sitemap)
                return

            if path == "/api/session":
                session = self.current_session()
                if session:
                    self.send_json(200, {
                        "csrfToken": session["csrf_token"],
                        "user": (
                            self.session_user(session)
                            if session["user_id"] else None
                        ),
                    })
                else:
                    csrf, cookie = self.make_session()
                    self.send_json(200, {"csrfToken": csrf, "user": None}, {"Set-Cookie": cookie})
                return
            if path == "/api/blog":
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT article_id, title, slug, category, content, thumbnail_url,
                                  status, created_at
                           FROM blog_articles WHERE status='PUBLISHED'
                           ORDER BY created_at DESC, article_id DESC"""
                    ).fetchall()
                articles = []
                for row in rows:
                    item = dict(row)
                    item["content_preview"] = item["content"][:220]
                    item["author_name"] = "Swoosh Store"
                    articles.append(item)
                self.send_json(200, {"articles": articles})
                return
            if path.startswith("/api/blog/"):
                slug = unquote(path.rsplit("/", 1)[-1])
                with connect_db() as db:
                    row = db.execute(
                        "SELECT * FROM blog_articles WHERE slug=? AND status='PUBLISHED'",
                        (slug,),
                    ).fetchone()
                if not row:
                    raise APIError(404, "Không tìm thấy bài blog.")
                article = dict(row)
                article["author_name"] = "Swoosh Store"
                self.send_json(200, {"article": article})
                return
            if path == "/api/admin/blog":
                session = self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute(
                        "SELECT * FROM blog_articles ORDER BY created_at DESC, article_id DESC"
                    ).fetchall()
                self.send_json(200, {"articles": [dict(row) for row in rows]})
                return
            if path == "/api/customer/profile":
                session = self.require_role("customer", "staff")
                with connect_db() as db:
                    row = db.execute(
                        "SELECT id AS user_id, username, full_name, phone_number, email, created_at "
                        "FROM users WHERE id=?",
                        (session["user_id"],),
                    ).fetchone()
                if not row:
                    raise APIError(404, "Không tìm thấy tài khoản.")
                item = dict(row)
                item["avatar_url"] = None
                item["phone_number"] = item["phone_number"] or ""
                item["email"] = item["email"] or ""
                self.send_json(200, item)
                return
            if path == "/api/customer/addresses":
                session = self.require_role("customer", "staff")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT address_id AS id, recipient_name, phone, province, district,
                                  ward, detailed_address, is_default
                           FROM shipping_addresses WHERE user_id=? 
                           ORDER BY is_default DESC, address_id DESC""",
                        (session["user_id"],),
                    ).fetchall()
                self.send_json(200, {"addresses": [dict(row) for row in rows]})
                return
            if path == "/api/customer/orders":
                session = self.require_role("customer", "staff")
                with connect_db() as db:
                    rows = db.execute(
                        "SELECT * FROM orders WHERE phone=? ORDER BY id DESC",
                        (session["phone_number"],),
                    ).fetchall()
                    orders = [order_json(db, row) for row in rows]
                self.send_json(200, {"orders": orders})
                return
            if path == "/api/customer/wishlist":
                session = self.require_role("customer", "staff")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT wishlist.shoe_id AS id, products.name,
                                  products.price, wishlist.created_at
                           FROM user_wishlists wishlist
                           JOIN products ON products.id=wishlist.shoe_id
                           WHERE wishlist.user_id=? ORDER BY wishlist.created_at DESC""",
                        (session["user_id"],),
                    ).fetchall()
                self.send_json(200, {"products": [dict(row) for row in rows]})
                return
            if path == "/api/runner/catalogs":
                self.send_json(200, {
                    "terrains": [
                        {"code": "ROAD", "name": "Đường nhựa"},
                        {"code": "TRAIL", "name": "Đường mòn"},
                        {"code": "TRACK", "name": "Đường sân"},
                        {"code": "TREADMILL", "name": "Máy chạy"},
                    ],
                    "arches": [
                        {"code": "NORMAL_ARCH", "name": "Vòm chân bình thường"},
                        {"code": "LOW_ARCH", "name": "Vòm chân thấp"},
                        {"code": "HIGH_ARCH", "name": "Vòm chân cao"},
                        {"code": "FLAT_FEET", "name": "Bàn chân bẹt"},
                        {"code": "WIDE_FEET", "name": "Bàn chân bè"},
                        {"code": "NARROW_FEET", "name": "Bàn chân thon"},
                    ],
                    "cushionTechnologies": [
                        {"name": name}
                        for name in sorted({
                            item["cushionTechnology"]
                            for item in PRODUCT_FILTER_DATA.values()
                        })
                    ],
                    "distances": [
                        {"code": "5K", "name": "5 km"},
                        {"code": "10K", "name": "10 km"},
                        {"code": "HALF_MARATHON", "name": "Nửa marathon"},
                        {"code": "MARATHON", "name": "Marathon"},
                    ],
                    "budgets": [
                        {"code": "UNDER_1M", "name": "Dưới 1 triệu"},
                        {"code": "1M_2M", "name": "1–2 triệu"},
                        {"code": "2M_3M", "name": "2–3 triệu"},
                        {"code": "OVER_4M", "name": "Trên 4 triệu"},
                    ],
                })
                return
            if path == "/api/runner/profile":
                session = self.require_role("customer", "staff")
                with connect_db() as db:
                    rows = db.execute(
                        "SELECT * FROM runner_profiles WHERE user_id=? ORDER BY profile_id DESC",
                        (session["user_id"],),
                    ).fetchall()
                self.send_json(200, {"profiles": [dict(row) for row in rows]})
                return
            if path.startswith("/api/guides/"):
                guide_type = path.rsplit("/", 1)[-1]
                guides = {
                    "HOW_TO_MEASURE_FOOT": "Đặt chân lên tờ giấy, đánh dấu điểm xa nhất ở gót và ngón chân dài nhất. Đo khoảng cách theo milimét, đo cả hai chân và chọn số đo lớn hơn.",
                    "HOW_TO_DETERMINE_ARCH": "Dấu chân gần như đầy đủ thường là vòm thấp hoặc bàn chân bẹt; dấu chân có khoảng trống vừa phải thường là vòm bình thường; dấu chân chỉ nối hẹp ở giữa thường là vòm cao.",
                }
                if guide_type not in guides:
                    raise APIError(404, "Không tìm thấy hướng dẫn.")
                self.send_json(200, {"content": guides[guide_type], "title": "Hướng dẫn chọn giày"})
                return
            if path == "/api/products":
                query = parse_qs(urlsplit(self.path).query)
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM products WHERE active = 1 ORDER BY name").fetchall()
                products = filter_products([product_json(row) for row in rows], query)
                self.send_json(200, {"products": products})
                return
            if path == "/api/admin/products":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM products ORDER BY name").fetchall()
                self.send_json(200, {"products": [product_json(row) for row in rows]})
                return
            if path == "/api/admin/users":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT users.id, users.username, users.role, users.active, users.created_at,
                                  users.full_name, users.address, users.citizen_id, users.birth_date,
                                  users.role_id, staff_roles.name AS role_name
                           FROM users LEFT JOIN staff_roles ON staff_roles.id=users.role_id
                           ORDER BY users.role, users.username"""
                    ).fetchall()
                self.send_json(200, {"users": [dict(row) for row in rows]})
                return
            if path == "/api/admin/customers":
                self.require_role("admin")
                query = parse_qs(urlsplit(self.path).query)
                search = query.get("q", [""])[0].strip()
                with connect_db() as db:
                    rows = db.execute(
                        """WITH ranked_orders AS (
                               SELECT phone, customer_name, created_at,
                                      ROW_NUMBER() OVER (PARTITION BY phone ORDER BY id DESC) AS position
                               FROM orders
                           ),
                           customer_totals AS (
                               SELECT phone, COUNT(*) AS order_count,
                                      SUM(CASE WHEN status!='cancelled' THEN total ELSE 0 END) AS total_spent,
                                      MAX(created_at) AS last_order_at
                               FROM orders GROUP BY phone
                           )
                           SELECT totals.phone,
                                  ranked.customer_name AS full_name,
                                  totals.order_count,
                                  totals.total_spent,
                                  totals.last_order_at,
                                  COALESCE(accounts.points, 0) AS points,
                                  (SELECT name FROM loyalty_tiers
                                   WHERE min_points<=COALESCE(accounts.points, 0)
                                   ORDER BY min_points DESC LIMIT 1) AS tier_name
                           FROM customer_totals AS totals
                           JOIN ranked_orders AS ranked
                             ON ranked.phone=totals.phone AND ranked.position=1
                           LEFT JOIN loyalty_accounts AS accounts ON accounts.phone=totals.phone
                           WHERE (?='' OR totals.phone LIKE ? OR ranked.customer_name LIKE ?)
                           ORDER BY totals.last_order_at DESC LIMIT 500""",
                        (search, f"%{search}%", f"%{search}%"),
                    ).fetchall()
                self.send_json(200, {"customers": [dict(row) for row in rows]})
                return
            if path == "/api/admin/revenue":
                self.require_role("admin")
                query = parse_qs(urlsplit(self.path).query)
                start_text = query.get("from", [""])[0]
                end_text = query.get("to", [""])[0]
                try:
                    start_date = date.fromisoformat(start_text)
                    end_date = date.fromisoformat(end_text)
                except ValueError as exc:
                    raise APIError(400, "Ngày bắt đầu và ngày kết thúc không hợp lệ.") from exc
                if start_date.isoformat() != start_text or end_date.isoformat() != end_text:
                    raise APIError(400, "Ngày phải theo định dạng YYYY-MM-DD.")
                if end_date < start_date:
                    raise APIError(400, "Ngày kết thúc phải từ ngày bắt đầu trở đi.")
                vietnam_today = (datetime.now(timezone.utc) + timedelta(hours=7)).date()
                if end_date > vietnam_today:
                    raise APIError(400, "Ngày kết thúc không thể nằm trong tương lai.")
                if (end_date - start_date).days > 365:
                    raise APIError(400, "Mỗi lần thống kê chỉ hỗ trợ tối đa 366 ngày.")

                start_utc = (
                    datetime.combine(start_date, datetime.min.time()) - timedelta(hours=7)
                ).replace(tzinfo=timezone.utc).isoformat()
                end_utc = (
                    datetime.combine(end_date + timedelta(days=1), datetime.min.time())
                    - timedelta(hours=7)
                ).replace(tzinfo=timezone.utc).isoformat()
                with connect_db() as db:
                    summary = db.execute(
                        """SELECT
                               COALESCE(SUM(CASE WHEN status='completed' THEN total ELSE 0 END), 0)
                                   AS revenue,
                               SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END)
                                   AS completed_order_count,
                               COALESCE(AVG(CASE WHEN status='completed' THEN total END), 0)
                                   AS average_order_value,
                               COALESCE(SUM(CASE WHEN status IN ('confirmed','shipping')
                                                   THEN total ELSE 0 END), 0)
                                   AS in_progress_revenue,
                               SUM(CASE WHEN status IN ('confirmed','shipping') THEN 1 ELSE 0 END)
                                   AS in_progress_order_count
                           FROM orders
                           WHERE datetime(created_at)>=datetime(?) AND datetime(created_at)<datetime(?)""",
                        (start_utc, end_utc),
                    ).fetchone()
                    daily_rows = db.execute(
                        """SELECT date(created_at, '+7 hours') AS day,
                                  SUM(total) AS revenue, COUNT(*) AS order_count
                           FROM orders
                           WHERE status='completed'
                             AND datetime(created_at)>=datetime(?) AND datetime(created_at)<datetime(?)
                           GROUP BY date(created_at, '+7 hours')
                           ORDER BY day""",
                        (start_utc, end_utc),
                    ).fetchall()
                self.send_json(200, {
                    "from": start_text,
                    "to": end_text,
                    "revenue": summary["revenue"],
                    "completedOrderCount": summary["completed_order_count"] or 0,
                    "averageOrderValue": round(summary["average_order_value"] or 0),
                    "inProgressRevenue": summary["in_progress_revenue"],
                    "inProgressOrderCount": summary["in_progress_order_count"] or 0,
                    "daily": [dict(row) for row in daily_rows],
                })
                return
            if path == "/api/orders":
                self.require_permission("orders.read")
                query = parse_qs(urlsplit(self.path).query)
                search = query.get("q", [""])[0].strip()
                status = query.get("status", [""])[0]
                if status and status not in {"pending", "confirmed", "shipping", "completed", "cancelled"}:
                    raise APIError(400, "Trạng thái lọc không hợp lệ.")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT * FROM orders
                           WHERE (?='' OR status=?)
                             AND (?='' OR order_number LIKE ? OR customer_name LIKE ? OR phone LIKE ?)
                           ORDER BY id DESC LIMIT 500""",
                        (status, status, search, f"%{search}%", f"%{search}%", f"%{search}%"),
                    ).fetchall()
                    orders = [order_json(db, row) for row in rows]
                self.send_json(200, {"orders": orders})
                return
            if path == "/api/vouchers":
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT code, discount_type, discount_value, min_total, starts_at, expires_at
                           FROM vouchers WHERE active=1 ORDER BY code"""
                    ).fetchall()
                self.send_json(200, {"vouchers": [dict(row) for row in rows]})
                return
            if path == "/api/size-chart":
                self.send_json(200, {"sizes": [
                    {"eu": 38, "us": "5.5", "uk": "5", "cm": 24},
                    {"eu": 39, "us": "6.5", "uk": "6", "cm": 24.5},
                    {"eu": 40, "us": "7", "uk": "6", "cm": 25},
                    {"eu": 41, "us": "8", "uk": "7", "cm": 26},
                    {"eu": 42, "us": "8.5", "uk": "7.5", "cm": 26.5},
                    {"eu": 43, "us": "9.5", "uk": "8.5", "cm": 27.5},
                    {"eu": 44, "us": "10", "uk": "9", "cm": 28},
                    {"eu": 45, "us": "11", "uk": "10", "cm": 29},
                ]})
                return
            if path == "/api/top-products":
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT order_items.product_id AS id, order_items.product_name AS name,
                                  SUM(order_items.quantity) AS quantity,
                                  SUM(order_items.quantity * order_items.unit_price) AS revenue
                           FROM order_items JOIN orders ON orders.id=order_items.order_id
                           WHERE orders.status IN ('confirmed','shipping','completed')
                           GROUP BY order_items.product_id, order_items.product_name
                           ORDER BY quantity DESC, revenue DESC LIMIT 10"""
                    ).fetchall()
                self.send_json(200, {"products": [dict(row) for row in rows]})
                return
            if path == "/api/loyalty":
                query = parse_qs(urlsplit(self.path).query)
                phone = query.get("phone", [""])[0]
                order_number = query.get("order", [""])[0]
                if not re.fullmatch(r"[0-9]{9,12}", phone) or not re.fullmatch(r"SW-[A-F0-9]{8}", order_number):
                    raise APIError(400, "Nhập số điện thoại và mã đơn hàng hợp lệ.")
                with connect_db() as db:
                    verified = db.execute(
                        """SELECT 1 FROM orders
                           WHERE order_number=? AND phone=? AND status='completed'""",
                        (order_number, phone),
                    ).fetchone()
                    if not verified:
                        raise APIError(404, "Không tìm thấy đơn hàng hoàn tất khớp với thông tin này.")
                    account = db.execute(
                        "SELECT phone, full_name, points FROM loyalty_accounts WHERE phone=?",
                        (phone,),
                    ).fetchone()
                    tiers = db.execute(
                        "SELECT name, min_points, benefits FROM loyalty_tiers ORDER BY min_points"
                    ).fetchall()
                points = account["points"] if account else 0
                tier = next((item for item in reversed(tiers) if points >= item["min_points"]), None)
                self.send_json(200, {
                    "account": dict(account) if account else {"phone": phone, "full_name": "", "points": 0},
                    "tier": dict(tier) if tier else None,
                    "tiers": [dict(row) for row in tiers],
                })
                return
            if path == "/api/admin/vouchers":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM vouchers ORDER BY code").fetchall()
                self.send_json(200, {"vouchers": [dict(row) for row in rows]})
                return
            if path == "/api/admin/returns":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT requests.request_id AS id, requests.order_id,
                                  orders.order_number, requests.customer_phone,
                                  requests.reason, requests.status, requests.created_at
                           FROM return_requests requests
                           JOIN orders ON orders.id=requests.order_id
                           ORDER BY requests.created_at DESC"""
                    ).fetchall()
                self.send_json(200, {"returns": [dict(row) for row in rows]})
                return
            if path == "/api/admin/exchanges":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT requests.request_id AS id, requests.order_id,
                                  requests.order_item_id, orders.order_number,
                                  requests.customer_phone, requests.product_id,
                                  order_items.product_name, requests.old_size,
                                  requests.new_size, requests.new_color, requests.reason,
                                  requests.status, requests.created_at
                           FROM exchange_requests requests
                           JOIN orders ON orders.id=requests.order_id
                           JOIN order_items ON order_items.id=requests.order_item_id
                           ORDER BY requests.created_at DESC"""
                    ).fetchall()
                self.send_json(200, {"exchanges": [dict(row) for row in rows]})
                return
            if path == "/api/admin/logs":
                self.require_role("admin")
                query = parse_qs(urlsplit(self.path).query)
                search = query.get("q", [""])[0].strip()
                with connect_db() as db:
                    rows = db.execute(
                        """SELECT actor, action, entity, entity_id, created_at, ip_address
                           FROM activity_logs
                           WHERE ?='' OR actor LIKE ? OR action LIKE ? OR entity LIKE ? OR entity_id LIKE ?
                           ORDER BY id DESC LIMIT 500""",
                        (search, f"%{search}%", f"%{search}%", f"%{search}%", f"%{search}%"),
                    ).fetchall()
                self.send_json(200, {"logs": [dict(row) for row in rows]})
                return
            if path == "/api/admin/roles":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM staff_roles ORDER BY id").fetchall()
                self.send_json(200, {"roles": [
                    {**dict(row), "permissions": json.loads(row["permissions"])} for row in rows
                ]})
                return
            if path == "/api/admin/loyalty":
                self.require_role("admin")
                with connect_db() as db:
                    tiers = db.execute("SELECT * FROM loyalty_tiers ORDER BY min_points").fetchall()
                    accounts = db.execute(
                        "SELECT phone, full_name, points, created_at FROM loyalty_accounts ORDER BY points DESC LIMIT 500"
                    ).fetchall()
                self.send_json(200, {
                    "tiers": [dict(row) for row in tiers],
                    "accounts": [dict(row) for row in accounts],
                })
                return
            if path == "/api/admin/media":
                self.require_role("admin")
                with connect_db() as db:
                    rows = db.execute("SELECT * FROM product_media ORDER BY id DESC").fetchall()
                self.send_json(200, {"media": [
                    {**dict(row), "url": f"/images/products/{row['filename']}"} for row in rows
                ]})
                return
            if path.startswith("/api/"):
                raise APIError(404, "Không tìm thấy API này.")

            # Static file serving: Whitelist check
            if path in ("/", "/index.html", "/nike-store.html"):
                target_file = ROOT / "index.html"
                if not target_file.exists():
                    target_file = ROOT / "nike-store.html"
                self.path = f"/{target_file.name}"
            else:
                # Check for sensitive paths
                clean_path = path.lstrip("/")
                resolved = (ROOT / clean_path).resolve()
                if resolved != ROOT and ROOT not in resolved.parents:
                    raise APIError(404, "Không tìm thấy tệp tin.")
                
                # Block database, server scripts, and hidden files
                if (
                    "data" in resolved.parts
                    or "__pycache__" in resolved.parts
                    or resolved.name in FORBIDDEN_FILES
                    or resolved.suffix.lower() not in ALLOWED_STATIC_EXTENSIONS
                    or resolved.name.startswith(".")
                ):
                    raise APIError(404, "Không tìm thấy tệp tin.")

            if head_only:
                super().do_HEAD()
            else:
                super().do_GET()
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        try:
            data = self.read_json()
            if path == "/api/google/login":
                client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
                credential = str(data.get("credential", "")).strip()
                if not client_id:
                    raise APIError(503, "Chưa cấu hình GOOGLE_CLIENT_ID trong file .env.")
                if not credential or len(credential) > 10000:
                    raise APIError(400, "Thông tin xác thực Google không hợp lệ.")
                try:
                    token_url = "https://oauth2.googleapis.com/tokeninfo?id_token=" + urllib.parse.quote(credential)
                    request = urllib.request.Request(token_url, headers={"Accept": "application/json", "User-Agent": "SwooshStore/1.0"})
                    with urllib.request.urlopen(request, timeout=8) as response:
                        claims = json.loads(response.read(65536).decode("utf-8"))
                except Exception as exc:
                    raise APIError(401, "Không thể xác minh tài khoản Google. Vui lòng thử lại.") from exc
                if claims.get("aud") != client_id or claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com") or claims.get("email_verified") not in (True, "true"):
                    raise APIError(401, "Tài khoản Google chưa được xác minh hoặc không đúng ứng dụng.")
                email = str(claims.get("email", "")).strip().lower()
                full_name = str(claims.get("name", "")).strip()[:100] or email.split("@", 1)[0]
                subject = str(claims.get("sub", "")).strip()
                if not email or not subject or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise APIError(401, "Google không trả về email hợp lệ.")
                with connect_db() as db:
                    user = db.execute("SELECT * FROM users WHERE username=?", ("google-customer-" + hashlib.sha256(subject.encode()).hexdigest()[:24],)).fetchone()
                    if not user:
                        # Do not silently link an existing password/staff account by email.
                        existing = db.execute("SELECT id FROM users WHERE email=? COLLATE NOCASE", (email,)).fetchone()
                        if existing:
                            raise APIError(409, "Email này đã có tài khoản. Hãy đăng nhập bằng phương thức hiện có hoặc liên hệ cửa hàng để liên kết.")
                        username = "google-customer-" + hashlib.sha256(subject.encode()).hexdigest()[:24]
                        try:
                            cursor = db.execute("""INSERT INTO users
                                (username,password_hash,role,active,created_at,full_name,email)
                                VALUES(?,?, 'staff',1,?,?,?)""",
                                (username, password_hash(secrets.token_urlsafe(40)), datetime.now(timezone.utc).isoformat(), full_name, email))
                            user_id = cursor.lastrowid
                        except sqlite3.IntegrityError as exc:
                            raise APIError(409, "Không thể tạo tài khoản Google. Vui lòng thử lại.") from exc
                    else:
                        if not user["active"]:
                            raise APIError(403, "Tài khoản đã bị khóa. Vui lòng liên hệ cửa hàng.")
                        user_id = user["id"]
                with connect_db() as db:
                    record_activity(db, email, "Đăng nhập bằng Google", "auth", "", self.client_ip())
                csrf, cookie = self.make_session(user_id)
                self.send_json(200, {"csrfToken": csrf, "user": {"username": full_name, "fullName": full_name, "phone": "", "email": email, "role": "customer"}}, {"Set-Cookie": cookie})
                return
            if path == "/api/login":
                session = self.current_session()
                if not session:
                    raise APIError(403, "Phiên đăng nhập hết hạn. Hãy tải lại trang.")
                self.require_csrf(session)
                if self.login_rate_limited():
                    raise APIError(429, "Bạn đã thử đăng nhập quá nhiều lần. Hãy chờ 5 phút.")
                username = str(data.get("username", "")).strip()
                phone = str(data.get("phone", "")).strip()
                email = str(data.get("email", "")).strip().lower()
                role = str(data.get("role", "")).strip()
                password = data.get("password", "")
                if not isinstance(password, str) or len(username) > 40 or len(email) > 255 or len(password) > 256:
                    raise APIError(400, "Tên đăng nhập hoặc mật khẩu không hợp lệ.")
                with connect_db() as db:
                    if role == "customer" or (phone and not username):
                        if email:
                            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                                raise APIError(400, "Email đăng nhập không hợp lệ.")
                            user = db.execute(
                                "SELECT * FROM users WHERE email=? COLLATE NOCASE AND role='staff'",
                                (email,),
                            ).fetchone()
                        else:
                            if not re.fullmatch(r"[0-9]{9,12}", phone):
                                raise APIError(400, "Nhập số điện thoại hoặc email hợp lệ.")
                            user = db.execute(
                                """SELECT * FROM users
                                   WHERE (phone_number=? OR username=?) AND role='staff'""",
                                (phone, phone),
                            ).fetchone()
                    else:
                        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
                    valid = bool(user and user["active"] and password_matches(password, user["password_hash"]))
                if not valid:
                    with connect_db() as db:
                        actor = phone or username or "Không rõ"
                        record_activity(db, actor, "Đăng nhập thất bại", "auth", "", self.client_ip())
                    raise APIError(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
                with connect_db() as db:
                    db.execute("DELETE FROM sessions WHERE token_hash = ?", (session["token_hash"],))
                csrf, cookie = self.make_session(user["id"])
                with connect_db() as db:
                    record_activity(db, user["username"], "Đăng nhập", "auth", "", self.client_ip())
                with LOGIN_LOCK:
                    LOGIN_ATTEMPTS.pop(self.client_ip(), None)
                self.send_json(
                    200,
                    {"csrfToken": csrf, "user": self.session_user({
                        "username": user["username"],
                        "role": user["role"],
                        "role_id": user["role_id"],
                        "phone_number": user["phone_number"] if "phone_number" in user.keys() else "",
                        "full_name": user["full_name"] if "full_name" in user.keys() else "",
                        "email": user["email"] if "email" in user.keys() else "",
                    })},
                    {"Set-Cookie": cookie},
                )
                return
            if path == "/api/register":
                session = self.current_session()
                if not session:
                    raise APIError(403, "Phiên đăng ký hết hạn. Hãy tải lại trang.")
                self.require_csrf(session)
                full_name = str(data.get("fullName", "")).strip()
                phone = str(data.get("phone", "")).strip()
                email = data.get("email", "")
                password = data.get("password", "")
                if not 2 <= len(full_name) <= 100:
                    raise APIError(400, "Vui lòng nhập họ tên hợp lệ.")
                if not re.fullmatch(r"[0-9]{9,12}", phone):
                    raise APIError(400, "Số điện thoại phải có từ 9 đến 12 chữ số.")
                if not isinstance(email, str) or len(email.strip()) > 255:
                    raise APIError(400, "Email không hợp lệ.")
                email = email.strip().lower()
                if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise APIError(400, "Email không hợp lệ.")
                if not isinstance(password, str) or not 8 <= len(password) <= 256:
                    raise APIError(400, "Mật khẩu phải có từ 8 đến 256 ký tự.")
                with connect_db() as db:
                    if db.execute("SELECT 1 FROM users WHERE phone_number=?", (phone,)).fetchone():
                        raise APIError(
                            409,
                            "Số điện thoại này đã được đăng ký. Hãy đăng nhập bằng số điện thoại hoặc email đã gắn với tài khoản.",
                        )
                    if email and db.execute(
                        "SELECT 1 FROM users WHERE email=? COLLATE NOCASE",
                        (email,),
                    ).fetchone():
                        raise APIError(409, "Email này đã được đăng ký.")
                    username = f"customer-{secrets.token_hex(12)}"
                    try:
                        cursor = db.execute(
                            """INSERT INTO users
                               (username,password_hash,role,active,created_at,full_name,phone_number,email)
                               VALUES(?,?, 'staff',1,?,?,?,?)""",
                            (
                                username,
                                password_hash(password),
                                datetime.now(timezone.utc).isoformat(),
                                full_name,
                                phone,
                                email or None,
                            ),
                        )
                        user_id = cursor.lastrowid
                        db.execute(
                            """INSERT OR IGNORE INTO loyalty_accounts
                               (phone,full_name,points,created_at) VALUES(?,?,0,?)""",
                            (phone, full_name, datetime.now(timezone.utc).isoformat()),
                        )
                    except sqlite3.IntegrityError as exc:
                        if db.execute(
                            "SELECT 1 FROM users WHERE phone_number=?",
                            (phone,),
                        ).fetchone():
                            raise APIError(
                                409,
                                "Số điện thoại này đã được đăng ký. Hãy đăng nhập bằng số điện thoại hoặc email đã gắn với tài khoản.",
                            ) from exc
                        if email and db.execute(
                            "SELECT 1 FROM users WHERE email=? COLLATE NOCASE",
                            (email,),
                        ).fetchone():
                            raise APIError(409, "Email này đã được đăng ký.") from exc
                        raise APIError(409, "Không thể tạo tài khoản với thông tin này.") from exc
                with connect_db() as db:
                    db.execute("DELETE FROM sessions WHERE token_hash = ?", (session["token_hash"],))
                csrf, cookie = self.make_session(user_id)
                with connect_db() as db:
                    record_activity(db, full_name, "Đăng ký tài khoản khách hàng", "auth", phone, self.client_ip())
                self.send_json(
                    201,
                    {"csrfToken": csrf, "user": {
                        "username": full_name,
                        "fullName": full_name,
                        "phone": phone,
                        "email": email,
                        "role": "customer",
                    }},
                    {"Set-Cookie": cookie},
                )
                return
            if path == "/api/logout":
                session = self.current_session()
                if not session:
                    raise APIError(401, "Phiên đăng nhập đã hết hạn.")
                self.require_csrf(session)
                with connect_db() as db:
                    db.execute("DELETE FROM sessions WHERE token_hash = ?", (session["token_hash"],))
                    record_activity(db, session["username"], "Đăng xuất", "auth", "", self.client_ip())
                is_https = COOKIE_SECURE or (self.headers.get("X-Forwarded-Proto") == "https")
                expired = "swoosh_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
                if is_https:
                    expired += "; Secure"
                self.send_json(200, {"ok": True}, {"Set-Cookie": expired})
                return
            if path == "/api/admin/blog":
                session = self.require_role("admin")
                self.require_csrf(session)
                title = str(data.get("title", "")).strip()
                category = str(data.get("category", "")).strip()
                content = str(data.get("content", "")).strip()
                thumbnail = str(data.get("thumbnailUrl", "")).strip()
                status = str(data.get("status", "PUBLISHED")).strip().upper()
                if not 3 <= len(title) <= 255:
                    raise APIError(400, "Tiêu đề bài blog phải có từ 3 đến 255 ký tự.")
                if not category or len(category) > 100 or not content or len(content) > 100000:
                    raise APIError(400, "Danh mục hoặc nội dung bài blog không hợp lệ.")
                if thumbnail and not thumbnail.startswith("/images/") and not (
                    thumbnail.startswith("https://") and re.match(r"https://[^\\s]+", thumbnail)
                ):
                    raise APIError(400, "Ảnh đại diện chỉ được dùng đường dẫn /images/ hoặc URL HTTPS.")
                if status not in {"DRAFT", "PUBLISHED"}:
                    raise APIError(400, "Trạng thái bài blog không hợp lệ.")
                normalized = unicodedata.normalize("NFD", title)
                slug = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
                slug = slug.lower().replace("đ", "d").replace("Đ", "d")
                slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-") or "bai-viet"
                slug = slug[:230]
                with connect_db() as db:
                    base = slug
                    suffix = 2
                    while db.execute("SELECT 1 FROM blog_articles WHERE slug=?", (slug,)).fetchone():
                        slug = f"{base}-{suffix}"
                        suffix += 1
                    cursor = db.execute(
                        """INSERT INTO blog_articles
                           (title, slug, category, content, thumbnail_url, author_id, status, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (title, slug, category, content, thumbnail or None,
                         session["user_id"], status, datetime.now(timezone.utc).isoformat()),
                    )
                    record_activity(db, session["username"], "Đăng bài blog", "blog", cursor.lastrowid, self.client_ip())
                self.send_json(201, {"articleId": cursor.lastrowid, "slug": slug})
                return
            if path == "/api/customer/wishlist":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                shoe_code = str(data.get("shoeCode", "")).strip()
                with connect_db() as db:
                    product = db.execute(
                        "SELECT id FROM products WHERE id=? AND active=1",
                        (shoe_code,),
                    ).fetchone()
                    if not product:
                        raise APIError(404, "Không tìm thấy sản phẩm đang bán.")
                    db.execute(
                        "INSERT OR IGNORE INTO user_wishlists(user_id,shoe_id,created_at) VALUES(?,?,?)",
                        (session["user_id"], shoe_code, datetime.now(timezone.utc).isoformat()),
                    )
                self.send_json(201, {"ok": True})
                return
            if path == "/api/customer/password":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                current_password = data.get("currentPassword")
                new_password = data.get("newPassword")
                if (
                    not isinstance(current_password, str) or not current_password
                    or len(current_password) > 256
                    or not isinstance(new_password, str) or not 12 <= len(new_password) <= 256
                ):
                    raise APIError(400, "Mật khẩu hiện tại không hợp lệ hoặc mật khẩu mới phải có ít nhất 12 ký tự.")
                with connect_db() as db:
                    user = db.execute(
                        "SELECT password_hash FROM users WHERE id=?",
                        (session["user_id"],),
                    ).fetchone()
                    if not user or not password_matches(current_password, user["password_hash"]):
                        raise APIError(401, "Mật khẩu hiện tại không đúng.")
                    if password_matches(new_password, user["password_hash"]):
                        raise APIError(400, "Mật khẩu mới phải khác mật khẩu hiện tại.")
                    db.execute(
                        "UPDATE users SET password_hash=? WHERE id=?",
                        (password_hash(new_password), session["user_id"]),
                    )
                    db.execute(
                        "DELETE FROM sessions WHERE user_id=? AND token_hash<>?",
                        (session["user_id"], session["token_hash"]),
                    )
                    record_activity(
                        db, session["username"], "Đổi mật khẩu tài khoản",
                        "auth", session["user_id"], self.client_ip(),
                    )
                self.send_json(200, {"ok": True})
                return
            if path == "/api/customer/addresses":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                recipient_name = str(data.get("recipientName", "")).strip()
                phone = str(data.get("phone", "")).strip()
                province = str(data.get("province", "")).strip()
                district = str(data.get("district", "")).strip()
                ward = str(data.get("ward", "")).strip()
                detail = str(data.get("detail", "")).strip()
                is_default = data.get("isDefault", False)
                if not 2 <= len(recipient_name) <= 100:
                    raise APIError(400, "Tên người nhận phải có từ 2 đến 100 ký tự.")
                if not re.fullmatch(r"[0-9]{9,12}", phone):
                    raise APIError(400, "Số điện thoại phải có từ 9 đến 12 chữ số.")
                if any(not value or len(value) > 100 for value in (province, district, ward)):
                    raise APIError(400, "Tỉnh/thành, quận/huyện và phường/xã không hợp lệ.")
                if not 5 <= len(detail) <= 255:
                    raise APIError(400, "Địa chỉ cụ thể phải có từ 5 đến 255 ký tự.")
                if not isinstance(is_default, bool):
                    raise APIError(400, "Lựa chọn địa chỉ mặc định không hợp lệ.")
                with connect_db() as db:
                    has_addresses = db.execute(
                        "SELECT 1 FROM shipping_addresses WHERE user_id=? LIMIT 1",
                        (session["user_id"],),
                    ).fetchone()
                    is_default = is_default or not has_addresses
                    if is_default:
                        db.execute(
                            "UPDATE shipping_addresses SET is_default=0 WHERE user_id=?",
                            (session["user_id"],),
                        )
                    cursor = db.execute(
                        """INSERT INTO shipping_addresses
                           (user_id,recipient_name,phone,province,district,ward,detailed_address,is_default)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (
                            session["user_id"], recipient_name, phone, province, district, ward,
                            detail, int(is_default),
                        ),
                    )
                self.send_json(201, {"ok": True, "id": cursor.lastrowid, "isDefault": is_default})
                return
            if path == "/api/runner/profile":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                name = str(data.get("name", "")).strip()
                weight = data.get("weightKg")
                goal = data.get("goal")
                foot_length = data.get("footLengthMm")
                foot_width = data.get("footWidthMm")
                arch_type = data.get("archType")
                if not 2 <= len(name) <= 100:
                    raise APIError(400, "Tên hồ sơ chạy bộ không hợp lệ.")
                if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 20 <= weight <= 300:
                    raise APIError(400, "Cân nặng không hợp lệ.")
                if goal is not None and (not isinstance(goal, str) or len(goal.strip()) > 100):
                    raise APIError(400, "Mục tiêu chạy không hợp lệ.")
                for value, minimum, maximum, label in (
                    (foot_length, 150, 350, "Chiều dài bàn chân"),
                    (foot_width, 50, 180, "Chiều rộng bàn chân"),
                ):
                    if value is not None and (
                        isinstance(value, bool) or not isinstance(value, (int, float))
                        or not minimum <= value <= maximum
                    ):
                        raise APIError(400, f"{label} không hợp lệ.")
                if arch_type is not None and (not isinstance(arch_type, str) or len(arch_type) > 100):
                    raise APIError(400, "Kiểu vòm chân không hợp lệ.")
                with connect_db() as db:
                    db.execute(
                        """INSERT INTO runner_profiles
                           (user_id,name,weight_kg,distance_code,terrain_code,arch_code,budget_code,
                            goal,foot_length_mm,foot_width_mm,arch_type,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(user_id) DO UPDATE SET
                             name=excluded.name,weight_kg=excluded.weight_kg,
                             distance_code=excluded.distance_code,terrain_code=excluded.terrain_code,
                             arch_code=excluded.arch_code,budget_code=excluded.budget_code,
                             goal=excluded.goal,foot_length_mm=excluded.foot_length_mm,
                             foot_width_mm=excluded.foot_width_mm,arch_type=excluded.arch_type,
                             updated_at=excluded.updated_at""",
                        (session["user_id"], name, weight,
                         str(data.get("distanceCode", "")), str(data.get("terrainCode", "")),
                         str(data.get("archCode", "")), str(data.get("budgetCode", "")),
                         goal.strip() if goal else None, foot_length, foot_width, arch_type or None,
                         datetime.now(timezone.utc).isoformat()),
                    )
                    row = db.execute(
                        "SELECT * FROM runner_profiles WHERE user_id=?",
                        (session["user_id"],),
                    ).fetchone()
                self.send_json(200, {"profile": dict(row)})
                return
            if path == "/api/recommendations":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                weight = data.get("weightKg")
                if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 20 <= weight <= 300:
                    raise APIError(400, "Cân nặng không hợp lệ.")
                criteria = {
                    "distanceCode": (data.get("distanceCode"), RUNNER_DISTANCE_CODES),
                    "terrainCode": (data.get("terrainCode"), RUNNER_TERRAIN_CODES),
                    "archCode": (data.get("archCode"), RUNNER_ARCH_CODES),
                    "budgetCode": (data.get("budgetCode"), RUNNER_BUDGET_RANGES),
                }
                for field, (value, allowed_values) in criteria.items():
                    if not isinstance(value, str) or value not in allowed_values:
                        raise APIError(400, f"Tiêu chí {field} không hợp lệ.")
                with connect_db() as db:
                    rows = db.execute(
                        "SELECT * FROM products WHERE active=1"
                    ).fetchall()
                recommendations = recommend_running_shoes(
                    [product_json(row) for row in rows],
                    weight,
                    data["distanceCode"],
                    data["terrainCode"],
                    data["archCode"],
                    data["budgetCode"],
                )
                with connect_db() as db:
                    cursor = db.execute(
                        """INSERT INTO recommendation_sessions
                           (user_id,weight_kg,distance_code,terrain_code,arch_code,budget_code,recommendations,created_at)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (session["user_id"], weight, data["distanceCode"],
                         data["terrainCode"], data["archCode"],
                         data["budgetCode"], json.dumps(recommendations),
                         datetime.now(timezone.utc).isoformat()),
                    )
                self.send_json(200, {"sessionId": cursor.lastrowid, "recommendations": recommendations})
                return
            return_match = re.fullmatch(r"/api/customer/orders/([0-9]+)/returns", path)
            if return_match:
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                reason = data.get("reason")
                if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 2000:
                    raise APIError(400, "Lý do đổi trả phải có từ 5 đến 2.000 ký tự.")
                order_id = int(return_match.group(1))
                now = datetime.now(timezone.utc).isoformat()
                with connect_db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    order = db.execute(
                        "SELECT phone, status FROM orders WHERE id=?",
                        (order_id,),
                    ).fetchone()
                    if not order or order["phone"] != session["phone_number"]:
                        raise APIError(404, "Không tìm thấy đơn hàng.")
                    if order["status"] not in {"delivered", "completed"}:
                        raise APIError(409, "Chỉ có thể yêu cầu đổi trả cho đơn đã giao.")
                    try:
                        cursor = db.execute(
                            """INSERT INTO return_requests
                               (order_id,customer_phone,reason,created_at,updated_at)
                               VALUES(?,?,?,?,?)""",
                            (order_id, order["phone"], reason.strip(), now, now),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Đơn hàng đã có yêu cầu đổi trả.") from exc
                    record_activity(
                        db, session["username"], "Tạo yêu cầu đổi trả",
                        "return_request", cursor.lastrowid, self.client_ip(),
                    )
                self.send_json(201, {"requestId": cursor.lastrowid, "status": "pending"})
                return

            exchange_match = re.fullmatch(r"/api/customer/orders/([0-9]+)/exchanges", path)
            if exchange_match:
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                order_id = int(exchange_match.group(1))
                item_id = data.get("itemId")
                old_size = data.get("oldSize")
                new_size = data.get("newSize")
                new_color = data.get("newColor", "")
                reason = data.get("reason")
                if (
                    isinstance(item_id, bool) or not isinstance(item_id, int) or item_id <= 0
                    or isinstance(old_size, bool) or not isinstance(old_size, int) or old_size not in SIZES
                    or isinstance(new_size, bool) or not isinstance(new_size, int) or new_size not in SIZES
                    or new_size == old_size
                ):
                    raise APIError(400, "Thông tin size đổi không hợp lệ.")
                if not isinstance(new_color, str) or len(new_color.strip()) > 60:
                    raise APIError(400, "Màu sắc yêu cầu đổi không hợp lệ.")
                if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 255:
                    raise APIError(400, "Lý do đổi phải có từ 3 đến 255 ký tự.")
                now = datetime.now(timezone.utc).isoformat()
                with connect_db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    item = db.execute(
                        """SELECT orders.phone, orders.status, order_items.product_id,
                                  order_items.size, products.stock
                           FROM orders JOIN order_items ON order_items.order_id=orders.id
                           JOIN products ON products.id=order_items.product_id
                           WHERE orders.id=? AND order_items.id=?""",
                        (order_id, item_id),
                    ).fetchone()
                    if not item or item["phone"] != session["phone_number"]:
                        raise APIError(404, "Không tìm thấy sản phẩm trong đơn hàng.")
                    if item["status"] not in {"delivered", "completed"}:
                        raise APIError(409, "Chỉ có thể yêu cầu đổi sản phẩm trong đơn đã giao.")
                    if item["size"] != old_size:
                        raise APIError(409, "Size ban đầu không khớp với đơn hàng.")
                    if item["stock"] <= 0:
                        raise APIError(409, "Sản phẩm hiện không còn hàng để đổi.")
                    try:
                        cursor = db.execute(
                            """INSERT INTO exchange_requests
                               (order_item_id,order_id,customer_phone,product_id,old_size,
                                new_size,new_color,reason,created_at,updated_at)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (
                                item_id, order_id, item["phone"], item["product_id"],
                                old_size, new_size, new_color.strip(), reason.strip(), now, now,
                            ),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Sản phẩm trong đơn đã có yêu cầu đổi.") from exc
                    record_activity(
                        db, session["username"], "Tạo yêu cầu đổi size/màu",
                        "exchange_request", cursor.lastrowid, self.client_ip(),
                    )
                self.send_json(201, {"requestId": cursor.lastrowid, "status": "pending"})
                return
            if path == "/api/orders":
                session = self.current_session()
                if not session:
                    raise APIError(403, "Phiên đặt hàng hết hạn. Hãy tải lại trang.")
                self.require_csrf(session)
                self.create_order(data)
                return
            if path == "/api/vouchers/check":
                session = self.current_session()
                if not session:
                    raise APIError(403, "Phiên kiểm tra voucher đã hết hạn. Hãy tải lại trang.")
                self.require_csrf(session)
                subtotal = data.get("subtotal")
                if isinstance(subtotal, bool) or not isinstance(subtotal, int) or subtotal < 0:
                    raise APIError(400, "Giá trị đơn hàng không hợp lệ.")
                with connect_db() as db:
                    voucher, discount = voucher_discount(db, data.get("code"), subtotal)
                self.send_json(200, {
                    "code": voucher["code"],
                    "discount": discount,
                    "total": subtotal - discount,
                })
                return
            if path == "/api/admin/vouchers":
                session = self.require_role("admin")
                self.require_csrf(session)
                voucher = validate_voucher_data(data)
                with connect_db() as db:
                    try:
                        db.execute(
                            """INSERT INTO vouchers
                               (code, discount_type, discount_value, min_total, starts_at, expires_at, usage_limit, active)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            tuple(voucher[key] for key in (
                                "code", "discount_type", "discount_value", "min_total",
                                "starts_at", "expires_at", "usage_limit", "active",
                            )),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Mã voucher đã tồn tại.") from exc
                    record_activity(db, session["username"], "Tạo voucher", "voucher", voucher["code"], self.client_ip())
                self.send_json(201, {"voucher": voucher})
                return
            if path == "/api/admin/roles":
                session = self.require_role("admin")
                self.require_csrf(session)
                name = data.get("name")
                permissions = data.get("permissions")
                allowed_permissions = {"orders.read", "orders.update"}
                if (
                    not isinstance(name, str) or not 2 <= len(name.strip()) <= 60
                    or not isinstance(permissions, list)
                    or any(permission not in allowed_permissions for permission in permissions)
                ):
                    raise APIError(400, "Tên vai trò hoặc danh sách quyền không hợp lệ.")
                with connect_db() as db:
                    try:
                        cursor = db.execute(
                            "INSERT INTO staff_roles (name, permissions) VALUES (?, ?)",
                            (name.strip(), json.dumps(sorted(set(permissions)))),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Tên vai trò đã tồn tại.") from exc
                    role_id = cursor.lastrowid
                    record_activity(db, session["username"], "Tạo vai trò", "role", role_id, self.client_ip())
                self.send_json(201, {"id": role_id, "name": name.strip(), "permissions": permissions})
                return
            if path == "/api/admin/loyalty/tiers":
                session = self.require_role("admin")
                self.require_csrf(session)
                name = data.get("name")
                min_points = data.get("minPoints")
                benefits = data.get("benefits", "")
                if (
                    not isinstance(name, str) or not 2 <= len(name.strip()) <= 40
                    or isinstance(min_points, bool) or not isinstance(min_points, int) or min_points < 0
                    or not isinstance(benefits, str) or len(benefits) > 200
                ):
                    raise APIError(400, "Thông tin hạng thành viên không hợp lệ.")
                with connect_db() as db:
                    try:
                        cursor = db.execute(
                            "INSERT INTO loyalty_tiers (name, min_points, benefits) VALUES (?, ?, ?)",
                            (name.strip(), min_points, benefits.strip()),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Tên hạng hoặc mốc điểm đã tồn tại.") from exc
                    record_activity(db, session["username"], "Tạo hạng thành viên", "loyalty_tier", cursor.lastrowid, self.client_ip())
                self.send_json(201, {"ok": True})
                return
            if path == "/api/admin/media":
                session = self.require_role("admin")
                self.require_csrf(session)
                data_url = data.get("dataUrl")
                alt_text = data.get("altText", "")
                if not isinstance(data_url, str) or not isinstance(alt_text, str) or len(alt_text) > 150:
                    raise APIError(400, "Thông tin ảnh không hợp lệ.")
                match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", data_url)
                if not match:
                    raise APIError(400, "Chỉ hỗ trợ ảnh PNG, JPEG hoặc WebP.")
                try:
                    image_bytes = base64.b64decode(match.group(2), validate=True)
                except ValueError as exc:
                    raise APIError(400, "Dữ liệu ảnh không hợp lệ.") from exc
                signatures = {
                    "png": (
                        image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
                        and len(image_bytes) >= 45
                        and image_bytes[12:16] == b"IHDR"
                        and image_bytes.endswith(b"IEND\xaeB`\x82")
                    ),
                    "jpeg": (
                        len(image_bytes) >= 20
                        and image_bytes.startswith(b"\xff\xd8\xff")
                        and image_bytes.endswith(b"\xff\xd9")
                    ),
                    "webp": (
                        image_bytes.startswith(b"RIFF")
                        and len(image_bytes) >= 30
                        and int.from_bytes(image_bytes[4:8], "little") == len(image_bytes) - 8
                        and image_bytes[8:12] == b"WEBP"
                    ),
                }
                if not image_bytes or len(image_bytes) > 700 * 1024 or not signatures[match.group(1)]:
                    raise APIError(400, "Ảnh vượt quá 700 KB hoặc định dạng tệp không khớp.")
                extension = {"png": ".png", "jpeg": ".jpg", "webp": ".webp"}[match.group(1)]
                filename = f"{secrets.token_hex(12)}{extension}"
                media_dir = ROOT / "images" / "products"
                media_dir.mkdir(parents=True, exist_ok=True)
                (media_dir / filename).write_bytes(image_bytes)
                with connect_db() as db:
                    db.execute(
                        "INSERT INTO product_media (filename, alt_text, created_at) VALUES (?, ?, ?)",
                        (filename, alt_text.strip(), datetime.now(timezone.utc).isoformat()),
                    )
                    record_activity(db, session["username"], "Tải ảnh sản phẩm", "media", filename, self.client_ip())
                self.send_json(201, {"filename": filename, "url": f"/images/products/{filename}"})
                return
            if path == "/api/admin/users":
                session = self.require_role("admin")
                self.require_csrf(session)
                username = data.get("username", "")
                password = data.get("password", "")
                if not isinstance(username, str) or not isinstance(password, str):
                    raise APIError(400, "Thông tin nhân viên không hợp lệ.")
                try:
                    role_id = data.get("roleId", 1)
                    if isinstance(role_id, bool) or not isinstance(role_id, int):
                        raise ValueError("Vai trò nhân viên không hợp lệ.")
                    create_user(username, password, "staff", data, role_id)
                except ValueError as exc:
                    raise APIError(400, str(exc)) from exc
                with connect_db() as db:
                    record_activity(db, session["username"], "Tạo tài khoản nhân viên", "user", username, self.client_ip())
                self.send_json(201, {"ok": True})
                return
            if path == "/api/admin/products":
                session = self.require_role("admin")
                self.require_csrf(session)
                product = self.validate_product(data)
                with connect_db() as db:
                    try:
                        db.execute(
                            """INSERT INTO products
                               (id, name, price, stock, active, bg, colors, brand, gender,
                                material, toe_width_mm, foot_width_mm)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                product["id"], product["name"], product["price"],
                                product["stock"], product["active"], product["bg"],
                                json.dumps(product["colors"]), product["brand"], product["gender"],
                                product["material"], product["toeWidthMm"], product["footWidthMm"],
                            ),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Mã sản phẩm đã tồn tại.") from exc
                    record_activity(db, session["username"], "Thêm sản phẩm", "product", product["id"], self.client_ip())
                self.send_json(201, {"product": product})
                return
            raise APIError(404, "Không tìm thấy API này.")
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})

    def do_PUT(self):
        path = unquote(urlsplit(self.path).path)
        try:
            data = self.read_json()
            if path == "/api/runner/profile":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                name = str(data.get("name", "")).strip()
                weight = data.get("weightKg")
                goal = data.get("goal")
                foot_length = data.get("footLengthMm")
                foot_width = data.get("footWidthMm")
                arch_type = data.get("archType")
                if not 2 <= len(name) <= 100:
                    raise APIError(400, "Tên hồ sơ chạy bộ không hợp lệ.")
                if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 20 <= weight <= 300:
                    raise APIError(400, "Cân nặng không hợp lệ.")
                if goal is not None and (not isinstance(goal, str) or len(goal.strip()) > 100):
                    raise APIError(400, "Mục tiêu chạy không hợp lệ.")
                for value, minimum, maximum, label in (
                    (foot_length, 150, 350, "Chiều dài bàn chân"),
                    (foot_width, 50, 180, "Chiều rộng bàn chân"),
                ):
                    if value is not None and (
                        isinstance(value, bool) or not isinstance(value, (int, float))
                        or not minimum <= value <= maximum
                    ):
                        raise APIError(400, f"{label} không hợp lệ.")
                if arch_type is not None and (not isinstance(arch_type, str) or len(arch_type) > 100):
                    raise APIError(400, "Kiểu vòm chân không hợp lệ.")
                with connect_db() as db:
                    db.execute(
                        """INSERT INTO runner_profiles
                           (user_id,name,weight_kg,distance_code,terrain_code,arch_code,budget_code,
                            goal,foot_length_mm,foot_width_mm,arch_type,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(user_id) DO UPDATE SET
                             name=excluded.name,weight_kg=excluded.weight_kg,
                             distance_code=excluded.distance_code,terrain_code=excluded.terrain_code,
                             arch_code=excluded.arch_code,budget_code=excluded.budget_code,
                             goal=excluded.goal,foot_length_mm=excluded.foot_length_mm,
                             foot_width_mm=excluded.foot_width_mm,arch_type=excluded.arch_type,
                             updated_at=excluded.updated_at""",
                        (session["user_id"], name, weight,
                         str(data.get("distanceCode", "")), str(data.get("terrainCode", "")),
                         str(data.get("archCode", "")), str(data.get("budgetCode", "")),
                         goal.strip() if goal else None, foot_length, foot_width, arch_type or None,
                         datetime.now(timezone.utc).isoformat()),
                    )
                    row = db.execute("SELECT * FROM runner_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
                self.send_json(200, {"profile": dict(row)})
                return
            raise APIError(404, "Không tìm thấy API này.")
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})

    def do_PATCH(self):
        path = unquote(urlsplit(self.path).path)
        try:
            data = self.read_json()
            if path == "/api/customer/profile":
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                full_name = data.get("fullName")
                phone = data.get("phone")
                email = data.get("email", "")
                if not isinstance(full_name, str) or not 2 <= len(full_name.strip()) <= 100:
                    raise APIError(400, "Họ tên phải có từ 2 đến 100 ký tự.")
                if not isinstance(phone, str) or not re.fullmatch(r"[0-9]{9,12}", phone.strip()):
                    raise APIError(400, "Số điện thoại phải có từ 9 đến 12 chữ số.")
                if not isinstance(email, str) or len(email.strip()) > 255:
                    raise APIError(400, "Email không hợp lệ.")
                email = email.strip().lower()
                if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise APIError(400, "Email không hợp lệ.")
                full_name = full_name.strip()
                phone = phone.strip()
                with connect_db() as db:
                    if db.execute(
                        "SELECT 1 FROM users WHERE phone_number=? AND id<>?",
                        (phone, session["user_id"]),
                    ).fetchone():
                        raise APIError(409, "Số điện thoại đã được sử dụng.")
                    if email and db.execute(
                        "SELECT 1 FROM users WHERE email=? COLLATE NOCASE AND id<>?",
                        (email, session["user_id"]),
                    ).fetchone():
                        raise APIError(409, "Email đã được sử dụng.")
                    db.execute(
                        "UPDATE users SET full_name=?,phone_number=?,email=? WHERE id=?",
                        (full_name, phone, email or None, session["user_id"]),
                    )
                self.send_json(200, {
                    "full_name": full_name,
                    "phone_number": phone,
                    "email": email,
                })
                return
            if path.startswith("/api/admin/blog/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                try:
                    article_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Mã bài blog không hợp lệ.") from exc
                title = str(data.get("title", "")).strip()
                category = str(data.get("category", "")).strip()
                content = str(data.get("content", "")).strip()
                thumbnail = str(data.get("thumbnailUrl", "")).strip()
                status = str(data.get("status", "PUBLISHED")).strip().upper()
                if not 3 <= len(title) <= 255 or not category or len(category) > 100:
                    raise APIError(400, "Tiêu đề hoặc danh mục bài blog không hợp lệ.")
                if not content or len(content) > 100000:
                    raise APIError(400, "Nội dung bài blog không hợp lệ.")
                if status not in {"DRAFT", "PUBLISHED"}:
                    raise APIError(400, "Trạng thái bài blog không hợp lệ.")
                with connect_db() as db:
                    cursor = db.execute(
                        """UPDATE blog_articles
                           SET title=?, category=?, content=?, thumbnail_url=?, status=?
                           WHERE article_id=?""",
                        (title, category, content, thumbnail or None, status, article_id),
                    )
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy bài blog.")
                    record_activity(db, session["username"], "Cập nhật bài blog", "blog", article_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/vouchers/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                code = path.rsplit("/", 1)[-1]
                voucher = validate_voucher_data(data, code)
                with connect_db() as db:
                    cursor = db.execute(
                        """UPDATE vouchers SET discount_type=?, discount_value=?, min_total=?,
                                  starts_at=?, expires_at=?, usage_limit=?, active=?
                           WHERE code=? COLLATE NOCASE""",
                        (
                            voucher["discount_type"], voucher["discount_value"], voucher["min_total"],
                            voucher["starts_at"], voucher["expires_at"], voucher["usage_limit"],
                            voucher["active"], code,
                        ),
                    )
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy voucher.")
                    record_activity(db, session["username"], "Cập nhật voucher", "voucher", code, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/roles/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                try:
                    role_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Vai trò không hợp lệ.") from exc
                name = data.get("name")
                permissions = data.get("permissions")
                allowed_permissions = {"orders.read", "orders.update"}
                if (
                    not isinstance(name, str) or not 2 <= len(name.strip()) <= 60
                    or not isinstance(permissions, list)
                    or any(permission not in allowed_permissions for permission in permissions)
                ):
                    raise APIError(400, "Tên vai trò hoặc danh sách quyền không hợp lệ.")
                with connect_db() as db:
                    try:
                        cursor = db.execute(
                            "UPDATE staff_roles SET name=?, permissions=? WHERE id=?",
                            (name.strip(), json.dumps(sorted(set(permissions))), role_id),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Tên vai trò đã tồn tại.") from exc
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy vai trò.")
                    record_activity(db, session["username"], "Cập nhật vai trò", "role", role_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/loyalty/tiers/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                try:
                    tier_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Hạng thành viên không hợp lệ.") from exc
                name = data.get("name")
                min_points = data.get("minPoints")
                benefits = data.get("benefits", "")
                if (
                    not isinstance(name, str) or not 2 <= len(name.strip()) <= 40
                    or isinstance(min_points, bool) or not isinstance(min_points, int) or min_points < 0
                    or not isinstance(benefits, str) or len(benefits) > 200
                ):
                    raise APIError(400, "Thông tin hạng thành viên không hợp lệ.")
                with connect_db() as db:
                    try:
                        existing = db.execute(
                            "SELECT min_points FROM loyalty_tiers WHERE id=?",
                            (tier_id,),
                        ).fetchone()
                        if not existing:
                            raise APIError(404, "Không tìm thấy hạng thành viên.")
                        if existing["min_points"] == 0 and min_points != 0:
                            raise APIError(409, "Hạng cơ bản phải giữ mốc 0 điểm.")
                        cursor = db.execute(
                            """UPDATE loyalty_tiers SET name=?, min_points=?, benefits=? WHERE id=?""",
                            (name.strip(), min_points, benefits.strip(), tier_id),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise APIError(409, "Tên hạng hoặc mốc điểm đã tồn tại.") from exc
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy hạng thành viên.")
                    record_activity(db, session["username"], "Cập nhật hạng thành viên", "loyalty_tier", tier_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            request_match = re.fullmatch(r"/api/admin/(returns|exchanges)/([0-9]+)", path)
            if request_match:
                session = self.require_role("admin")
                self.require_csrf(session)
                request_type, request_id = request_match.groups()
                status = data.get("status")
                if not isinstance(status, str) or status not in {"approved", "rejected"}:
                    raise APIError(400, "Trạng thái yêu cầu không hợp lệ.")
                table = "return_requests" if request_type == "returns" else "exchange_requests"
                with connect_db() as db:
                    cursor = db.execute(
                        f"""UPDATE {table} SET status=?, updated_at=?
                            WHERE request_id=? AND status='pending'""",
                        (status, datetime.now(timezone.utc).isoformat(), int(request_id)),
                    )
                    if not cursor.rowcount:
                        exists = db.execute(
                            f"SELECT status FROM {table} WHERE request_id=?",
                            (int(request_id),),
                        ).fetchone()
                        if not exists:
                            raise APIError(404, "Không tìm thấy yêu cầu.")
                        raise APIError(409, "Yêu cầu đã được xử lý.")
                    record_activity(
                        db, session["username"], f"Xử lý yêu cầu {request_type}",
                        f"{request_type[:-1]}_request", request_id, self.client_ip(),
                    )
                self.send_json(200, {"ok": True, "status": status})
                return

            if path.startswith("/api/admin/products/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                product_id = path.rsplit("/", 1)[-1]
                product = self.validate_product(data, product_id)
                with connect_db() as db:
                    existing = db.execute(
                        "SELECT active FROM products WHERE id=?",
                        (product_id,),
                    ).fetchone()
                    if not existing:
                        raise APIError(404, "Không tìm thấy sản phẩm.")
                    if existing["active"] and not product["active"]:
                        active_count = db.execute(
                            "SELECT COUNT(*) FROM products WHERE active=1"
                        ).fetchone()[0]
                        if active_count <= 1:
                            raise APIError(409, "Cần duy trì ít nhất một sản phẩm đang bán.")
                    cursor = db.execute(
                        """UPDATE products SET name=?, price=?, stock=?, active=?
                           WHERE id=?""",
                        (
                            product["name"], product["price"], product["stock"],
                            product["active"], product_id,
                        ),
                    )
                    record_activity(db, session["username"], "Cập nhật sản phẩm", "product", product_id, self.client_ip())
                if not cursor.rowcount:
                    raise APIError(404, "Không tìm thấy sản phẩm.")
                self.send_json(200, {"product": product})
                return
            if path.startswith("/api/admin/users/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                try:
                    user_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Dữ liệu tài khoản không hợp lệ.") from exc
                profile_fields = {"full_name", "address", "citizen_id", "birth_date"}
                if not any(key in data for key in ("username", "password", "active", "roleId", *profile_fields)):
                    raise APIError(400, "Không có thông tin nào để cập nhật.")
                updates = []
                values = []
                if "username" in data:
                    username = data["username"]
                    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username.strip()):
                        raise APIError(400, "Tên đăng nhập phải có 3–40 ký tự hợp lệ.")
                    updates.append("username=?")
                    values.append(username.strip())
                if "password" in data and data["password"]:
                    password = data["password"]
                    if not isinstance(password, str) or not 12 <= len(password) <= 256:
                        raise APIError(400, "Mật khẩu mới phải có từ 12 đến 256 ký tự.")
                    updates.append("password_hash=?")
                    values.append(password_hash(password))
                if "active" in data:
                    active = data["active"]
                    if not isinstance(active, bool):
                        raise APIError(400, "Trạng thái tài khoản không hợp lệ.")
                    updates.append("active=?")
                    values.append(int(active))
                if "roleId" in data:
                    role_id = data["roleId"]
                    if isinstance(role_id, bool) or not isinstance(role_id, int):
                        raise APIError(400, "Vai trò nhân viên không hợp lệ.")
                    with connect_db() as db:
                        if not db.execute("SELECT 1 FROM staff_roles WHERE id=?", (role_id,)).fetchone():
                            raise APIError(400, "Vai trò nhân viên không tồn tại.")
                    updates.append("role_id=?")
                    values.append(role_id)
                try:
                    profile = validate_staff_profile(
                        {key: data[key] for key in profile_fields if key in data}
                    )
                except ValueError as exc:
                    raise APIError(400, str(exc)) from exc
                for field, value in profile.items():
                    updates.append(f"{field}=?")
                    values.append(value)
                if not updates:
                    raise APIError(400, "Hãy nhập tên đăng nhập, mật khẩu mới hoặc chọn trạng thái.")
                values.append(user_id)
                with connect_db() as db:
                    try:
                        cursor = db.execute(
                            f"UPDATE users SET {', '.join(updates)} WHERE id=? AND role='staff'",
                            values,
                        )
                    except sqlite3.IntegrityError as exc:
                        if "username" in data and db.execute(
                            "SELECT 1 FROM users WHERE username=? AND id!=?",
                            (str(data["username"]).strip(), user_id),
                        ).fetchone():
                            raise APIError(409, "Tên đăng nhập đã được sử dụng.") from exc
                        raise APIError(409, "Số CCCD đã được sử dụng cho nhân viên khác.") from exc
                    record_activity(db, session["username"], "Cập nhật nhân viên", "user", user_id, self.client_ip())
                if not cursor.rowcount:
                    raise APIError(404, "Không tìm thấy nhân viên.")
                if data.get("active") is False or ("password" in data and data["password"]):
                    with connect_db() as db:
                        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/orders/"):
                session = self.require_permission("orders.update")
                self.require_csrf(session)
                try:
                    order_id = int(path.rsplit("/", 1)[-1])
                    status = data["status"]
                except (ValueError, KeyError) as exc:
                    raise APIError(400, "Trạng thái đơn hàng không hợp lệ.") from exc
                transitions = {
                    "pending": {"confirmed", "cancelled"},
                    "confirmed": {"shipping", "cancelled"},
                    "shipping": {"completed", "cancelled"},
                    "completed": set(),
                    "cancelled": set(),
                }
                if status not in {"pending", "confirmed", "shipping", "completed", "cancelled"}:
                    raise APIError(400, "Trạng thái đơn hàng không hợp lệ.")
                with connect_db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    order = db.execute("SELECT status, phone, customer_name, total, points_awarded FROM orders WHERE id=?", (order_id,)).fetchone()
                    if not order:
                        raise APIError(404, "Không tìm thấy đơn hàng.")
                    if status not in transitions[order["status"]]:
                        raise APIError(409, "Không thể chuyển đơn hàng sang trạng thái này.")
                    if status == "cancelled":
                        items = db.execute(
                            "SELECT product_id, quantity FROM order_items WHERE order_id=?",
                            (order_id,),
                        ).fetchall()
                        for item in items:
                            db.execute(
                                "UPDATE products SET stock=stock+? WHERE id=?",
                                (item["quantity"], item["product_id"]),
                            )
                    db.execute(
                        "UPDATE orders SET status=?, updated_at=? WHERE id=?",
                        (status, datetime.now(timezone.utc).isoformat(), order_id),
                    )
                    if status == "completed" and not order["points_awarded"]:
                        points = order["total"] // 10000
                        db.execute(
                            """INSERT INTO loyalty_accounts (phone, full_name, points, created_at)
                               VALUES (?, ?, ?, ?)
                               ON CONFLICT(phone) DO UPDATE SET
                                 full_name=excluded.full_name, points=loyalty_accounts.points+excluded.points""",
                            (
                                order["phone"], order["customer_name"], points,
                                datetime.now(timezone.utc).isoformat(),
                            ),
                        )
                        db.execute("UPDATE orders SET points_awarded=? WHERE id=?", (points, order_id))
                    record_activity(db, session["username"], "Cập nhật trạng thái đơn hàng", "order", order_id, self.client_ip())
                self.send_json(200, {"ok": True, "status": status})
                return
            raise APIError(404, "Không tìm thấy API này.")
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})

    def do_DELETE(self):
        path = unquote(urlsplit(self.path).path)
        try:
            if path.startswith("/api/customer/wishlist/"):
                session = self.require_role("customer", "staff")
                self.require_csrf(session)
                shoe_code = unquote(path.rsplit("/", 1)[-1])
                with connect_db() as db:
                    db.execute(
                        "DELETE FROM user_wishlists WHERE user_id=? AND shoe_id=?",
                        (session["user_id"], shoe_code),
                    )
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/blog/"):
                session = self.require_role("admin")
                self.require_csrf(session)
                try:
                    article_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Mã bài blog không hợp lệ.") from exc
                with connect_db() as db:
                    cursor = db.execute(
                        "DELETE FROM blog_articles WHERE article_id=?",
                        (article_id,),
                    )
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy bài blog.")
                    record_activity(db, session["username"], "Xóa bài blog", "blog", article_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            session = self.require_role("admin")
            self.require_csrf(session)
            if path.startswith("/api/admin/vouchers/"):
                code = path.rsplit("/", 1)[-1]
                with connect_db() as db:
                    cursor = db.execute("DELETE FROM vouchers WHERE code=? COLLATE NOCASE", (code,))
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy voucher.")
                    record_activity(db, session["username"], "Xóa voucher", "voucher", code, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/roles/"):
                try:
                    role_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Vai trò không hợp lệ.") from exc
                if role_id == 1:
                    raise APIError(409, "Không thể xóa vai trò mặc định.")
                with connect_db() as db:
                    if db.execute("SELECT 1 FROM users WHERE role_id=? LIMIT 1", (role_id,)).fetchone():
                        raise APIError(409, "Hãy chuyển nhân viên sang vai trò khác trước khi xóa.")
                    cursor = db.execute("DELETE FROM staff_roles WHERE id=?", (role_id,))
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy vai trò.")
                    record_activity(db, session["username"], "Xóa vai trò", "role", role_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/loyalty/tiers/"):
                try:
                    tier_id = int(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    raise APIError(400, "Hạng thành viên không hợp lệ.") from exc
                with connect_db() as db:
                    if db.execute("SELECT COUNT(*) FROM loyalty_tiers").fetchone()[0] <= 1:
                        raise APIError(409, "Cần duy trì ít nhất một hạng thành viên.")
                    tier = db.execute("SELECT min_points FROM loyalty_tiers WHERE id=?", (tier_id,)).fetchone()
                    if tier and tier["min_points"] == 0:
                        raise APIError(409, "Không thể xóa hạng cơ bản 0 điểm.")
                    cursor = db.execute("DELETE FROM loyalty_tiers WHERE id=?", (tier_id,))
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy hạng thành viên.")
                    record_activity(db, session["username"], "Xóa hạng thành viên", "loyalty_tier", tier_id, self.client_ip())
                self.send_json(200, {"ok": True})
                return
            if path.startswith("/api/admin/media/"):
                filename = path.rsplit("/", 1)[-1]
                if not re.fullmatch(r"[a-f0-9]{24}\.(?:png|jpg|webp)", filename):
                    raise APIError(400, "Tệp media không hợp lệ.")
                with connect_db() as db:
                    cursor = db.execute("DELETE FROM product_media WHERE filename=?", (filename,))
                    if not cursor.rowcount:
                        raise APIError(404, "Không tìm thấy ảnh.")
                    record_activity(db, session["username"], "Xóa ảnh sản phẩm", "media", filename, self.client_ip())
                (ROOT / "images" / "products" / filename).unlink(missing_ok=True)
                self.send_json(200, {"ok": True})
                return
            raise APIError(404, "Không tìm thấy API này.")
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})

    def create_order(self, data):
        name = data.get("name")
        phone = data.get("phone")
        address = data.get("address")
        note = data.get("note", "")
        items = data.get("items")
        payment_method = str(data.get("paymentMethod", "COD")).upper()
        if payment_method not in {"COD", "VNPAY", "ZALOPAY", "BANK_TRANSFER", "MOMO"}:
            raise APIError(400, "Phương thức thanh toán không hợp lệ.")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise APIError(400, "Vui lòng nhập họ tên hợp lệ.")
        if not isinstance(phone, str) or not re.fullmatch(r"[0-9]{9,12}", phone):
            raise APIError(400, "Số điện thoại cần có từ 9 đến 12 chữ số.")
        if not isinstance(address, str) or not 5 <= len(address.strip()) <= 200:
            raise APIError(400, "Vui lòng nhập địa chỉ nhận hàng hợp lệ.")
        if not isinstance(note, str) or len(note) > 500:
            raise APIError(400, "Ghi chú không hợp lệ.")
        if not isinstance(items, list) or not 1 <= len(items) <= 20:
            raise APIError(400, "Đơn hàng không có sản phẩm hợp lệ.")

        with connect_db() as db:
            db.execute("BEGIN IMMEDIATE")
            clean_items = []
            total = 0
            for item in items:
                if not isinstance(item, dict):
                    raise APIError(400, "Sản phẩm trong đơn không hợp lệ.")
                product_id = item.get("id")
                size = item.get("size")
                quantity = item.get("quantity")
                if (
                    not isinstance(product_id, str)
                    or size not in SIZES
                    or isinstance(quantity, bool)
                    or not isinstance(quantity, int)
                    or not 1 <= quantity <= 99
                ):
                    raise APIError(400, "Cỡ hoặc số lượng sản phẩm không hợp lệ.")
                product = db.execute(
                    "SELECT id, name, price, stock FROM products WHERE id=? AND active=1",
                    (product_id,),
                ).fetchone()
                if not product:
                    raise APIError(409, "Một sản phẩm trong giỏ không còn được bán.")
                if quantity > product["stock"]:
                    raise APIError(409, f"Sản phẩm {product['name']} không đủ tồn kho.")
                db.execute(
                    "UPDATE products SET stock=stock-? WHERE id=?",
                    (quantity, product_id),
                )
                line_total = product["price"] * quantity * 1000
                total += line_total
                clean_items.append((product["id"], product["name"], size, quantity, product["price"] * 1000))

            now = datetime.now(timezone.utc).isoformat()
            recent_duplicate = db.execute(
                """SELECT 1 FROM orders
                   WHERE phone=? AND created_at>=? AND status!='cancelled'
                   LIMIT 1""",
                (phone, (datetime.now(timezone.utc) - timedelta(seconds=45)).isoformat()),
            ).fetchone()
            if recent_duplicate:
                raise APIError(429, "Đơn hàng vừa được gửi. Vui lòng chờ trước khi đặt thêm đơn.")
            voucher, discount = voucher_discount(db, data.get("voucherCode"), total)
            final_total = total - discount
            order_number = f"SW-{secrets.token_hex(4).upper()}"
            cursor = db.execute(
                """INSERT INTO orders
                   (order_number, customer_name, phone, address, note, total, status, created_at, updated_at,
                    voucher_code, discount, payment_method)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)""",
                (
                    order_number, name.strip(), phone, address.strip(), note.strip(),
                    final_total, now, now, voucher["code"] if voucher else None, discount,
                    payment_method,
                ),
            )
            order_id = cursor.lastrowid
            db.executemany(
                """INSERT INTO order_items
                   (order_id, product_id, product_name, size, quantity, unit_price)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [(order_id, *item) for item in clean_items],
            )
            if voucher:
                db.execute("UPDATE vouchers SET used_count=used_count+1 WHERE code=?", (voucher["code"],))
            total_quantity = sum(item[3] for item in clean_items)
            record_activity(db, "Khách hàng", "Tạo đơn hàng", "order", order_number, self.client_ip())
            customer_orders = db.execute(
                "SELECT COUNT(*) FROM orders WHERE phone=? AND created_at>=?",
                (phone, (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()),
            ).fetchone()[0]
            if final_total >= 20_000_000 or total_quantity >= 10 or customer_orders > 3:
                record_activity(db, "Hệ thống", "Cảnh báo rủi ro đơn hàng", "order", order_number, self.client_ip())
        self.send_json(201, {
            "orderNumber": order_number,
            "subtotal": total,
            "discount": discount,
            "total": final_total,
            "status": "pending",
        })

    @staticmethod
    def validate_product(data, product_id=None):
        product_id = product_id or data.get("id")
        name = data.get("name")
        price = data.get("price")
        stock = data.get("stock")
        active = data.get("active", True)
        brand = data.get("brand", "Nike")
        gender = data.get("gender")
        material = data.get("material")
        toe_width = data.get("toeWidthMm")
        foot_width = data.get("footWidthMm")
        if not isinstance(product_id, str) or not re.fullmatch(r"[a-z0-9-]{2,40}", product_id):
            raise APIError(400, "Mã sản phẩm chỉ được gồm chữ thường, số và dấu gạch ngang.")
        if not isinstance(name, str) or not re.fullmatch(r"[\w\s.,'’()-]{2,100}", name.strip()):
            raise APIError(400, "Tên sản phẩm phải có từ 2 đến 100 ký tự.")
        if isinstance(price, bool) or not isinstance(price, int) or not 1 <= price <= 100000:
            raise APIError(400, "Giá sản phẩm phải từ 1 đến 100.000 (nghìn đồng).")
        if isinstance(stock, bool) or not isinstance(stock, int) or not 0 <= stock <= 100000:
            raise APIError(400, "Tồn kho phải từ 0 đến 100.000.")
        if not isinstance(active, bool):
            raise APIError(400, "Trạng thái sản phẩm không hợp lệ.")
        if not isinstance(brand, str) or not 1 <= len(brand.strip()) <= 60:
            raise APIError(400, "Thương hiệu phải có từ 1 đến 60 ký tự.")
        if gender not in (None, "men", "women", "unisex"):
            raise APIError(400, "Đối tượng sử dụng không hợp lệ.")
        if material is not None and (
            not isinstance(material, str) or len(material.strip()) > 100
        ):
            raise APIError(400, "Chất liệu không hợp lệ.")
        for value, label in ((toe_width, "Độ rộng mũi giày"), (foot_width, "Độ rộng thân giày")):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or not 40 <= value <= 180
            ):
                raise APIError(400, f"{label} phải từ 40 đến 180 mm.")
        return {
            "id": product_id,
            "name": name.strip(),
            "price": price,
            "stock": stock,
            "active": int(active),
            "brand": brand.strip(),
            "gender": gender,
            "material": material.strip() if material else None,
            "toeWidthMm": toe_width,
            "footWidthMm": foot_width,
            "bg": "#e8e5df",
            "colors": [["#ffffff", "#111111", "#cccccc"]],
        }

    def translate_path(self, path):
        requested = unquote(urlsplit(path).path).lstrip("/")
        if not requested or requested in ("index.html", "nike-store.html"):
            target = ROOT / "index.html"
            if not target.exists():
                target = ROOT / "nike-store.html"
            return str(target)
        resolved = (ROOT / requested).resolve()
        if (
            (resolved != ROOT and ROOT not in resolved.parents)
            or resolved.name in FORBIDDEN_FILES
            or "data" in resolved.parts
            or "__pycache__" in resolved.parts
            or resolved.suffix.lower() not in ALLOWED_STATIC_EXTENSIONS
        ):
            return str(ROOT / "__not_found__")
        return str(resolved)


def main():
    parser = argparse.ArgumentParser(description="Swoosh Store Server")
    subparsers = parser.add_subparsers(dest="command")

    # Command: create-admin
    admin_parser = subparsers.add_parser("create-admin", help="Tạo tài khoản quản trị viên")
    admin_parser.add_argument("--username", "-u", help="Tên đăng nhập Admin")
    admin_parser.add_argument("--password", "-p", help="Mật khẩu Admin (tối thiểu 12 ký tự)")
    admin_parser.add_argument("--gui", action="store_true", help="Dùng hộp thoại đồ họa Tkinter để nhập mật khẩu")

    # Server options
    default_host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    parser.add_argument("--host", default=os.environ.get("SWOOSH_HOST", os.environ.get("HOST", default_host)), help="Địa chỉ IP lắng nghe (mặc định: 127.0.0.1 hoặc 0.0.0.0 trên Cloud)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", os.environ.get("SWOOSH_PORT", "8000"))), help="Cổng mạng (mặc định: 8000 hoặc $PORT)")

    args, unknown = parser.parse_known_args()
    init_db()

    if args.command == "create-admin":
        username = args.username or os.environ.get("SWOOSH_ADMIN_USERNAME") or os.environ.get("ADMIN_USERNAME")
        if not username:
            try:
                username = input("Admin username: ").strip()
            except (EOFError, KeyboardInterrupt):
                raise SystemExit("\nĐã hủy.")
        password = args.password or prompt_admin_passwords(gui=args.gui)
        try:
            create_user(username, password, "admin")
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Đã tạo tài khoản Admin '{username}' thành công. Bạn có thể đăng nhập ngay.")
        return

    server = ThreadingHTTPServer((args.host, args.port), StoreHandler)
    print(f"==================================================")
    print(f"  Swoosh Store đang chạy tại: http://{args.host}:{server.server_port}")
    print(f"  Trang chủ: http://{args.host}:{server.server_port}/")
    print(f"  Health Check: http://{args.host}:{server.server_port}/api/health")
    print(f"  Nhấn Ctrl+C để dừng máy chủ.")
    print(f"==================================================")

    def shutdown_handler(signum, frame):
        print("\nĐang dừng máy chủ an toàn...")
        server.server_close()
        sys.exit(0)

    try:
        signal.signal(signal.SIGTERM, shutdown_handler)
    except (AttributeError, ValueError):
        pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang dừng máy chủ...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

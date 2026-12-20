"""Application configuration.

Selects the right config class based on the APP_ENV environment variable:

    development  (default) — debug on, login bypassed, uses local .env
    test                   — isolated paths, used by pytest
    production             — debug off, login enforced, all values from env vars

Usage in the Flask factory::

    from config import get_config
    app.config.from_object(get_config())
"""

import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root in development only.
# In production the container sets env vars directly — no .env file is used.
if os.getenv("APP_ENV", "development") != "production":
    _project_root = Path(__file__).parent.parent.parent
    load_dotenv(_project_root / ".env")


class BaseConfig:
    """Settings shared across all environments."""

    APP_ENV: str = os.getenv("APP_ENV", "development")

    # --- Persistent data root (mounted as a volume in production) ---
    DATA_ROOT: Path = Path(os.getenv("DATA_ROOT", "/data"))

    # Derived paths — never override these directly
    CONFIG_PATH: Path = DATA_ROOT / "backup_config.yml"
    DB_PATH: Path = DATA_ROOT / "log.db"
    SSH_KEY_DIR: Path = DATA_ROOT / "ssh"
    KNOWN_HOSTS_PATH: Path = SSH_KEY_DIR / "known_hosts"
    SSH_CONFIG_PATH: Path = SSH_KEY_DIR / "ssh_config"

    # --- Flask ---
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
    # The session cookie is not sent with a form posted from another site, so
    # such a site cannot change the configuration (which can hold commands,
    # before_backup) in the name of a logged-in administrator. Set explicitly:
    # browsers that default to Lax still let a cookie without the attribute
    # through on a POST in its first minutes.
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_HTTPONLY: bool = True
    # Every request that can change something must carry the session's token
    # (web.csrf). Off only in the tests that post forms without one.
    CSRF_ENABLED: bool = True
    # How many reverse proxies are in front of the app. With one or more, the
    # client's address is the one the nearest proxy passed on in
    # X-Forwarded-For, so the limit on failed logins counts per client instead
    # of per proxy. Leave it at 0 without a proxy: the header could be forged.
    TRUSTED_PROXIES: int = int(os.getenv("TRUSTED_PROXIES", "0"))

    # --- Authentication ---
    # Single admin account. In production, set via environment variable / nix-sops.
    ADMIN_USER: str = os.getenv("ADMIN_USER", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "dev-password")

    # --- Documentation, for the help links (see web.docs) ---
    # The user guide this version serves under /help/, built by
    # docs-site/build_help.py; the image has it in /app/help.
    HELP_DIR: Path = Path(os.getenv("HELP_DIR", Path(__file__).parent.parent.parent / "help"))
    # Another site for the help links; empty: the help above, or without it
    # the published documentation.
    DOCS_URL: str = os.getenv("DOCS_URL", "")

    # --- Email: the mail server (see backup_server.mail_server) ---
    # Without SMTP_HOST, reports go through Gmail with GMAIL_PASSWORD.
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: str = os.getenv("SMTP_PORT", "")
    SMTP_SECURITY: str = os.getenv("SMTP_SECURITY", "")
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_PASSWORD_FILE: str = os.getenv("SMTP_PASSWORD_FILE", "")
    GMAIL_ADDRESS: str = os.getenv("GMAIL_ADDRESS", "")
    GMAIL_PASSWORD: str = os.getenv("GMAIL_PASSWORD", "")
    GMAIL_PASSWORD_FILE: str = os.getenv("GMAIL_PASSWORD_FILE", "")

    def ensure_dirs(self) -> None:
        """Create all required data directories if they do not exist.

        Call once at application startup before anything tries to write data.
        """
        self.SSH_KEY_DIR.mkdir(parents=True, exist_ok=True)
        self.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        # Derive paths from SSH_KEY_DIR at call time so that test fixtures
        # which override SSH_KEY_DIR on the instance get the correct paths.
        self.KNOWN_HOSTS_PATH = self.SSH_KEY_DIR / "known_hosts"
        self.SSH_CONFIG_PATH = self.SSH_KEY_DIR / "ssh_config"
        self._write_ssh_config()

    def _write_ssh_config(self) -> None:
        """Write the SSH client config file, listing all private keys in SSH_KEY_DIR
        and any well-known mounted keys (e.g. keys written by sops-nix at boot).

        Called at startup and whenever keys are added or removed, so that all
        SSH connections made by the application automatically offer every known
        identity without needing to pass -i explicitly.
        """
        known_hosts = self.SSH_KEY_DIR / "known_hosts"
        identity_lines = ""

        # Keys managed by the application in the data volume
        for pub in sorted(self.SSH_KEY_DIR.glob("*.pub")):
            priv = pub.with_suffix("")
            if priv.exists():
                identity_lines += f"    IdentityFile {priv}\n"

        # Keys mounted into the container from the host (e.g. sops-nix secrets)
        already_listed = {
            Path(line.split()[-1])
            for line in identity_lines.splitlines()
            if line.strip().startswith("IdentityFile")
        }
        for well_known in [
            Path("/root/.ssh/id_ed25519_backup"),
            Path("/root/.ssh/id_ed25519"),
            Path("/root/.ssh/id_rsa"),
        ]:
            try:
                exists = well_known.exists()
            except (PermissionError, OSError):
                continue
            if exists and well_known not in already_listed:
                identity_lines += f"    IdentityFile {well_known}\n"

        content = (
            f"Host *\n"
            f"    UserKnownHostsFile {known_hosts}\n"
            f"    StrictHostKeyChecking yes\n"
            f"    IdentitiesOnly yes\n"
            f"    ServerAliveInterval 60\n"
            f"    ServerAliveCountMax 10\n"
            f"{identity_lines}"
        )
        # Write a temporary file and rename it over the old one: a backup that
        # starts ssh meanwhile reads either the old or the new config, never a
        # half-written one. The rename is atomic within one directory.
        target = self.SSH_KEY_DIR / "ssh_config"
        fd, tmp_name = tempfile.mkstemp(dir=self.SSH_KEY_DIR, prefix=".ssh_config.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(content)
            os.chmod(tmp_name, 0o644)
            os.replace(tmp_name, target)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise


class DevelopmentConfig(BaseConfig):
    """Local development: debug on, login bypassed."""

    DEBUG: bool = True
    # Override DATA_ROOT to a local dev directory so we don't need /data to exist
    DATA_ROOT: Path = Path(os.getenv("DATA_ROOT", Path(__file__).parent.parent.parent / "dev-data"))
    CONFIG_PATH: Path = DATA_ROOT / "backup_config.yml"
    DB_PATH: Path = DATA_ROOT / "log.db"
    SSH_KEY_DIR: Path = DATA_ROOT / "ssh"


class TestConfig(BaseConfig):
    """Isolated paths for pytest — never touches dev or production data."""

    DEBUG: bool = True
    TESTING: bool = True
    DATA_ROOT: Path = Path("/tmp/backup-server-test-data")
    CONFIG_PATH: Path = DATA_ROOT / "backup_config.yml"
    DB_PATH: Path = DATA_ROOT / "log.db"
    SSH_KEY_DIR: Path = DATA_ROOT / "ssh"
    ADMIN_PASSWORD: str = "test-password"
    SECRET_KEY: str = "test-secret"
    # The tests post forms without a token; tests/test_csrf.py turns it on
    CSRF_ENABLED: bool = False
    GMAIL_ADDRESS: str = "test@example.com"
    GMAIL_PASSWORD: str = "test-gmail-password"
    GMAIL_PASSWORD_FILE: str = ""
    # Not the mail server of the machine the tests run on
    SMTP_HOST: str = ""
    SMTP_PORT: str = ""
    SMTP_SECURITY: str = ""
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_PASSWORD_FILE: str = ""


class ProductionConfig(BaseConfig):
    """Production: debug off, login enforced, all secrets from environment."""

    DEBUG: bool = False

    def __init__(self) -> None:
        # Refuse to start with default placeholder values in production.
        if self.SECRET_KEY == "dev-secret-change-in-production":
            raise RuntimeError("SECRET_KEY must be set in production.")
        if self.ADMIN_PASSWORD == "dev-password":
            raise RuntimeError("ADMIN_PASSWORD must be set in production.")


_ENV_MAP = {
    "development": DevelopmentConfig,
    "test": TestConfig,
    "production": ProductionConfig,
}


def get_config() -> BaseConfig:
    """Return the config instance matching the current APP_ENV."""
    env = os.getenv("APP_ENV", "development")
    cls = _ENV_MAP.get(env)
    if cls is None:
        raise ValueError(f"Unknown APP_ENV '{env}'. Must be one of: {list(_ENV_MAP)}")
    return cls()

---
icon: lucide/settings
---

# Configuration reference

Flask configuration is handled by three config classes in `src/config/config.py`, selected by the `APP_ENV` environment variable.

## Config classes

```mermaid
classDiagram
    class BaseConfig {
        +APP_ENV: str
        +DATA_ROOT: Path
        +CONFIG_PATH: Path
        +DB_PATH: Path
        +SSH_KEY_DIR: Path
        +SECRET_KEY: str
        +ADMIN_USER: str
        +ADMIN_PASSWORD: str
        +SMTP_HOST: str
        +SMTP_PORT: str
        +SMTP_SECURITY: str
        +SMTP_USER: str
        +SMTP_PASSWORD: str
        +SMTP_PASSWORD_FILE: str
        +SMTP_LOGIN: str
        +GMAIL_ADDRESS: str
        +GMAIL_PASSWORD: str
        +GMAIL_PASSWORD_FILE: str
        +NOTIFY_SERVICE: str
        +NOTIFY_URL: str
        +NOTIFY_URL_FILE: str
        +NOTIFY_TOKEN: str
        +NOTIFY_TOKEN_FILE: str
        +WEB_URL: str
        +ensure_dirs()
    }
    class DevelopmentConfig {
        +DEBUG: bool = True
        +DATA_ROOT: Path = dev-data/
    }
    class TestConfig {
        +DEBUG: bool = True
        +TESTING: bool = True
        +DATA_ROOT: Path = /tmp/backup-server-test-data
        +ADMIN_PASSWORD: str = test-password
        +SECRET_KEY: str = test-secret
    }
    class ProductionConfig {
        +DEBUG: bool = False
        +__init__() raises if defaults unchanged
    }

    BaseConfig <|-- DevelopmentConfig
    BaseConfig <|-- TestConfig
    BaseConfig <|-- ProductionConfig
```

Selected by `get_config()`:

```python
env = os.getenv("APP_ENV", "development")
# "development" → DevelopmentConfig
# "test"        → TestConfig
# "production"  → ProductionConfig
```

---

## Environment variables

All configuration values are read from environment variables (or from `.env` in development via `python-dotenv`).

### Required in production

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | Flask session signing key. Must be a long random string. `ProductionConfig.__init__()` raises `RuntimeError` if still set to the default placeholder. |
| `ADMIN_PASSWORD` | Web UI admin password. Same guard as `SECRET_KEY`. |

### Optional

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_ENV` | `development` | Selects the config class. |
| `ADMIN_USER` | `admin` | Web UI username. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_PASSWORD_FILE`, `SMTP_LOGIN` | `""` | The [mail server](../user/configuration.md#the-mail-server); `web/mail.py` passes them to `backup_server.mail_server`. |
| `GMAIL_PASSWORD`, `GMAIL_PASSWORD_FILE` | `""` | The Gmail app password, used when `SMTP_HOST` is not set. |
| `GMAIL_ADDRESS` | `""` | The From address of the email test while there is no configuration yet. |
| `NOTIFY_SERVICE`, `NOTIFY_URL`, `NOTIFY_URL_FILE`, `NOTIFY_TOKEN`, `NOTIFY_TOKEN_FILE`, `WEB_URL` | `""` | The [push notifications](../user/configuration.md#push-notifications); `web/mail.py` passes them to `backup_server.notify`. |
| `DATA_ROOT` | `/data` (production), `dev-data/` (development) | Root directory for all persistent data. |
| `TRUSTED_PROXIES` | `0` | Number of reverse proxies in front of the app whose `X-Forwarded-For` is trusted, for the client address the [login limit](web-app.md#failed-logins-login_limitpy) counts. |

### The mail server from the command line

When the backup engine runs from the command line, it reads the mail server from the environment itself, a password from a file included:

```bash
export SMTP_HOST=smtp.example.com SMTP_PASSWORD_FILE=/etc/mnemosynce/smtp-password
uv run python -m backup_server.main config.yml
```

The [push notifications](../user/configuration.md#push-notifications) are read from the environment in the same way. The web app passes its own copy of all these variables, from the Flask config, to `main(mail_settings=...)`. The weekly summary is sent by the web app only.

---

## Derived paths

`BaseConfig` derives three paths from `DATA_ROOT`. Override `DATA_ROOT` to move all state to a different location; the derived paths follow automatically.

| Attribute | Derived as | Purpose |
|-----------|-----------|---------|
| `CONFIG_PATH` | `DATA_ROOT / "backup_config.yml"` | Backup task definitions |
| `DB_PATH` | `DATA_ROOT / "log.db"` | SQLite run history |
| `SSH_KEY_DIR` | `DATA_ROOT / "ssh"` | Generated SSH keypairs |

`ensure_dirs()` creates `DATA_ROOT` and `SSH_KEY_DIR` if they do not exist. Called once at application startup by `create_app()`.

---

## Development mode behaviour

When `APP_ENV=development`:

- `login_required` is a no-op — all routes are accessible without a session.
- `DATA_ROOT` defaults to `dev-data/` inside the project root.
- `DEBUG=True` enables the Werkzeug reloader and detailed error pages.
- `.env` is loaded automatically from the project root by `python-dotenv`.

---

## Adding a new config value

1. Add a class attribute to `BaseConfig` with an `os.getenv(...)` default.
2. Override it in `DevelopmentConfig` and `TestConfig` as needed.
3. If the value must not be left as a placeholder in production, add a guard to `ProductionConfig.__init__()`.
4. Access it in Flask code via `current_app.config["MY_VALUE"]` or `app.config["MY_VALUE"]`.

```python
# In BaseConfig
MY_VALUE: str = os.getenv("MY_VALUE", "default")

# In ProductionConfig.__init__
if self.MY_VALUE == "default":
    raise RuntimeError("MY_VALUE must be set in production.")
```

"""Flask application factory.

Registers all blueprints including the new setup wizard, and injects the
``setup_status`` mapping into every template context so the base layout can
render the two-mode navbar without an explicit per-route lookup.
"""

import os
from pathlib import Path

from flask import Flask

from config import get_config
from config.config import BaseConfig


def create_app(config: BaseConfig = None) -> Flask:
    """Create and configure the Flask application.

    This factory registers all route blueprints, attaches a template context
    processor that exposes the current setup status, and starts the background
    scheduler when not running under test or a Werkzeug reloader child process.

    Args:
        config (BaseConfig | None): An explicit configuration object to use.
            When ``None`` the configuration is read from the ``APP_ENV``
            environment variable via :func:`config.get_config`.

    Returns:
        Flask: The fully configured Flask application instance.
    """
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder=str(Path(__file__).parent / "static"),
        static_url_path="/static",
    )

    cfg = config or get_config()
    app.config.from_object(cfg)
    cfg.ensure_dirs()

    # Behind TRUSTED_PROXIES reverse proxies, request.remote_addr is the
    # client's address as the nearest proxy passed it on (see web.login_limit).
    if app.config["TRUSTED_PROXIES"] > 0:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=app.config["TRUSTED_PROXIES"])

    from web.csrf import init_csrf

    init_csrf(app)

    # Before the routes, so every page, also that of a refused form, has its language
    from web.i18n import init_language

    init_language(app)

    from web.messages import step_name, stored

    app.jinja_env.filters.update(stored=stored, step_name=step_name)

    from web.auth import bp as auth_bp
    from web.routes.activity import bp as activity_bp
    from web.routes.config_editor import bp as config_editor_bp
    from web.routes.connections import bp as connections_bp
    from web.routes.dashboard import bp as dashboard_bp
    from web.routes.general import bp as general_bp
    from web.routes.machines import bp as machines_bp
    from web.routes.main import bp as main_bp
    from web.routes.progress import bp as progress_bp
    from web.routes.remote_snapshots import bp as remote_snapshots_bp
    from web.routes.schedule import bp as schedule_bp
    from web.routes.settings_copy import bp as settings_copy_bp
    from web.routes.setup_wizard import bp as setup_bp
    from web.routes.snapshots import bp as snapshots_bp
    from web.routes.ssh_keys import bp as ssh_keys_bp
    from web.routes.tasks import bp as tasks_bp
    from web.routes.transfer import bp as transfer_bp
    from web.routes.trials import bp as trials_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(setup_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(config_editor_bp)
    app.register_blueprint(connections_bp)
    app.register_blueprint(ssh_keys_bp)
    app.register_blueprint(schedule_bp)
    app.register_blueprint(activity_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(general_bp)
    app.register_blueprint(machines_bp)
    app.register_blueprint(progress_bp)
    app.register_blueprint(snapshots_bp)
    app.register_blueprint(remote_snapshots_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(transfer_bp)
    app.register_blueprint(trials_bp)
    app.register_blueprint(settings_copy_bp)

    # Answers without a login, for Docker and monitoring tools
    from web.health import bp as health_bp
    app.register_blueprint(health_bp)
    from web.docs import bp as help_bp
    app.register_blueprint(help_bp)

    # Help links to the documentation, in every template
    from web.docs import docs_url
    app.jinja_env.globals["docs_url"] = docs_url

    # Schedules and every time shown are in the server's time zone; the pages
    # that ask for a time name it
    from web.clock import zone_name
    app.jinja_env.globals["time_zone"] = zone_name()

    # Bootstrap, its icons and CodeMirror are served by Mnemosynce itself, so the UI
    # works without internet
    from web.vendor import vendor
    app.jinja_env.globals["vendor"] = vendor

    # Make setup_status available in every template so base.html can switch
    # between the wizard navbar and the operations navbar without extra route
    # logic in each view function.
    @app.context_processor
    def inject_setup_status():
        """Inject the current setup readiness dict into every template context.

        Returns:
            dict: A mapping containing ``setup_status`` (the output of
            :func:`web.setup_state.get_setup_status`) and ``setup_complete``
            (a convenience boolean alias).
        """
        try:
            from web.setup_state import get_setup_status
            status = get_setup_status(app)
        except Exception:
            status = {
                "config": False,
                "stores": False,
                "tasks": False,
                "ssh_key": False,
                "connection": False,
                "schedule": False,
                "complete": False,
                "has_remote_sources": False,
            }
        return {"setup_status": status, "setup_complete": status["complete"]}

    # Read once: the version does not change while the server runs
    from config.version import app_version
    from web.version import release_url
    app.config.setdefault("APP_VERSION", app_version())

    @app.context_processor
    def inject_version():
        """Inject ``app_version`` and, for a release, ``app_release_url``, for
        the footer."""
        version = app.config["APP_VERSION"]
        return {"app_version": version, "app_release_url": release_url(version)}

    @app.context_processor
    def inject_run_active():
        """Inject ``run_active``: whether a backup runs, for the navbar's dot
        as the page is first shown."""
        from web.runs import is_run_active
        return {"run_active": is_run_active()}

    if not app.testing and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        from web.scheduler import init_scheduler
        init_scheduler(app)

    return app

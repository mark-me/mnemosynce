"""Looking in the folders of real databases and apps (#324), each in a container of its image.

They need Docker, and are skipped or fail without it as ``test_functional.py`` does. The larger
apps are not here, as their images take gigabytes: Home Assistant, Immich, Nextcloud and
Paperless-ngx were looked at by hand, and ``test_recognise.py`` has the files they wrote.

    uv run --extra dev pytest -v -m functional tests/test_recognise_real.py
"""

import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backup_server.recognise import look
from tests.test_dump_settings_databases import IMAGES, docker  # noqa: F401 (fixture)

pytestmark = pytest.mark.functional

# The folder of each in the source, its folder in the container, and its settings
REAL = {
    "postgres": ("shop/db", IMAGES["postgres"], "/var/lib/postgresql/data",
                 ["POSTGRES_PASSWORD=hunter2", "POSTGRES_USER=me", "POSTGRES_DB=shop"]),
    "mariadb": ("maria", IMAGES["mariadb"], "/var/lib/mysql", ["MARIADB_ROOT_PASSWORD=hunter2"]),
    "mysql": ("a/b/c/mysql", IMAGES["mysql"], "/var/lib/mysql", ["MYSQL_ROOT_PASSWORD=hunter2"]),
    "mongodb": ("mongo", IMAGES["mongodb"], "/data/db", []),
    "redis": ("cache", IMAGES["redis"], "/data", []),
    "vaultwarden": ("vault", "vaultwarden/server:1.37.5", "/data", []),
    "forgejo": ("git", "codeberg.org/forgejo/forgejo:15", "/data",
                ["FORGEJO__security__INSTALL_LOCK=true"]),
}


def _docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True)


def test_each_is_recognised_with_its_container(tmp_path):
    source = tmp_path / "source"
    run = f"mnemosynce-recognise-{uuid.uuid4().hex[:8]}"

    def start(kind):
        folder, image, inside, settings = REAL[kind]
        (source / folder).mkdir(parents=True)
        started = _docker("run", "-d", "--name", f"{run}-{kind}", "-v",
                          f"{source / folder}:{inside}", *(f"-e{one}" for one in settings), image)
        assert started.returncode == 0, started.stderr

    def seen():
        result = look({"name": "x", "dir_source": str(source)})
        return result, {one.kind: (one.path, one.container and one.container.name)
                        for one in result.found}

    expected = {kind: (REAL[kind][0], f"{run}-{kind}") for kind in REAL}
    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(start, REAL))
        # As this user, who may not read most of them, and then with every folder open
        for command in ("true", "chmod -R a+rX /source"):
            ends = time.monotonic() + 90
            while True:
                _docker("exec", f"{run}-redis", "redis-cli", "save")
                _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                        command)
                result, found = seen()
                if found == expected or time.monotonic() > ends:
                    break
                time.sleep(2)
            assert found == expected, result
            assert result.in_time and result.docker == "yes"
            assert "hunter2" not in repr(result)
        postgres = next(one for one in result.found if one.kind == "postgres")
        assert postgres.container.settings == {"POSTGRES_USER": "me", "POSTGRES_DB": "shop"}
    finally:
        _docker("rm", "-fv", *(f"{run}-{kind}" for kind in REAL))
        # They belong to the users of the containers
        _docker("run", "--rm", "-v", f"{source}:/source", IMAGES["redis"], "sh", "-c",
                "rm -rf /source/*")

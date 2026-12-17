"""Hub configuration of the end to end test: the IoT-LAB configuration with a
test authenticator (password 'pw-<login>') and an admin token for run.py"""

import os

from jupyterhub.auth import Authenticator

exec(open("/srv/jupyterhub/iotlab_config.py").read())  # noqa: S102


class TestAuthenticator(Authenticator):
    async def authenticate(self, handler, data):
        login = data["username"].strip()
        if data["password"] != f"pw-{login}":
            return None
        return {
            "name": login,
            "auth_state": {"userdata": {"authenticator": "test", "username": login, "password": data["password"]}},
        }


c.JupyterHub.authenticator_class = TestAuthenticator  # noqa: F821
c.JupyterHub.services.append({"name": "e2e", "api_token": os.environ["E2E_API_TOKEN"]})  # noqa: F821
c.JupyterHub.load_roles.append({"name": "e2e", "services": ["e2e"], "scopes": ["admin:users", "admin:servers"]})  # noqa: F821
c.JupyterHub.db_url = "sqlite:////tmp/jupyterhub-e2e.sqlite"  # noqa: F821
c.JupyterHub.cookie_secret_file = "/tmp/jupyterhub-e2e-cookie"  # noqa: F821

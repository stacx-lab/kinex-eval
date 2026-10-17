"""Claude on Vertex AI: host settings and the private credential file shipped to the agent."""

import shlex
from pathlib import Path


def settings(get_env):
    """Project and region as Claude Code reads them; the credential file must already exist."""
    project = get_env("ANTHROPIC_VERTEX_PROJECT_ID") or get_env("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise ValueError("Set ANTHROPIC_VERTEX_PROJECT_ID (or GOOGLE_CLOUD_PROJECT) for Vertex AI")
    credentials_path(get_env)
    return {"project": project, "region": get_env("CLOUD_ML_REGION") or "global"}


def validate(vertex):
    if (not isinstance(vertex, dict) or set(vertex) != {"project", "region"}
            or not all(isinstance(value, str) and value for value in vertex.values())):
        raise ValueError("vertex must be {project, region}")
    return vertex


def credentials_path(get_env):
    """Application Default Credentials on the host: an explicit file, else gcloud's login."""
    path = Path(get_env("GOOGLE_APPLICATION_CREDENTIALS")
                or Path.home() / ".config/gcloud/application_default_credentials.json").expanduser()
    if not path.is_file():
        raise ValueError(f"Vertex AI credentials not found: {path}; run "
                         "`gcloud auth application-default login` or set GOOGLE_APPLICATION_CREDENTIALS")
    return path


async def upload_credentials(environment, get_env, remote):
    """Copy the host credentials into a 0700 directory, readable only by the agent user.

    The host path itself is never forwarded: the container sees only `remote`. The
    directory is created as the agent user so that its parents stay writable by it.
    """
    directory = shlex.quote(str(Path(remote).parent))
    result = await environment.exec(f"mkdir -p {directory} && chmod 700 {directory}", timeout_sec=10)
    if result.return_code:
        raise RuntimeError("Cannot create the Vertex AI credentials directory")
    await environment.upload_file(credentials_path(get_env), remote)
    owner = getattr(environment, "default_user", None)
    protection = f"chmod 600 {shlex.quote(remote)}"
    if owner is not None:
        protection = f"chown {shlex.quote(str(owner))} {shlex.quote(remote)} && " + protection
    result = await environment.exec(protection, user="root", timeout_sec=10)
    if result.return_code:
        raise RuntimeError("Cannot protect the Vertex AI credentials file")
